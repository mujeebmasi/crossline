"""A phone leg turns Twilio audio into finished turns, plays speech back in 20 ms
pieces with a mark, and clears playback when the caller interrupts."""

import asyncio
import base64
import json

from phone_audio import media_messages, silence, speech, start_message

from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import TurnEnded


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
        if isinstance(turn, TurnEnded):  # sentences only (speech starts come too)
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
        if isinstance(turn, TurnEnded):  # sentences only (speech starts come too)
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
        if isinstance(turn, TurnEnded):  # sentences only (speech starts come too)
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
        if isinstance(turn, TurnEnded):  # sentences only (speech starts come too)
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
        if isinstance(turn, TurnEnded):  # sentences only (speech starts come too)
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
    await leg.begin_stream()
    assert not leg.playing  # nothing audible yet, so nothing to guard or interrupt
    assert await leg.stream_chunk(b"\xff" * 100) is True  # not a full frame yet
    assert wire.events("media") == []
    assert await leg.stream_chunk(b"\xff" * 300) is True  # 400 bytes: 2 frames + 80 left
    assert len(wire.events("media")) == 2
    assert leg.playing  # echo guard and barge-in are active once audio has gone out
    name = await leg.end_stream()  # the last 80 bytes, then the mark
    assert len(wire.events("media")) == 3 and wire.sent[-1]["event"] == "mark"
    assert wire.sent[-1]["mark"]["name"] == name and leg.playing
    await leg.handle(json.dumps({"event": "mark", "mark": {"name": name}}))
    assert not leg.playing


async def test_interrupting_a_stream_drops_the_rest():
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    await leg.begin_stream()
    await leg.stream_chunk(b"\xff" * 320)
    await leg.clear()  # the caller talked over us
    assert await leg.stream_chunk(b"\xff" * 320) is False
    assert await leg.end_stream() is None
    assert len(wire.events("media")) == 2  # nothing sent after the clear
    assert wire.events("mark") == [] and not leg.playing


async def test_speech_before_the_first_streamed_piece_does_not_cancel_the_reply():
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    await feed(leg, silence(400))
    await leg.begin_stream()  # Sarvam hasn't sent anything yet
    assert not leg.playing  # nothing is playing, so nothing to interrupt or guard
    await feed(leg, speech(600))  # the listener says "haan?" while we wait
    assert wire.events("clear") == []
    assert await leg.stream_chunk(b"\xff" * 320) is True  # the reply still plays
    assert len(wire.events("media")) == 2 and leg.playing


async def test_an_interruption_mid_piece_stops_the_rest_of_that_piece():
    sent = []
    leg = None

    async def send(message):
        sent.append(json.loads(message)["event"])
        if sent == ["media"]:
            await leg.clear()  # the caller talks over us right after the first frame

    leg = PhoneLeg(send)
    await leg.handle(start_message())
    await leg.begin_stream()
    assert await leg.stream_chunk(b"\xff" * 1600) is False  # 10 frames offered
    assert await leg.end_stream() is None
    assert sent.count("media") == 1 and "mark" not in sent  # nothing after the clear


async def test_a_whole_clip_waits_for_a_stream_on_the_same_leg_to_finish():
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    await leg.begin_stream()
    await leg.stream_chunk(b"\xff" * 320)
    briefing = asyncio.create_task(leg.play(b"\x00\x10" * 3200, 16000))  # 0.2 s clip
    await asyncio.sleep(0.01)
    assert len(wire.events("media")) == 2  # the clip didn't splice into the stream
    await leg.stream_chunk(b"\xff" * 160)
    await leg.end_stream()
    await briefing
    events = [m["event"] for m in wire.sent]
    first_mark = events.index("mark")
    assert events[:first_mark] == ["media"] * 3  # the whole stream, then its mark
    assert "media" in events[first_mark:]  # then the clip


async def test_the_start_of_speech_is_passed_on_too():
    from crossline.turn.detector import SpeechStarted

    events = []

    async def handler(event):
        events.append(type(event).__name__)

    async def send(_m):
        pass

    leg = PhoneLeg(send, on_turn=handler)
    await leg._detected([SpeechStarted(at_ms=0)])
    assert events == ["SpeechStarted"]


async def test_a_short_loud_bump_while_we_play_does_not_cut_the_translation_off():
    # Call 12: a blip as the reply began stopped it after 0.2 s (logged "interruptions 1").
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    await feed(leg, silence(400))
    await leg.play(b"\x00\x10" * 16000, 16000)
    await feed(leg, speech(100) + silence(600))  # a bump on the line, loud enough to pass
    assert wire.events("clear") == [] and leg.playing and leg.barge_ins == 0


async def test_after_an_interruption_the_echo_of_what_already_played_is_not_a_sentence():
    # Call 12: the 0.2 s that had played came back through the mic and became "Crossline."
    turns = []

    async def on_turn(turn):
        if isinstance(turn, TurnEnded):
            turns.append(turn)

    leg = PhoneLeg(Wire().send, on_turn=on_turn)
    await leg.handle(start_message())
    await feed(leg, silence(400))
    await leg.play(b"\x00\x10" * 16000, 16000)
    await leg.clear()  # interrupted
    await feed(leg, speech(450, amplitude=ECHO) + silence(800))
    assert turns == []


