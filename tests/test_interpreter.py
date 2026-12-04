"""Each translated turn records every stage from the speaker stopping to the
translation being sent, and a call ends with a p50/p90 summary per stage."""

import asyncio
import json
import logging

from crossline.interpreter import Interpreter, TurnRecord, summarize
from crossline.pipeline.chained import ChainedPipeline, Timings
from crossline.providers.base import ProviderError, Transcript
from crossline.providers.fake import FakeSpeechToText, FakeTextToSpeech, FakeTranslator
from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import NoiseIgnored, SpeechStarted, TurnEnded, TurnMayEnd


async def new_output_leg() -> PhoneLeg:
    async def send(_message: str) -> None:
        pass

    leg = PhoneLeg(send)
    await leg.handle(json.dumps({"event": "start", "start": {"streamSid": "S", "callSid": "CA1"}}))
    return leg


def pipeline(tts_delay_s: float = 0.0) -> ChainedPipeline:
    return ChainedPipeline(
        FakeSpeechToText(), FakeTranslator(), FakeTextToSpeech(delay_s=tts_delay_s), "te", "en"
    )


def turn(endpoint_ms: float = 500) -> TurnEnded:
    return TurnEnded(
        pcm16=b"\x01\x00" * 1600,
        sample_rate=16000,
        speech_ms=900,
        ended_at_ms=1500,
        reason="pause",
        endpoint_ms=endpoint_ms,
    )


def record(total_ms: float, first: bool = False) -> TurnRecord:
    # endpoint 0, so speech_end_to_audio_ms == turn_to_first_audio_ms == total_ms
    return TurnRecord("a", "b", Timings(10, 20, 30), total_ms, 0.0, 0.0, first)


async def test_record_has_every_stage_and_the_speech_end_total():
    interpreter = Interpreter(pipeline(), output=await new_output_leg(), name="caller_to_agent")
    await interpreter.on_turn(turn(endpoint_ms=500))
    await interpreter.drain()
    (rec,) = interpreter.records
    assert rec.endpoint_ms == 500 and rec.first_turn is True
    assert rec.speech_end_to_audio_ms == 500 + rec.turn_to_first_audio_ms
    await interpreter.close()


async def test_a_turn_waiting_behind_a_slow_one_reports_queue_time():
    interpreter = Interpreter(pipeline(tts_delay_s=0.1), output=await new_output_leg())
    await interpreter.on_turn(turn())
    await interpreter.on_turn(turn())
    await interpreter.drain()
    first, second = interpreter.records
    assert first.first_turn is True and second.first_turn is False
    assert second.queue_ms >= 90
    assert second.turn_to_first_audio_ms >= second.queue_ms
    await interpreter.close()


def test_summary_gives_p50_and_p90_per_stage():
    records = [record(100, first=True), record(200), record(300), record(400), record(1000)]
    summary = summarize(records)
    assert summary["speech_end_to_audio"] == {"p50": 300, "p90": 1000}
    assert summary["stt"] == {"p50": 10, "p90": 10}
    assert summary["turns"]["count"] == 5
    assert summary["first_turn"] == {"speech_end_to_audio": 100}


def test_turns_spoken_on_hold_are_counted_but_kept_out_of_the_stats():
    held = TurnRecord("a", "b", Timings(10, 20, 30), 9000, 0.0, 8900, True, held=True)
    summary = summarize([held, record(200), record(300)])
    assert summary["speech_end_to_audio"] == {"p50": 200, "p90": 300}
    assert summary["turns"]["held"] == 1 and "first_turn" not in summary


async def test_failed_turns_are_reported_in_the_summary(caplog):
    class BrokenSpeechToText(FakeSpeechToText):
        async def transcribe(self, pcm16, sample_rate, language):
            raise ProviderError("sarvam", "timed out")

    caplog.set_level(logging.INFO, logger="crossline.interpreter")
    broken = ChainedPipeline(BrokenSpeechToText(), FakeTranslator(), FakeTextToSpeech(), "te", "en")
    interpreter = Interpreter(pipeline(), output=await new_output_leg(), name="x")
    await interpreter.on_turn(turn())
    await interpreter.drain()
    interpreter.pipeline = broken
    await interpreter.on_turn(turn())
    await interpreter.drain()
    await interpreter.close()
    assert any("1 turns" in r.message and "1 failed" in r.message for r in caplog.records)


