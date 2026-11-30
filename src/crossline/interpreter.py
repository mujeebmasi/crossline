"""Translate each finished turn and play the result.

`Interpreter` takes turns from one phone leg, translates them in order, and
plays the speech on an output leg. In the one-phone demo the output leg is the
same as the input leg (you hear your own words translated); in the bridge the
output is the other person's leg.
"""

import asyncio
import logging
import math
import time
from dataclasses import dataclass

from crossline.pipeline.chained import ChainedPipeline, Timings
from crossline.providers.base import ProviderError
from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import TurnEnded

log = logging.getLogger("crossline.interpreter")


@dataclass(frozen=True)
class TurnRecord:
    source_text: str
    translated_text: str
    timings: Timings
    turn_to_first_audio_ms: float  # turn detected -> first translated audio sent
    endpoint_ms: float = 0.0  # speaker stopped -> turn detected (the end-of-turn wait)
    queue_ms: float = 0.0  # turn detected -> translation started (waiting behind a turn)
    first_turn: bool = False  # first translated turn in this direction (cold connections)

    @property
    def speech_end_to_audio_ms(self) -> float:
        """Speaker stopped -> first translated audio sent: the number to make small."""
        return round(self.endpoint_ms + self.turn_to_first_audio_ms, 1)


def _percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p * len(ordered)) - 1)]  # nearest rank


def summarize(records: list[TurnRecord]) -> dict[str, dict[str, float]] | None:
    """p50 and p90 of every stage over a call's turns (None if there were none)."""
    if not records:
        return None
    stages = {
        "speech_end_to_audio": [r.speech_end_to_audio_ms for r in records],
        "endpoint": [r.endpoint_ms for r in records],
        "queue": [r.queue_ms for r in records],
        "stt": [r.timings.stt_ms for r in records],
        "translate": [r.timings.translate_ms for r in records],
        "tts": [r.timings.tts_ms for r in records],
    }
    summary = {
        name: {"p50": _percentile(v, 0.5), "p90": _percentile(v, 0.9)} for name, v in stages.items()
    }
    summary["turns"] = {"count": len(records)}
    first = next((r for r in records if r.first_turn), None)
    if first is not None:
        summary["first_turn"] = {"speech_end_to_audio": first.speech_end_to_audio_ms}
    return summary


def format_summary(name: str, summary: dict[str, dict[str, float]]) -> str:
    def span(stage: str) -> str:
        return f"{summary[stage]['p50']:.0f}/{summary[stage]['p90']:.0f}"

    first = summary.get("first_turn", {}).get("speech_end_to_audio")
    return (
        f"{name} summary: {summary['turns']['count']} turns | p50/p90 ms: "
        f"speech end -> audio {span('speech_end_to_audio')} | endpoint {span('endpoint')}, "
        f"queue {span('queue')}, stt {span('stt')}, translate {span('translate')}, "
        f"tts {span('tts')}" + (f" | first turn {first:.0f} ms" if first is not None else "")
    )


class Interpreter:
    def __init__(self, pipeline: ChainedPipeline, output: PhoneLeg, name: str = "turns") -> None:
        self.pipeline, self.output, self.name = pipeline, output, name
        self.records: list[TurnRecord] = []
        self.errors: list[str] = []
        self._queue: asyncio.Queue[tuple[TurnEnded, float]] = asyncio.Queue()
        self._worker = asyncio.create_task(self._run())

    async def on_turn(self, turn: TurnEnded) -> None:
        await self._queue.put((turn, time.perf_counter()))

    async def _run(self) -> None:
        while True:
            turn, detected_at = await self._queue.get()
            try:
                await self._translate(turn, detected_at)
            except ProviderError as exc:
                log.warning("translation failed: %s", exc)
                self.errors.append(str(exc))
            finally:
                self._queue.task_done()

    async def _translate(self, turn: TurnEnded, detected_at: float) -> None:
        queue_ms = round((time.perf_counter() - detected_at) * 1000, 1)
        result = await self.pipeline.translate_turn(turn.pcm16, turn.sample_rate)
        if result.speech is None:
            return  # no words were heard
        first_audio_ms = round((time.perf_counter() - detected_at) * 1000, 1)
        await self.output.play(result.speech.pcm16, result.speech.sample_rate)
        record = TurnRecord(
            result.source_text,
            result.translated_text,
            result.timings,
            first_audio_ms,
            endpoint_ms=turn.endpoint_ms,
            queue_ms=queue_ms,
            first_turn=not self.records,
        )
        self.records.append(record)
        log.info(
            "%s turn: %r -> %r | speech end -> audio %.0f ms = endpoint %.0f + queue %.0f"
            " + stt %.0f + translate %.0f + tts %.0f (+ %.0f other)%s",
            self.name,
            record.source_text,
            record.translated_text,
            record.speech_end_to_audio_ms,
            record.endpoint_ms,
            record.queue_ms,
            record.timings.stt_ms,
            record.timings.translate_ms,
            record.timings.tts_ms,
            first_audio_ms - queue_ms - record.timings.total_ms,
            " | first turn" if record.first_turn else "",
        )

    async def drain(self) -> None:
        """Wait until every queued turn has been translated and played."""
        await self._queue.join()

    async def close(self) -> None:
        self._worker.cancel()
        summary = summarize(self.records)
        if summary is not None:
            log.info(format_summary(self.name, summary))
