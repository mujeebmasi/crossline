"""Translate each finished turn and play the result.

`Interpreter` takes turns from one phone leg, translates them in order, and
plays the speech on an output leg. In the one-phone demo the output leg is the
same as the input leg (you hear your own words translated); in the bridge the
output is the other person's leg.

Early start: a `TurnMayEnd` hint (the speaker paused briefly) starts speech-to-text
and translation at once. If the turn then ends with the same audio, that work is
used, so most of it is already done when the pause is over; if the speaker
carried on, it's dropped. (Its translation may miss the context of the turn
before it, if that one was still being translated.)
"""

import asyncio
import contextlib
import logging
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace

from crossline.clauses import clause_end
from crossline.pipeline.chained import ChainedPipeline, Timings, TurnResult
from crossline.providers.base import ProviderError, Transcript
from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import (
    NoiseIgnored,
    SpeechStarted,
    TurnDone,
    TurnEnded,
    TurnMayEnd,
)

log = logging.getLogger("crossline.interpreter")


@dataclass(frozen=True)
class TurnRecord:
    source_text: str
    translated_text: str
    timings: Timings
    turn_to_first_audio_ms: float  # turn detected -> first translated audio sent
    endpoint_ms: float = 0.0  # speaker stopped -> turn detected (the end-of-turn wait)
    queue_ms: float = 0.0  # turn detected -> translation started (waiting behind a turn)
    first_turn: bool = False  # the first turn this direction handled (cold connections)
    held: bool = False  # said on hold, before the other person joined (kept out of stats)
    voice_ms: float = 0.0  # the whole voice, start to last piece (= tts when not streamed)
    early_start: bool = False  # understood from an early-start hint
    head_start_ms: float = 0.0  # understanding began this long before the turn was detected
    cached: bool = False  # a stock phrase: translation and voice came from the phrase cache

    @property
    def speech_end_to_audio_ms(self) -> float:
        """Speaker stopped -> first translated audio sent: the number to make small."""
        return round(self.endpoint_ms + self.turn_to_first_audio_ms, 1)


@dataclass
class Piece:
    """A finished turn whose translation hasn't started playing yet: if the speaker
    carries on, it's joined to what they say next (call 16)."""

    turn: TurnEnded
    at: float  # perf_counter when it ended
    superseded: bool = False  # joined to the next piece: not said on its own
    holdable: bool = True  # False for the first piece of a turn: it always goes out


@dataclass
class Early:
    """An understanding started on a TurnMayEnd hint."""

    pcm16: bytes
    task: asyncio.Task
    started: float  # perf_counter
    hint: bool = True  # from a TurnMayEnd hint (False: a clause piece heard at once)


def _ms_since(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def _percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)]  # nearest rank


def summarize(
    records: list[TurnRecord], failed: int = 0, overlaps: int = 0
) -> dict[str, dict[str, float]] | None:
    """p50 and p90 of every stage over a call's turns (None if there were none).

    Turns said on hold are counted but kept out of the stats: their wait is
    the agent's phone ringing, not translation. Cached phrases are too, and get
    their own p50: a 50 ms cache hit would drag the median down while the
    pipeline hasn't moved (senior review).
    """
    if not records:
        return None
    hits = [r for r in records if r.cached and not r.held]
    live = [r for r in records if not r.held and not r.cached] or records
    stages = {
        "speech_end_to_audio": [r.speech_end_to_audio_ms for r in live],
        "endpoint": [r.endpoint_ms for r in live],
        "queue": [r.queue_ms for r in live],
        "stt": [r.timings.stt_ms for r in live],
        "translate": [r.timings.translate_ms for r in live],
        "tts": [r.timings.tts_ms for r in live],
    }
    summary = {
        name: {"p50": _percentile(v, 0.5), "p90": _percentile(v, 0.9)} for name, v in stages.items()
    }
    held = sum(r.held for r in records)
    summary["turns"] = {
        "count": len(records),
        "held": held,
        "failed": failed,
        "overlaps": overlaps,
    }
    if hits:
        summary["cached"] = {
            "count": len(hits),
            "p50": _percentile([r.speech_end_to_audio_ms for r in hits], 0.5),
        }
    first = next((r for r in records if r.first_turn and not r.held), None)
    if first is not None:
        summary["first_turn"] = {"speech_end_to_audio": first.speech_end_to_audio_ms}
    return summary