async def test_an_unexpected_error_skips_that_turn_but_keeps_translating():
    class CrashingSpeechToText(FakeSpeechToText):
        async def transcribe(self, pcm16, sample_rate, language):
            raise RuntimeError("bad response shape")  # not a ProviderError

    interpreter = Interpreter(pipeline(), output=await new_output_leg())
    working = interpreter.pipeline
    interpreter.pipeline = ChainedPipeline(
        CrashingSpeechToText(), FakeTranslator(), FakeTextToSpeech(), "te", "en"
    )
    await interpreter.on_turn(turn())
    await interpreter.drain()
    interpreter.pipeline = working
    await interpreter.on_turn(turn())
    await asyncio.wait_for(interpreter.drain(), timeout=1.0)
    assert len(interpreter.records) == 1  # the next turn was still translated
    assert interpreter.errors == ["RuntimeError: bad response shape"]
    await interpreter.close()


async def test_the_cold_first_turn_is_the_first_one_taken_even_without_words():
    interpreter = Interpreter(pipeline(), output=await new_output_leg())
    silent = TurnEnded(b"", 16000, 900, 1500, "pause", 500)  # no words: nothing recorded
    await interpreter.on_turn(silent)
    await interpreter.on_turn(turn())
    await interpreter.drain()
    (rec,) = interpreter.records
    assert rec.first_turn is False  # the cold turn was the silent one
    await interpreter.close()


def test_summary_of_one_turn_and_of_none():
    summary = summarize([record(250, first=True)])
    assert summary["speech_end_to_audio"] == {"p50": 250, "p90": 250}
    assert summarize([]) is None


async def test_close_logs_a_summary_only_when_there_were_turns(caplog):
    caplog.set_level(logging.INFO, logger="crossline.interpreter")
    quiet = Interpreter(pipeline(), output=await new_output_leg(), name="agent_to_caller")
    await quiet.close()
    assert not any("summary" in r.message for r in caplog.records)

    busy = Interpreter(pipeline(), output=await new_output_leg(), name="caller_to_agent")
    await busy.on_turn(turn())
    await busy.drain()
    await busy.close()
    assert any("caller_to_agent summary: 1 turns" in r.message for r in caplog.records)


class SlowStreamTTS(FakeTextToSpeech):
    """Three 40 ms pieces of phone audio, 50 ms apart."""

    async def stream(self, text, language):
        for _ in range(3):
            await asyncio.sleep(0.05)
            yield b"\xff" * 320


async def test_streamed_voice_starts_playing_at_the_first_piece():
    sent = []

    async def send(message):
        sent.append(json.loads(message)["event"])

    leg = PhoneLeg(send)
    await leg.handle(json.dumps({"event": "start", "start": {"streamSid": "S", "callSid": "CA1"}}))
    p = ChainedPipeline(FakeSpeechToText(), FakeTranslator(), SlowStreamTTS(), "te", "en")
    interpreter = Interpreter(p, output=leg, stream_voice=True)
    await interpreter.on_turn(turn())
    await interpreter.drain()
    (rec,) = interpreter.records
    assert rec.translated_text == "my order hasn't arrived yet"
    assert 40 <= rec.timings.tts_ms < 100  # time to the FIRST piece, not the whole clip
    assert rec.voice_ms >= 140  # the whole voice took ~150 ms
    assert sent.count("media") == 6 and sent[-1] == "mark"  # 3 x 40 ms, then one mark
    await interpreter.close()


async def test_hanging_up_mid_stream_stops_the_worker_cleanly():
    calls = {"n": 0}
    leg = None

    async def send(message):
        calls["n"] += 1
        if leg.ended.is_set():
            raise RuntimeError("websocket is closed")

    leg = PhoneLeg(send)
    await leg.handle(json.dumps({"event": "start", "start": {"streamSid": "S", "callSid": "CA1"}}))
    p = ChainedPipeline(FakeSpeechToText(), FakeTranslator(), SlowStreamTTS(), "te", "en")
    interpreter = Interpreter(p, output=leg, stream_voice=True)
    await interpreter.on_turn(turn())
    await asyncio.sleep(0.07)  # first piece sent, more coming
    leg.ended.set()  # the caller hung up
    await interpreter.close()
    await asyncio.sleep(0.05)
    assert interpreter._worker.done()
    assert interpreter.errors == []  # a hang-up is not an error


