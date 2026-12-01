"""Each translated turn records every stage from the speaker stopping to the
translation being sent, and a call ends with a p50/p90 summary per stage."""

import asyncio
import json
import logging

from crossline.interpreter import Interpreter, TurnRecord, summarize
from crossline.pipeline.chained import ChainedPipeline, Timings
from crossline.providers.base import ProviderError
from crossline.providers.fake import FakeSpeechToText, FakeTextToSpeech, FakeTranslator
from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import TurnEnded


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