async def test_the_leg_knows_when_its_person_is_in_the_middle_of_a_sentence():
    leg = PhoneLeg(Wire().send)
    await leg.handle(start_message())
    await feed(leg, silence(400) + speech(100))
    assert not leg.listener_talking  # a blip is not someone talking
    await feed(leg, speech(500))
    assert leg.listener_talking
    await feed(leg, silence(700))  # their turn ended
    assert not leg.listener_talking


async def test_the_end_of_a_reply_is_passed_on_too():
    from crossline.turn.detector import TurnDone

    events = []

    async def handler(event):
        events.append(type(event).__name__)

    leg = PhoneLeg(Wire().send, on_turn=handler)
    await leg._detected([TurnDone(at_ms=0)])
    assert events == ["TurnDone"]


async def test_a_leg_can_switch_turn_detector_before_audio_arrives():
    from crossline.turn.detector import TurnDetector

    leg = PhoneLeg(Wire().send)
    clauses = TurnDetector(sample_rate=16000, phrase_pause_ms=180)
    leg.use_detector(clauses)
    assert leg._detector is clauses


async def test_an_audio_tap_sees_each_frame_and_its_events_before_the_handler():
    order = []

    async def tap(pcm8k, events):
        order.append(("tap", len(pcm8k), [type(e).__name__ for e in events]))

    async def handler(event):
        order.append(("handler", type(event).__name__))

    leg = PhoneLeg(Wire().send, on_turn=handler)
    leg.audio_tap = tap
    await leg.handle(start_message())
    await feed(leg, silence(400) + speech(300))
    assert all(item[1] == 320 for item in order if item[0] == "tap")  # 20 ms at 8 kHz
    started = next(i for i, item in enumerate(order) if item[0] == "handler")
    assert order[started - 1][2] == ["SpeechStarted"]  # the tap heard it first


async def test_real_speech_tells_the_reply_it_was_talked_over_and_a_blip_does_not():
    told = []

    async def on_interrupt():
        told.append(True)

    leg = PhoneLeg(Wire().send)
    leg.on_interrupt = on_interrupt
    await leg.handle(start_message())
    await feed(leg, silence(400) + speech(100) + silence(700))
    assert told == []
    await feed(leg, speech(600) + silence(700))
    assert told == [True]


async def test_while_closing_messages_play_talking_is_not_an_interruption():
    told = []

    async def on_interrupt():
        told.append(True)

    leg = PhoneLeg(Wire().send)
    leg.on_interrupt, leg.interruptible = on_interrupt, False
    await leg.handle(start_message())
    await feed(leg, silence(400) + speech(600) + silence(700))
    assert told == []


async def test_half_duplex_closes_the_mic_while_the_translation_plays():
    turns = []

    async def on_turn(turn):
        if isinstance(turn, TurnEnded):
            turns.append(turn)

    wire = Wire()
    leg = PhoneLeg(wire.send, on_turn=on_turn)
    leg.half_duplex = True
    await leg.handle(start_message())
    await feed(leg, silence(400))
    name = await leg.play(b"\x00\x10" * 16000, 16000)
    await feed(leg, speech(600) + silence(700))  # loud, but the mic is closed
    assert wire.events("clear") == [] and turns == []
    await leg.handle(json.dumps({"event": "mark", "mark": {"name": name}}))
    await feed(leg, silence(700) + speech(600) + silence(700))  # released at once
    assert len(turns) == 1


async def test_a_short_okay_over_a_reply_does_not_cut_it_off():
    # Call 16: "haan"/"okay" over the translation stopped it and dropped the rest.
    from crossline.turn.detector import TurnDetector

    wire, told = Wire(), []

    async def on_interrupt():
        told.append(True)

    leg = PhoneLeg(wire.send, detector=TurnDetector(sample_rate=16000, interrupt_ms=1000))
    leg.on_interrupt = on_interrupt
    await leg.handle(start_message())
    await feed(leg, silence(400))
    await leg.play(b"\x00\x10" * 48000, 16000)  # a 3 s reply
    await feed(leg, speech(600) + silence(300))  # "haan, okay"
    assert wire.events("clear") == [] and told == [] and leg.playing
    await feed(leg, speech(1400))  # really talking over it
    assert len(wire.events("clear")) == 1 and told == [True] and leg.barge_ins == 1


async def test_a_sound_too_short_to_be_speech_is_passed_on_as_noise():
    # The interpreter holds a translation while the speaker may be carrying on;
    # it needs to hear when that sound turned out to be a cough.
    from crossline.turn.detector import NoiseIgnored

    events = []

    async def on_turn(event):
        events.append(event)

    leg = PhoneLeg(Wire().send, on_turn=on_turn)
    await leg.handle(start_message())
    await feed(leg, silence(400) + speech(100) + silence(700))
    assert any(isinstance(e, NoiseIgnored) for e in events) and leg.noise_ignored == 1


async def test_an_acknowledgement_stops_as_soon_as_the_caller_speaks():
    # Senior review: "one moment" is never worth talking over a caller.
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start_message())
    await feed(leg, silence(400))
    await leg.play(b"\x00\x10" * 16000, 16000, soft=True)
    await feed(leg, speech(100) + silence(100))  # the first sound of them speaking
    assert len(wire.events("clear")) == 1 and not leg.playing
    assert leg.barge_ins == 0  # not a reply they talked over