async def test_a_reply_never_heard_is_not_recorded_as_played():
    leg = PhoneLeg(lambda m: asyncio.sleep(0))
    await leg.handle(json.dumps({"event": "start", "start": {"streamSid": "S", "callSid": "CA1"}}))

    class InterruptedTTS(FakeTextToSpeech):
        async def stream(self, text, language):
            await leg.clear()  # stopped (e.g. the call is closing) before any audio
            yield b"\xff" * 320

    p = ChainedPipeline(FakeSpeechToText(), FakeTranslator(), InterruptedTTS(), "te", "en")
    interpreter = Interpreter(p, output=leg, stream_voice=True)
    await interpreter.on_turn(turn())
    await interpreter.drain()
    assert interpreter.records == []
    await interpreter.close()


# Early start: understanding begins on the TurnMayEnd hint, before the turn ends.


class CountingSpeechToText(FakeSpeechToText):
    def __init__(self, delay_s: float) -> None:
        super().__init__(delay_s=delay_s)
        self.calls = 0

    async def transcribe(self, pcm16, sample_rate, language):
        self.calls += 1
        return await super().transcribe(pcm16, sample_rate, language)


def slow_pipeline(stt: FakeSpeechToText) -> ChainedPipeline:
    return ChainedPipeline(stt, FakeTranslator(delay_s=0.1), FakeTextToSpeech(), "te", "en")


def hint(pcm16: bytes) -> TurnMayEnd:
    return TurnMayEnd(pcm16=pcm16, sample_rate=16000, at_ms=1200)


async def test_a_hint_starts_translating_early_and_the_turn_reuses_it():
    stt = CountingSpeechToText(delay_s=0.2)
    p = slow_pipeline(stt)
    interpreter = Interpreter(p, output=await new_output_leg())
    the_turn = turn()
    await interpreter.on_turn(hint(the_turn.pcm16))
    await asyncio.sleep(0.25)  # the rest of the pause
    await interpreter.on_turn(the_turn)
    await interpreter.drain()
    (rec,) = interpreter.records
    assert stt.calls == 1
    assert rec.head_start_ms >= 240
    assert rec.turn_to_first_audio_ms < 150  # stt + translate (300 ms) mostly done already
    assert list(p._context) == ["my order hasn't arrived yet"]  # remembered once
    await interpreter.close()


async def test_a_stale_hint_is_dropped_when_the_speaker_carried_on():
    stt = CountingSpeechToText(delay_s=0.2)
    interpreter = Interpreter(slow_pipeline(stt), output=await new_output_leg())
    await interpreter.on_turn(hint(b"\x02\x00" * 800))  # the first half of the turn
    await asyncio.sleep(0.05)
    await interpreter.on_turn(turn())  # the whole turn: different audio
    await interpreter.drain()
    (rec,) = interpreter.records
    assert stt.calls == 2 and rec.head_start_ms == 0
    assert rec.turn_to_first_audio_ms >= 290  # translated from scratch
    assert not interpreter._early  # nothing left running
    await interpreter.close()


async def test_a_hinted_turn_that_fails_is_reported_like_any_other():
    class Broken(FakeSpeechToText):
        async def transcribe(self, pcm16, sample_rate, language):
            raise ProviderError("fake", "down", 503)

    interpreter = Interpreter(slow_pipeline(Broken()), output=await new_output_leg())
    the_turn = turn()
    await interpreter.on_turn(hint(the_turn.pcm16))
    await asyncio.sleep(0.01)
    await interpreter.on_turn(the_turn)
    await interpreter.drain()
    assert interpreter.records == [] and len(interpreter.errors) == 1
    await interpreter.close()


