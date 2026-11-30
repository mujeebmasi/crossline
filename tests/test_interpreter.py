"""Each translated turn records every stage from the speaker stopping to the
translation being sent, and a call ends with a p50/p90 summary per stage."""

import json
import logging

from crossline.interpreter import Interpreter, TurnRecord, summarize
from crossline.pipeline.chained import ChainedPipeline, Timings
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
    assert summary["turns"] == {"count": 5}
    assert summary["first_turn"] == {"speech_end_to_audio": 100}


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
