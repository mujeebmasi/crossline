"""A phone leg turns Twilio audio into finished turns, plays speech back in 20 ms
pieces with a mark, and clears playback when the caller interrupts."""

import asyncio
import base64
import json

from phone_audio import media_messages, silence, speech, start_message

from crossline.telephony.leg import PhoneLeg


class Wire:
    """Collects what the leg sends to Twilio."""

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    def events(self, name: str) -> list[dict]:
        return [m for m in self.sent if m["event"] == name]


async def feed(leg: PhoneLeg, pcm8k: bytes) -> None:
    for message in media_messages(pcm8k):
        await leg.handle(message)


async def test_caller_speech_becomes_one_turn_at_16khz():
    turns = []

    async def on_turn(turn):
        turns.append(turn)

    leg = PhoneLeg(Wire().send, on_turn=on_turn)
    await leg.handle(start_message())
    await feed(leg, silence(400) + speech(1000) + silence(800))
    assert len(turns) == 1
    assert turns[0].sample_rate == 16000
    assert abs(turns[0].speech_ms - 1000) <= 60
    assert leg.stream_sid == "MZtest" and leg.call_sid == "CAtest"


async def test_play_sends_20ms_mulaw_pieces_then_a_mark():
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    pcm16k = b"\x00\x10" * 16000  # 1 s at 16 kHz
    name = await leg.play(pcm16k, 16000)
    media = wire.events("media")
    assert len(media) == 50  # 1 s = 50 pieces of 20 ms
    assert all(len(base64.b64decode(m["media"]["payload"])) == 160 for m in media)
    assert wire.sent[-1] == {"event": "mark", "streamSid": "MZtest", "mark": {"name": name}}
    assert leg.playing


async def test_playing_stops_when_twilio_echoes_the_mark():
    leg = PhoneLeg(Wire().send)
    await leg.handle(start_message())
    name = await leg.play(b"\x00\x00" * 1600, 16000)
    await leg.handle(json.dumps({"event": "mark", "mark": {"name": name}}))
    assert not leg.playing


async def test_wait_until_played_returns_once_the_mark_is_echoed():
    leg = PhoneLeg(Wire().send)
    await leg.handle(start_message())
    name = await leg.play(b"\x00\x00" * 1600, 16000)
    waiting = asyncio.create_task(leg.wait_until_played(1.0))
    await asyncio.sleep(0)
    assert not waiting.done()
    await leg.handle(json.dumps({"event": "mark", "mark": {"name": name}}))
    assert await waiting is True


async def test_wait_until_played_gives_up_after_the_timeout():
    leg = PhoneLeg(Wire().send)
    await leg.handle(start_message())
    await leg.play(b"\x00\x00" * 1600, 16000)
    assert await leg.wait_until_played(0.05) is False


async def test_wait_until_played_is_true_at_once_when_nothing_plays_or_the_call_ended():
    leg = PhoneLeg(Wire().send)
    await leg.handle(start_message())
    assert await leg.wait_until_played(0.05) is True
    await leg.play(b"\x00\x00" * 1600, 16000)
    await leg.handle(json.dumps({"event": "stop", "stop": {}}))
    assert await leg.wait_until_played(0.05) is True


ECHO = 0.02  # our own audio leaking back through the phone: speech-like but quieter


async def test_quiet_sound_while_we_play_is_treated_as_echo():
    turns = []

    async def on_turn(turn):
        turns.append(turn)

    wire = Wire()
    leg = PhoneLeg(wire.send, on_turn=on_turn)
    await leg.handle(start_message())
    await feed(leg, silence(400))
    await leg.play(b"\x00\x10" * 32000, 16000)  # 2 s of translation playing
    await feed(leg, speech(900, amplitude=ECHO) + silence(800))
    assert wire.events("clear") == []  # playback is not cut off
    assert turns == []  # and the echo is not translated as a new sentence
    assert leg.echo_blocked_ms >= 800