async def test_hints_for_turns_said_on_hold_are_ignored():
    stt = CountingSpeechToText(delay_s=0.0)
    interpreter = Interpreter(slow_pipeline(stt), output=await new_output_leg())
    await interpreter.on_turn(hint(turn().pcm16), held=True)
    await asyncio.sleep(0.01)
    assert stt.calls == 0
    await interpreter.close()


async def test_after_close_turns_and_hints_cost_nothing():
    # Call 10: the agent's line stayed open after the caller hung up, and its
    # sounds kept going to speech-to-text. A closed interpreter ignores them.
    stt = CountingSpeechToText(delay_s=0.0)
    interpreter = Interpreter(slow_pipeline(stt), output=await new_output_leg())
    await interpreter.close()
    the_turn = turn()
    await interpreter.on_turn(hint(the_turn.pcm16))
    await interpreter.on_turn(the_turn)
    await asyncio.sleep(0.05)
    assert stt.calls == 0 and interpreter.records == []


class WarmCounting(FakeTranslator):
    def __init__(self) -> None:
        super().__init__()
        self.warmed = 0

    async def warm(self) -> None:
        self.warmed += 1


async def test_someone_starting_to_speak_warms_the_connections_once():
    from crossline.turn.detector import SpeechStarted

    translator = WarmCounting()
    p = ChainedPipeline(FakeSpeechToText(), translator, FakeTextToSpeech(), "te", "en")
    interpreter = Interpreter(p, output=await new_output_leg())
    await interpreter.on_turn(SpeechStarted(at_ms=0))
    await interpreter.on_turn(SpeechStarted(at_ms=100))  # moments later: no second warm-up
    await asyncio.sleep(0.05)
    assert translator.warmed == 1
    await interpreter.close()
    await interpreter.on_turn(SpeechStarted(at_ms=9000))
    await asyncio.sleep(0.05)
    assert translator.warmed == 1  # closed: nothing


async def test_a_translation_waits_until_the_listener_finishes_their_own_sentence():
    # Call 14: a translation played into Mustafa's ear while he was talking.
    from phone_audio import media_messages, silence, speech

    sent = []

    async def send(message: str) -> None:
        sent.append(json.loads(message)["event"])

    leg = PhoneLeg(send)
    await leg.handle(json.dumps({"event": "start", "start": {"streamSid": "S", "callSid": "CA1"}}))
    for message in media_messages(silence(400) + speech(600)):
        await leg.handle(message)  # the listener is mid-sentence
    interpreter = Interpreter(pipeline(), output=leg)
    await interpreter.on_turn(turn())
    await asyncio.sleep(0.3)
    assert "media" not in sent  # nothing played over them
    for message in media_messages(silence(700)):
        await leg.handle(message)  # they finished
    await interpreter.drain()
    assert "media" in sent
    await interpreter.close()


async def test_a_listener_who_keeps_talking_does_not_hold_the_translation_forever():
    from phone_audio import media_messages, silence, speech

    sent = []

    async def send(message: str) -> None:
        sent.append(json.loads(message)["event"])

    leg = PhoneLeg(send)
    await leg.handle(json.dumps({"event": "start", "start": {"streamSid": "S", "callSid": "CA1"}}))
    for message in media_messages(silence(400) + speech(600)):
        await leg.handle(message)
    interpreter = Interpreter(pipeline(), output=leg, listener_wait_s=0.2)
    await interpreter.on_turn(turn())
    await asyncio.wait_for(interpreter.drain(), 2)
    assert "media" in sent
    await interpreter.close()


# Senior review: "log cache hits separately ... report cached and uncached p50 side
# by side", or a 50 ms cached phrase drags the median down while the pipeline hasn't
# moved.
def test_cached_phrases_are_kept_out_of_the_pipeline_numbers_and_shown_beside_them():
    from dataclasses import replace

    from crossline.interpreter import format_summary

    cached = [replace(record(40), cached=True), replace(record(60), cached=True)]
    summary = summarize([record(1000), record(1200), record(1400), *cached])
    assert summary["speech_end_to_audio"] == {"p50": 1200, "p90": 1400}
    assert summary["cached"] == {"count": 2, "p50": 40}
    assert "cached phrases 2 (p50 40 ms)" in format_summary("x", summary)