def format_summary(name: str, summary: dict[str, dict[str, float]]) -> str:
    def span(stage: str) -> str:
        return f"{summary[stage]['p50']:.0f}/{summary[stage]['p90']:.0f}"

    first = summary.get("first_turn", {}).get("speech_end_to_audio")
    turns = summary["turns"]
    extra = "".join(
        f", {turns[key]} {key}" for key in ("held", "failed", "overlaps") if turns.get(key)
    )  # e.g. "3 turns, 1 held, 1 failed"
    return (
        f"{name} summary: {turns['count']} turns{extra} | p50/p90 ms: "
        f"speech end -> audio {span('speech_end_to_audio')} | endpoint {span('endpoint')}, "
        f"queue {span('queue')}, stt {span('stt')}, translate {span('translate')}, "
        f"tts {span('tts')}"
        + (f" | first turn {first:.0f} ms" if first is not None else "")
        + (
            f" | cached phrases {summary['cached']['count']}"
            f" (p50 {summary['cached']['p50']:.0f} ms)"
            if "cached" in summary
            else ""
        )
    )


class Interpreter:
    def __init__(
        self,
        pipeline: ChainedPipeline,
        output: PhoneLeg,
        name: str = "turns",
        stream_voice: bool = False,  # play the voice piece by piece as it's made
        # Told about each understood turn, before its voice is made (e.g. to follow
        # the language the caller speaks).
        on_understood: Callable[[TurnResult, TurnEnded], None] | None = None,
        # A translation never starts in someone's ear while they're mid-sentence:
        # it waits for them to finish, up to this long (call 14).
        listener_wait_s: float = 5.0,
        # Pieces of a reply (phrases) are translated only from whole clauses: half a
        # clause is held and joined to the next piece, or spoken when the reply ends.
        clause_guard: bool = False,
        # Text of a piece from a speech-to-text stream (None: it didn't hear it, so
        # the piece is transcribed as usual). Pairs with `on_clause`.
        streamed: Callable[[TurnEnded], Awaitable[str | None]] | None = None,
        # A later piece of a turn (never the first) is held this many ms after it
        # ends: if the speaker starts again meanwhile, they were pausing mid-sentence
        # and the two pieces are translated as one (call 16: "Ah, four days." + "If
        # the order comes first, I will not refund."). None: no joining.
        rejoin_ms: float | None = None,
        # A piece starting within this many ms of the last one's speech carries on the
        # same turn; otherwise it starts a new one (the other person spoke between).
        continue_ms: float = 1500,
        # Told when the speaker starts a new turn (its first piece), e.g. to say
        # "one moment" to them (senior review): once per turn, not per piece.
        on_new_turn: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.rejoin_ms = rejoin_ms
        self.continue_ms, self.on_new_turn = continue_ms, on_new_turn
        self._last_end_ms: float | None = None  # the last piece's speech end (audio clock)
        self._unplayed: Piece | None = None  # the last turn, until its voice goes out
        self._resuming = False  # the speaker started again after it: maybe the same sentence
        self.streamed = streamed
        # Talked over by the listener: pending pieces of the reply are dropped, not
        # said late (senior review); counted per call beside the latency.
        self.overlaps = 0
        self._epoch = 0  # bumped by an interruption: older queued work is stale
        self._busy = False
        self.clause_guard = clause_guard
        self._held_text, self._held_language = "", None
        self.pipeline, self.output, self.name = pipeline, output, name
        self.listener_wait_s = listener_wait_s
        self.on_understood = on_understood
        self.stream_voice = stream_voice
        self.records: list[TurnRecord] = []
        self.errors: list[str] = []
        self._queue: asyncio.Queue[tuple[TurnEnded, float, bool, Early | None]] = asyncio.Queue()
        self._early: list[Early] = []  # understandings started on a hint, not yet used
        self._taken = 0  # turns taken off the queue so far
        self.closed = False  # after close: audio still arriving costs nothing
        self._warmed_at = -1e9  # perf_counter of the last warm-up
        self._warm_tasks: set[asyncio.Task] = set()
        self._worker = asyncio.create_task(self._run())

    async def on_turn(
        self,
        turn: TurnEnded | TurnMayEnd | SpeechStarted | TurnDone,
        detected_at: float | None = None,
        held: bool = False,
    ) -> None:
        """Queue a finished turn. `detected_at` (perf_counter) defaults to now; pass
        the original time for a turn that waited elsewhere (e.g. said on hold).
        A TurnMayEnd hint starts understanding early (not for turns said on hold).
        After close, everything is ignored: no request goes to a paid provider."""
        if self.closed:
            return
        if isinstance(turn, SpeechStarted):
            self.warm_now()  # by the time they finish, a connection is ready
            self._resuming = self._can_rejoin()
            return
        if isinstance(turn, NoiseIgnored):
            self._resuming = False  # a cough, not the sentence going on
            return
        if isinstance(turn, TurnMayEnd):
            if not held:
                if self._resuming and self._can_rejoin():
                    turn = replace(turn, pcm16=self._unplayed.turn.pcm16 + turn.pcm16)
                self._start_early(turn)
            return
        if isinstance(turn, TurnDone):
            if not self.clause_guard:
                return
            # The reply is over: speak whatever half clause is still held.
            turn = TurnEnded(b"", 16000, 0.0, turn.at_ms, reason="done")
        at = time.perf_counter() if detected_at is None else detected_at
        piece = None
        continues = True
        if not held and not self.clause_guard and turn.pcm16:
            continues = (
                self._last_end_ms is not None
                and turn.started_at_ms - self._last_end_ms <= self.continue_ms
            )
            self._last_end_ms = turn.ended_at_ms - turn.endpoint_ms
        if self.rejoin_ms and not held and not self.clause_guard and turn.pcm16:
            if self._resuming and self._can_rejoin():
                before = self._unplayed
                before.superseded = True
                turn = replace(
                    turn,
                    pcm16=before.turn.pcm16 + turn.pcm16,
                    speech_ms=before.turn.speech_ms + turn.speech_ms,
                    started_at_ms=before.turn.started_at_ms,
                    reason="joined",
                )
                log.info("%s: the speaker carried on: joined with the piece before", self.name)
            # The first piece of a turn goes out at once: the speaker's clock starts
            # when they stop (senior review). Only later pieces wait to be joined.
            piece = self._unplayed = Piece(turn, at, holdable=continues)
        self._resuming = False
        if not continues and self.on_new_turn is not None:
            await self.on_new_turn()
        early = self._take_early(turn.pcm16)
        if early is None and self.clause_guard and turn.pcm16 and not held:
            # Hear this piece now, not after the last piece's voice has gone out.
            if self.streamed is not None:
                work = self._streamed_or_rest(turn)
            else:
                work = self.pipeline.transcribe(turn.pcm16, turn.sample_rate)
            task = asyncio.create_task(work)
            task.add_done_callback(lambda t: t.cancelled() or t.exception())
            early = Early(turn.pcm16, task, at, hint=False)
        await self._queue.put((turn, at, held, early, self._epoch, piece))

    def _can_rejoin(self) -> bool:
        """The last turn hasn't started playing and ended only just now."""
        last = self._unplayed
        if not self.rejoin_ms or last is None or last.superseded or not last.holdable:
            return False
        return (time.perf_counter() - last.at) * 1000 <= self.rejoin_ms

    async def _carried_on(self, piece: "Piece | None", max_s: float = 10.0) -> bool:
        """Before this piece plays: while the speaker may be carrying on the same
        sentence, wait to find out. True if it was joined to their next piece."""
        if piece is None:
            return False
        start = time.perf_counter()
        while self._resuming and not piece.superseded and time.perf_counter() - start < max_s:
            await asyncio.sleep(0.02)
        if not piece.superseded and self._unplayed is piece:
            self._unplayed = None  # it plays now: what they say next is a new sentence
        return piece.superseded

    async def on_clause(self, text: str) -> None:
        """A finished sentence, heard (streamed) before the speaker finished: translate
        it now, ahead of the rest of their reply."""
        if self.closed or not text.strip():
            return
        at = time.perf_counter()
        heard = asyncio.get_running_loop().create_future()
        heard.set_result((Transcript(text=text, language=self.pipeline.stt_language), 0.0))
        clause = TurnEnded(b"", 16000, 0.0, 0.0, reason="clause")
        early = Early(b"", heard, at, hint=False)
        await self._queue.put((clause, at, False, early, self._epoch, None))

    async def _streamed_or_rest(self, turn: TurnEnded):
        start = time.perf_counter()
        text = await self.streamed(turn)
        if text is None:
            return await self.pipeline.transcribe(turn.pcm16, turn.sample_rate)
        return Transcript(text=text, language=self.pipeline.stt_language), _ms_since(start)

    def warm_now(self) -> None:
        """Warm the providers' connections in the background (at most once a second)."""
        now = time.perf_counter()
        if self.closed or now - self._warmed_at < 1.0:
            return
        self._warmed_at = now
        task = asyncio.create_task(self.pipeline.warm())
        self._warm_tasks.add(task)
        task.add_done_callback(self._warm_tasks.discard)

    def _start_early(self, hint: TurnMayEnd) -> None:
        if self.clause_guard:  # what to translate is decided once the piece is heard
            work = self.pipeline.transcribe(hint.pcm16, hint.sample_rate)
        else:
            work = self.pipeline.understand(hint.pcm16, hint.sample_rate, remember=False)
        task = asyncio.create_task(work)
        # A dropped task's error is not news: the turn gets translated afresh.
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
        self._early.append(Early(hint.pcm16, task, time.perf_counter()))

    def _take_early(self, pcm16: bytes) -> "Early | None":
        """The early start made with exactly this audio; any other is stale (the
        speaker carried on after that pause), so it's cancelled."""
        match = None
        for early in self._early:
            if match is None and early.pcm16 == pcm16:
                match = early
            else:
                early.task.cancel()
        self._early.clear()
        return match

    @property
    def pending(self) -> bool:
        """Something of a reply is being translated, queued, held or played."""
        return self._busy or not self._queue.empty() or bool(self._held_text) or self.output.playing

    async def interrupted(self) -> None:
        """The listener started talking over this reply: drop what is still pending of
        it (being translated, queued, held, about to play) instead of saying it after
        they finish, on top of their new sentence (senior review, round 4)."""
        if self.closed or not self.pending:
            return
        self.overlaps += 1
        self._epoch += 1
        dropped = 0
        while not self._queue.empty():
            self._queue.get_nowait()
            self._queue.task_done()
            dropped += 1
        self._held_text = ""
        self._take_early(b"")  # cancels early starts for the dropped pieces
        log.info(
            "%s: the listener talked over the reply; dropped %d queued piece(s)%s",
            self.name,
            dropped,
            " and the one in progress" if self._busy else "",
        )

    async def _run(self) -> None:
        while True:
            turn, detected_at, held, early, epoch, piece = await self._queue.get()
            self._taken += 1
            self._busy = True
            try:
                if piece is not None and piece.superseded:
                    pass  # joined to the next piece: translated with it
                elif epoch == self._epoch:  # not dropped by an interruption meanwhile
                    await self._translate(
                        turn, detected_at, held, self._taken == 1, early, epoch, piece
                    )
            except ProviderError as exc:
                log.warning("%s: translation failed: %s", self.name, exc)
                self.errors.append(str(exc))
            except Exception as exc:  # noqa: BLE001  (one bad turn must not silence the call)
                log.exception("%s: unexpected error translating a turn", self.name)
                self.errors.append(f"{type(exc).__name__}: {exc}")
            finally:
                self._busy = False
                self._queue.task_done()

    async def _understand(self, turn: TurnEnded, early: "Early | None"):
        if self.clause_guard:
            return await self._understand_clause(turn, early)
        if early is None:
            return await self.pipeline.understand(turn.pcm16, turn.sample_rate)
        result = await early.task
        self.pipeline.remember(result.translated_text)
        return result

    async def _understand_clause(self, turn: TurnEnded, early: "Early | None"):
        """None while half a clause is held for the next piece."""
        if turn.reason == "done":  # the reply is over
            text, language = self._held_text, self._held_language
            self._held_text = ""
            return await self.pipeline.finish(text, language) if text else None
        if early is None:
            transcript, stt_ms = await self.pipeline.transcribe(turn.pcm16, turn.sample_rate)
        else:
            transcript, stt_ms = await early.task
        text = " ".join(t for t in (self._held_text, transcript.text.strip()) if t)
        if turn.reason == "phrase" and text and not clause_end(text):
            self._held_text = text.rstrip(".?!")  # the full stop was a guess, not a sentence end
            self._held_language = transcript.language
            log.info("%s: holding half a clause %r for the next piece", self.name, text)
            return None
        self._held_text = ""
        return await self.pipeline.finish(text, transcript.language, stt_ms, transcript.detected)

    async def _translate(
        self,
        turn: TurnEnded,
        detected_at: float,
        held: bool,
        first: bool,
        early: "Early | None",
        epoch: int = 0,
        piece: "Piece | None" = None,
    ) -> None:
        queue_ms = _ms_since(detected_at)
        head_start_ms = round((detected_at - early.started) * 1000, 1) if early else 0.0
        result = await self._understand(turn, early)
        if epoch != self._epoch:
            self._held_text = ""  # talked over while it was understood: stale
            return
        if result is None:
            return  # half a clause, held for the next piece
        if self.on_understood is not None:
            self.on_understood(result, turn)
        # A stock phrase whose translation and voice both come from the phrase cache.
        voice_cached = getattr(self.pipeline.tts, "has", None)
        cached = bool(
            result.cached
            and voice_cached
            and voice_cached(result.translated_text, self.pipeline.target, self.stream_voice)
        )
        waited_s = 0.0
        if result.translated_text:
            waited_s = await self.output.wait_until_listener_quiet(self.listener_wait_s)
            if waited_s >= 0.02:
                log.info(
                    "%s: waited %.0f ms for the listener to finish", self.name, waited_s * 1000
                )
            if epoch != self._epoch:
                return  # they talked over it while it waited
            if await self._carried_on(piece):
                return  # the speaker carried on: said with their next piece
        if self.stream_voice:
            if not result.translated_text:
                return  # no words were heard
            timings, first_audio_ms, voice_ms = await self._stream_voice(result, detected_at, epoch)
            if first_audio_ms is None:
                return  # no audio came back, or the caller interrupted before any
        else:
            result = await self.pipeline.speak(result)
            if result.speech is None:
                return  # no words were heard
            first_audio_ms = _ms_since(detected_at)
            if epoch != self._epoch:
                return  # talked over while the voice was made
            await self.output.play(result.speech.pcm16, result.speech.sample_rate)
            timings, voice_ms = result.timings, result.timings.tts_ms
        record = TurnRecord(
            result.source_text,
            result.translated_text,
            timings,
            first_audio_ms,
            endpoint_ms=turn.endpoint_ms,
            queue_ms=queue_ms,
            first_turn=first,
            held=held,
            voice_ms=voice_ms,
            early_start=early is not None and early.hint,
            cached=cached,
            head_start_ms=max(0.0, head_start_ms),
        )
        self.records.append(record)
        # Understanding still to do once the turn left the queue: an early start, or a
        # clause piece heard while it waited, did some of it before.
        ahead_ms = record.head_start_ms + queue_ms if early is not None else 0.0
        left_ms = max(0.0, timings.stt_ms + timings.translate_ms - ahead_ms)
        log.info(
            "%s turn: %r -> %r | speech end -> audio %.0f ms = endpoint %.0f + queue %.0f"
            " + stt %.0f + translate %.0f + tts %.0f (+ %.0f other)%s%s",
            self.name,
            record.source_text,
            record.translated_text,
            record.speech_end_to_audio_ms,
            record.endpoint_ms,
            record.queue_ms,
            record.timings.stt_ms,
            record.timings.translate_ms,
            record.timings.tts_ms,
            first_audio_ms - queue_ms - record.timings.tts_ms - left_ms,
            (f" | early start {record.head_start_ms:.0f} ms ahead" if record.early_start else "")
            + (" | heard while queued" if early is not None and not early.hint else "")
            + (" | cached phrase" if cached else "")
            + (" | said before the speaker finished" if turn.reason == "clause" else "")
            + (" | joined with the piece before" if turn.reason == "joined" else ""),
            (f" | voice streamed, whole {voice_ms:.0f} ms" if self.stream_voice else "")
            + (" | first turn" if record.first_turn else "")
            + (" | said on hold" if held else ""),
        )

    async def _stream_voice(
        self, result, detected_at: float, epoch: int = 0
    ) -> tuple[Timings, float | None, float]:
        """Play the translation piece by piece as Sarvam makes it.

        Returns (timings with tts = time to the first piece, turn -> first audio ms
        or None if nothing was played, whole voice ms).
        """
        start = time.perf_counter()
        first_piece_ms = first_audio_ms = None
        await self.output.begin_stream()  # waits if another reply is playing on this leg
        try:
            # aclosing: an interruption closes Sarvam's stream at once, not later.
            pieces = self.pipeline.tts.stream(result.translated_text, self.pipeline.target)
            async with contextlib.aclosing(pieces):
                async for piece in pieces:
                    if first_piece_ms is None:
                        first_piece_ms = _ms_since(start)
                    if epoch != self._epoch:
                        break  # talked over before it could play
                    if not await self.output.stream_chunk(piece):
                        break  # interrupted: stop asking for more
                    if first_audio_ms is None:
                        first_audio_ms = _ms_since(detected_at)  # audio actually went out
        finally:
            if self.output.ended.is_set():
                self.output.abort_stream()  # the call is over: nothing to send
            else:
                try:
                    await self.output.end_stream()  # whatever was sent gets its mark
                except Exception as exc:  # noqa: BLE001  (the socket may be closing)
                    log.warning("%s: couldn't finish the voice: %s", self.name, exc)
                    self.output.abort_stream()
        if first_audio_ms is None:
            log.info("%s: reply not played (interrupted before any audio)", self.name)
        voice_ms = _ms_since(start)
        tts_ms = first_piece_ms if first_piece_ms is not None else voice_ms
        timings = Timings(result.timings.stt_ms, result.timings.translate_ms, tts_ms)
        return timings, first_audio_ms, voice_ms

    async def drain(self) -> None:
        """Wait until every queued turn has been translated and played."""
        await self._queue.join()

    async def close(self) -> None:
        self.closed = True
        self._worker.cancel()
        self._take_early(b"")  # cancel early starts nobody will use
        summary = summarize(self.records, failed=len(self.errors), overlaps=self.overlaps)
        if summary is not None:
            log.info(format_summary(self.name, summary))
        elif self.errors:
            log.info("%s summary: 0 turns translated, %d failed", self.name, len(self.errors))