async def test_quiet_echo_right_after_playback_is_also_ignored():
    turns = []

    async def on_turn(turn):
        turns.append(turn)

    leg = PhoneLeg(Wire().send, on_turn=on_turn)
    await leg.handle(start_message())
    name = await leg.play(b"\x00\x10" * 1600, 16000)
    await leg.handle(json.dumps({"event": "mark", "mark": {"name": name}}))  # just finished
    await feed(leg, speech(400, amplitude=ECHO) + silence(800))  # the echo's tail
    assert turns == []


async def test_quiet_speech_is_heard_normally_when_we_are_not_playing():
    turns = []

    async def on_turn(turn):
        turns.append(turn)

    leg = PhoneLeg(Wire().send, on_turn=on_turn)
    await leg.handle(start_message())
    name = await leg.play(b"\x00\x10" * 1600, 16000)
    await leg.handle(json.dumps({"event": "mark", "mark": {"name": name}}))
    await feed(leg, silence(700))  # past the echo tail
    await feed(leg, speech(900, amplitude=ECHO) + silence(800))  # a soft-spoken caller
    assert len(turns) == 1 and leg.echo_blocked_ms < 600


async def test_caller_interrupting_playback_sends_clear():
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    await feed(leg, silence(400))
    await leg.play(b"\x00\x10" * 16000, 16000)
    await feed(leg, speech(600))  # caller talks over our audio
    assert wire.events("clear") == [{"event": "clear", "streamSid": "MZtest"}]
    assert not leg.playing and leg.barge_ins == 1


async def test_no_clear_when_nothing_is_playing():
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    await feed(leg, silence(400) + speech(600) + silence(700))
    assert wire.events("clear") == []


async def test_stop_flushes_unfinished_speech_and_ends_the_leg():
    turns = []

    async def on_turn(turn):
        turns.append(turn)

    leg = PhoneLeg(Wire().send, on_turn=on_turn)
    await leg.handle(start_message())
    await feed(leg, silence(300) + speech(900))
    await leg.handle('{"event": "stop", "stop": {}}')
    assert len(turns) == 1 and turns[0].reason == "flush" and leg.ended.is_set()


async def test_start_handler_gets_custom_parameters():
    started = []

    async def on_start(start):
        started.append(start)

    leg = PhoneLeg(Wire().send, on_start=on_start)
    await leg.handle(
        json.dumps(
            {
                "event": "start",
                "start": {
                    "streamSid": "MZ9",
                    "callSid": "CA9",
                    "customParameters": {"bridge": "b1", "role": "agent"},
                },
            }
        )
    )
    assert started[0].custom_parameters == {"bridge": "b1", "role": "agent"}
    assert leg.parameters["role"] == "agent"


async def test_streamed_audio_goes_out_as_20ms_frames_then_one_mark():
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    leg.begin_stream()
    assert leg.playing  # echo guard and barge-in are active from the first chunk
    assert await leg.stream_chunk(b"\xff" * 100) is True  # not a full frame yet
    assert wire.events("media") == []
    assert await leg.stream_chunk(b"\xff" * 300) is True  # 400 bytes: 2 frames + 80 left
    assert len(wire.events("media")) == 2
    name = await leg.end_stream()  # the last 80 bytes, then the mark
    assert len(wire.events("media")) == 3 and wire.sent[-1]["event"] == "mark"
    assert wire.sent[-1]["mark"]["name"] == name and leg.playing
    await leg.handle(json.dumps({"event": "mark", "mark": {"name": name}}))
    assert not leg.playing


async def test_interrupting_a_stream_drops_the_rest():
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    leg.begin_stream()
    await leg.stream_chunk(b"\xff" * 320)
    await leg.clear()  # the caller talked over us
    assert await leg.stream_chunk(b"\xff" * 320) is False
    assert await leg.end_stream() is None
    assert len(wire.events("media")) == 2  # nothing sent after the clear
    assert wire.events("mark") == [] and not leg.playing