async def test_a_phrase_heard_again_is_recorded_as_cached(caplog):
    from crossline.providers.cache import CachedTextToSpeech, CachedTranslator, PhraseCache

    caplog.set_level(logging.INFO, logger="crossline.interpreter")
    cache = PhraseCache()
    cached_pipeline = ChainedPipeline(
        FakeSpeechToText("thank you"),
        CachedTranslator(FakeTranslator(), cache),
        CachedTextToSpeech(FakeTextToSpeech(), cache),
        "en",
        "te",
    )
    interpreter = Interpreter(cached_pipeline, output=await new_output_leg(), stream_voice=True)
    await interpreter.on_turn(turn())
    await interpreter.drain()
    await interpreter.on_turn(turn())
    await interpreter.drain()
    assert [r.cached for r in interpreter.records] == [False, True]
    assert sum("cached phrase" in r.message for r in caplog.records) == 1
    await interpreter.close()


# Call 16: the caller paused mid-sentence, Crossline ended the turn after 0.5 s,
# and the halves were translated apart. Senior review: the first piece of a
# caller's turn always goes out at once (their clock starts when they stop); a
# later piece of the same turn is held up to 350 ms, and joined to the next one
# if they carry on.
FIRST, SECOND, THIRD = b"\x01\x00" * 1600, b"\x02\x00" * 1600, b"\x03\x00" * 1600
NAMES = {
    FIRST: "first",
    SECOND: "second",
    THIRD: "third",
    SECOND + THIRD: "second and third",
    FIRST + SECOND: "first and second",
}


class HeardBy(FakeSpeechToText):
    """Writes down which audio it was given; the text names the pieces."""

    def __init__(self, delay_s: float = 0.0) -> None:
        super().__init__(delay_s=delay_s)
        self.heard: list[bytes] = []

    async def transcribe(self, pcm16, sample_rate, language):
        self.heard.append(pcm16)
        await asyncio.sleep(self.delay_s)
        return Transcript(text=NAMES.get(pcm16, "other"), language=language)


def piece(pcm16: bytes, start_ms: float, end_ms: float) -> TurnEnded:
    """Speech from start_ms to end_ms (the caller's audio clock), ended after 0.5 s."""
    return TurnEnded(pcm16, 16000, end_ms - start_ms, end_ms + 500, "pause", 500, start_ms)


async def joining(delay_s: float = 0.0, rejoin_ms: float | None = 350, **kwargs):
    stt = HeardBy(delay_s=delay_s)
    pipe = ChainedPipeline(stt, FakeTranslator(), FakeTextToSpeech(), "te", "en")
    interpreter = Interpreter(pipe, output=await new_output_leg(), rejoin_ms=rejoin_ms, **kwargs)
    return interpreter, stt


def said(interpreter) -> list[str]:
    return [r.source_text for r in interpreter.records]


async def test_the_first_piece_of_a_turn_is_never_held():
    interpreter, _ = await joining(delay_s=0.05)
    await interpreter.on_turn(piece(FIRST, 0, 1000))
    await interpreter.on_turn(SpeechStarted(at_ms=1600))  # they carry on at once
    await asyncio.sleep(0.3)
    assert said(interpreter) == ["first"]  # out already, not waiting for the rest
    await interpreter.on_turn(piece(SECOND, 1600, 2600))
    await asyncio.wait_for(interpreter.drain(), 2)
    assert said(interpreter) == ["first", "second"]
    await interpreter.close()


async def test_a_later_piece_the_caller_carries_on_is_joined_to_the_next():
    interpreter, stt = await joining(delay_s=0.2)
    await interpreter.on_turn(piece(FIRST, 0, 1000))
    await interpreter.drain()
    await interpreter.on_turn(piece(SECOND, 1600, 2600))  # the same turn, after a pause
    await asyncio.sleep(0.05)
    await interpreter.on_turn(SpeechStarted(at_ms=3200))  # within 350 ms: carrying on
    await asyncio.sleep(0.05)
    await interpreter.on_turn(piece(THIRD, 3200, 4000))
    await asyncio.wait_for(interpreter.drain(), 2)
    assert said(interpreter) == ["first", "second and third"]
    assert stt.heard[-1] == SECOND + THIRD
    await interpreter.close()


async def test_a_later_piece_plays_if_the_caller_does_not_go_on_within_350_ms():
    interpreter, _ = await joining(delay_s=0.5)
    await interpreter.on_turn(piece(FIRST, 0, 1000))
    await interpreter.drain()
    await interpreter.on_turn(piece(SECOND, 1600, 2600))
    await asyncio.sleep(0.4)  # past the 350 ms hold
    await interpreter.on_turn(SpeechStarted(at_ms=3600))
    await interpreter.on_turn(piece(THIRD, 3600, 4400))
    await asyncio.wait_for(interpreter.drain(), 3)
    assert said(interpreter) == ["first", "second", "third"]
    await interpreter.close()


async def test_a_noise_after_a_later_piece_lets_it_play():
    interpreter, _ = await joining(delay_s=0.1)
    await interpreter.on_turn(piece(FIRST, 0, 1000))
    await interpreter.drain()
    await interpreter.on_turn(piece(SECOND, 1600, 2600))
    await interpreter.on_turn(SpeechStarted(at_ms=3200))
    await asyncio.sleep(0.25)
    assert said(interpreter) == ["first"]  # held while it might be the same sentence
    await interpreter.on_turn(NoiseIgnored(duration_ms=100, at_ms=3200))  # a cough
    await asyncio.wait_for(interpreter.drain(), 2)
    assert said(interpreter) == ["first", "second"]
    await interpreter.close()


async def test_a_piece_long_after_the_last_one_starts_a_new_turn():
    interpreter, _ = await joining(delay_s=0.2)
    await interpreter.on_turn(piece(FIRST, 0, 1000))
    await interpreter.drain()
    await interpreter.on_turn(piece(SECOND, 6000, 7000))  # after the agent's answer: a new turn
    await interpreter.on_turn(SpeechStarted(at_ms=7600))
    await interpreter.on_turn(piece(THIRD, 7600, 8400))
    await asyncio.wait_for(interpreter.drain(), 2)
    assert said(interpreter) == ["first", "second", "third"]
    await interpreter.close()


async def test_without_rejoining_each_piece_is_its_own_sentence():
    interpreter, _ = await joining(delay_s=0.2, rejoin_ms=None)
    await interpreter.on_turn(piece(FIRST, 0, 1000))
    await interpreter.drain()
    await interpreter.on_turn(piece(SECOND, 1600, 2600))
    await interpreter.on_turn(SpeechStarted(at_ms=3200))
    await interpreter.on_turn(piece(THIRD, 3200, 4000))
    await asyncio.wait_for(interpreter.drain(), 2)
    assert said(interpreter) == ["first", "second", "third"]
    await interpreter.close()


async def test_an_early_start_on_the_joined_sentence_uses_both_pieces():
    interpreter, _ = await joining(delay_s=0.2)
    await interpreter.on_turn(piece(FIRST, 0, 1000))
    await interpreter.drain()
    await interpreter.on_turn(piece(SECOND, 1600, 2600))
    await interpreter.on_turn(SpeechStarted(at_ms=3200))
    await interpreter.on_turn(TurnMayEnd(THIRD, 16000, at_ms=4200))
    await asyncio.sleep(0.05)
    await interpreter.on_turn(piece(THIRD, 3200, 4000))
    await asyncio.wait_for(interpreter.drain(), 2)
    assert said(interpreter)[-1] == "second and third"
    assert interpreter.records[-1].early_start
    await interpreter.close()


async def test_the_start_of_each_caller_turn_is_announced_once():
    # Senior review: an acknowledgement ("one moment") once per turn, not per piece.
    turns = []

    async def new_turn():
        turns.append(True)

    interpreter, _ = await joining(on_new_turn=new_turn)
    await interpreter.on_turn(piece(FIRST, 0, 1000))
    await interpreter.on_turn(piece(SECOND, 1600, 2600))  # same turn
    await interpreter.on_turn(piece(THIRD, 9000, 9800))  # a new turn
    await asyncio.wait_for(interpreter.drain(), 2)
    assert len(turns) == 2
    await interpreter.close()
