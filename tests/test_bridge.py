"""Two legs translated both ways, with a hold message, a briefing, waiting turns
and hang-up of the other side."""

import asyncio
import json

from phone_audio import media_messages, silence, speech

from crossline.bridge import Bridge
from crossline.pipeline.chained import ChainedPipeline
from crossline.providers.fake import FakeSpeechToText, FakeTextToSpeech, FakeTranslator
from crossline.telephony.leg import PhoneLeg


class Wire:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    def count(self, event: str) -> int:
        return sum(m["event"] == event for m in self.sent)


def start(sid: str) -> str:
    return json.dumps({"event": "start", "start": {"streamSid": sid, "callSid": "CA" + sid}})


class SpyTTS(FakeTextToSpeech):
    def __init__(self) -> None:
        super().__init__()
        self.said: list[tuple[str, str]] = []

    async def synthesize(self, text, language):
        self.said.append((text, language))
        return await super().synthesize(text, language)


def make_bridge(**kwargs):
    to_agent_tts, to_caller_tts = SpyTTS(), SpyTTS()
    to_agent = ChainedPipeline(
        FakeSpeechToText("naa order raaledu"),
        FakeTranslator({"naa order raaledu": "my order hasn't come"}),
        to_agent_tts,
        source="te",
        target="en",
    )
    to_caller = ChainedPipeline(
        FakeSpeechToText("what is your order number"),
        FakeTranslator({"what is your order number": "mee order number enti"}),
        to_caller_tts,
        source="en",
        target="te",
    )
    bridge = Bridge("b1", to_agent, to_caller, **kwargs)
    return bridge, to_agent_tts, to_caller_tts


async def new_leg(sid: str) -> tuple[PhoneLeg, Wire]:
    wire = Wire()
    leg = PhoneLeg(wire.send)
    await leg.handle(start(sid))
    return leg, wire


async def talk(leg: PhoneLeg) -> None:
    for m in media_messages(silence(300) + speech(900) + silence(800)):
        await leg.handle(m)


async def test_caller_hears_hold_message_until_agent_joins():
    bridge, _, to_caller_tts = make_bridge(hold_message="dayachesi aagandi")
    caller, wire = await new_leg("C")
    await bridge.attach("caller", caller)
    assert to_caller_tts.said == [("dayachesi aagandi", "te")]
    assert wire.count("media") > 0 and not bridge.connected


async def test_turns_said_before_the_agent_joins_are_translated_after():
    bridge, to_agent_tts, _ = make_bridge()
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    await talk(caller)
    agent, agent_wire = await new_leg("A")
    await bridge.attach("agent", agent)
    await bridge.drain()
    assert ("my order hasn't come", "en") in to_agent_tts.said
    assert agent_wire.count("media") > 0


async def test_a_turn_said_on_hold_is_timed_from_when_the_caller_stopped():
    bridge, _, _ = make_bridge()
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    await talk(caller)  # said while the agent's phone rings
    await asyncio.sleep(0.1)
    agent, _ = await new_leg("A")
    await bridge.attach("agent", agent)
    await bridge.drain()
    (rec,) = bridge.records["caller_to_agent"]
    assert rec.held is True and rec.queue_ms >= 90


async def test_agent_is_briefed_first_then_both_directions_translate():
    bridge, to_agent_tts, to_caller_tts = make_bridge(briefing="Customer's order is late.")
    caller, caller_wire = await new_leg("C")
    agent, agent_wire = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    assert to_agent_tts.said[0] == ("Customer's order is late.", "en")
    await talk(caller)
    await talk(agent)
    await bridge.drain()
    assert ("my order hasn't come", "en") in to_agent_tts.said
    assert ("mee order number enti", "te") in to_caller_tts.said
    records = bridge.records
    assert records["caller_to_agent"][0].translated_text == "my order hasn't come"
    assert records["agent_to_caller"][0].translated_text == "mee order number enti"


async def test_when_one_side_hangs_up_the_other_is_hung_up():
    hung_up = []

    async def hang_up(call_sid):
        hung_up.append(call_sid)

    bridge, _, _ = make_bridge(hang_up=hang_up)
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    await bridge.leg_ended("caller")
    await bridge.leg_ended("agent")  # second end is ignored
    assert hung_up == ["CAA"] and bridge.ended
    await asyncio.sleep(0)


async def test_caller_hanging_up_while_the_agent_rings_ends_the_agents_call():
    hung_up = []

    async def hang_up(call_sid):
        hung_up.append(call_sid)

    bridge, _, _ = make_bridge(hang_up=hang_up)
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    await bridge.call_placed("agent", "CAagent")  # ringing, not answered yet
    await bridge.leg_ended("caller")
    assert hung_up == ["CAagent"]


async def test_a_call_placed_after_the_bridge_ended_is_ended_at_once():
    hung_up = []

    async def hang_up(call_sid):
        hung_up.append(call_sid)

    bridge, _, _ = make_bridge(hang_up=hang_up)
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    await bridge.leg_ended("caller")  # caller gave up before Twilio returned the agent's call
    await bridge.call_placed("agent", "CAagent")
    assert hung_up == ["CAagent"]


# ---- the other person never answers ----------------------------------------


def unanswered_bridge(**kwargs):
    hung_up = []

    async def hang_up(call_sid):
        hung_up.append(call_sid)

    kwargs = {
        "unavailable_message": "evaru andubaatulo leru",
        "caller_unreachable_message": "The caller couldn't be reached.",
        "hang_up": hang_up,
        "play_wait_s": 0.05,  # no mark is echoed in these tests
        **kwargs,
    }
    bridge, to_agent_tts, to_caller_tts = make_bridge(**kwargs)
    return bridge, to_agent_tts, to_caller_tts, hung_up


async def test_agent_no_answer_tells_the_caller_and_hangs_up():
    bridge, _, to_caller_tts, hung_up = unanswered_bridge()
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    await bridge.leg_unavailable("agent", "no-answer")
    assert to_caller_tts.said[-1] == ("evaru andubaatulo leru", "te")
    assert hung_up == ["CAC"] and bridge.ended


async def test_no_answer_before_the_caller_joins_is_handled_when_they_join():
    bridge, _, to_caller_tts, hung_up = unanswered_bridge(hold_message="dayachesi aagandi")
    await bridge.leg_unavailable("agent", "busy")
    assert hung_up == []
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    await bridge.closing  # runs in the background so the caller's stream keeps being read
    assert to_caller_tts.said == [("evaru andubaatulo leru", "te")]  # no hold message
    assert hung_up == ["CAC"] and bridge.ended


async def test_caller_unreachable_tells_the_agent_in_english():
    bridge, to_agent_tts, _, hung_up = unanswered_bridge(briefing="Order is late.")
    agent, _ = await new_leg("A")
    await bridge.attach("agent", agent)
    await bridge.leg_unavailable("caller", "failed")
    assert to_agent_tts.said[-1] == ("The caller couldn't be reached.", "en")
    assert hung_up == ["CAA"] and bridge.ended


async def test_unreachable_caller_stops_the_agents_phone_ringing():
    bridge, to_agent_tts, _, hung_up = unanswered_bridge()
    await bridge.call_placed("agent", "CAagent")  # /bridge/start rang both phones
    await bridge.leg_unavailable("caller", "no-answer")
    assert hung_up == ["CAagent"] and bridge.ended
    assert to_agent_tts.said == []  # nobody to tell: the agent never picked up


async def test_unavailable_is_ignored_once_connected_or_after_a_normal_end():
    bridge, to_agent_tts, to_caller_tts, hung_up = unanswered_bridge()
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    await bridge.leg_unavailable("agent", "completed")
    await bridge.leg_unavailable("agent", "no-answer")
    assert hung_up == [] and not bridge.ended
    assert ("evaru andubaatulo leru", "te") not in to_caller_tts.said


async def test_caller_talking_over_the_closing_message_doesnt_cut_it_off():
    bridge, _, _, hung_up = unanswered_bridge(play_wait_s=0.3)
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    closing = asyncio.create_task(bridge.leg_unavailable("agent", "no-answer"))
    await asyncio.sleep(0.01)  # the closing message is playing
    await talk(caller)  # "hello?"
    await asyncio.sleep(0.05)
    assert hung_up == []  # still waiting for the message to finish
    await closing
    assert hung_up == ["CAC"]


async def test_closing_message_replaces_the_hold_message_and_is_heard_in_full():
    bridge, _, _, hung_up = unanswered_bridge(hold_message="dayachesi aagandi")
    caller, wire = await new_leg("C")
    await bridge.attach("caller", caller)  # hold message playing, no mark echoed yet
    hold_end = len(wire.sent)
    loop = asyncio.get_running_loop()
    started = loop.time()
    await bridge.leg_unavailable("agent", "busy")
    elapsed = loop.time() - started
    assert wire.sent[hold_end]["event"] == "clear"  # rest of the hold message dropped first
    assert elapsed >= 0.22  # waited at least as long as the message (22 chars x 10 ms)
    assert hung_up == ["CAC"]


async def test_hold_message_is_dropped_if_no_one_answered_while_it_was_prepared():
    gate = asyncio.Event()

    class SlowHoldTTS(SpyTTS):
        async def synthesize(self, text, language):
            if text == "dayachesi aagandi":
                await gate.wait()
            return await super().synthesize(text, language)

    bridge, _, _, hung_up = unanswered_bridge(hold_message="dayachesi aagandi")
    bridge.agent_to_caller.tts = SlowHoldTTS()
    caller, _ = await new_leg("C")
    played = []
    real_play = caller.play

    async def spy_play(pcm16, sample_rate):
        played.append(len(pcm16))
        return await real_play(pcm16, sample_rate)

    caller.play = spy_play
    attaching = asyncio.create_task(bridge.attach("caller", caller))
    await asyncio.sleep(0)  # hold message is being prepared
    await bridge.leg_unavailable("agent", "busy")
    gate.set()
    await attaching
    assert len(played) == 1  # only the closing message, never "please wait" after it
    assert hung_up == ["CAC"]


async def test_completed_counts_only_if_that_side_never_joined_and_acts_once():
    bridge, _, to_caller_tts, hung_up = unanswered_bridge()
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    await bridge.leg_unavailable("agent", "ringing")  # not a final status
    assert hung_up == []
    await bridge.leg_unavailable("agent", "completed")  # agent never joined
    await bridge.leg_unavailable("agent", "completed")  # duplicate report
    assert hung_up == ["CAC"]
    assert to_caller_tts.said.count(("evaru andubaatulo leru", "te")) == 1


async def test_bridge_streams_the_voice_both_ways_when_asked():
    bridge, _, _ = make_bridge(stream_voice=True)
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    assert bridge._to_agent.stream_voice and bridge._to_caller.stream_voice


async def test_hold_message_is_skipped_if_the_agent_joined_while_it_was_prepared():
    gate = asyncio.Event()

    class SlowHoldTTS(SpyTTS):
        async def synthesize(self, text, language):
            if text == "dayachesi aagandi":
                await gate.wait()
            return await super().synthesize(text, language)

    bridge, _, _ = make_bridge(hold_message="dayachesi aagandi")
    bridge.agent_to_caller.tts = SlowHoldTTS()
    caller, caller_wire = await new_leg("C")
    attaching = asyncio.create_task(bridge.attach("caller", caller))
    await asyncio.sleep(0)  # hold message is being prepared
    agent, _ = await new_leg("A")
    await bridge.attach("agent", agent)  # agent answers quickly: now connected
    gate.set()
    await attaching
    assert caller_wire.count("media") == 0  # no "please wait" once they're talking


async def test_a_briefing_in_the_callers_language_is_translated_for_the_agent():
    bridge, to_agent_tts, _ = make_bridge(briefing="ఆర్డర్ ఆలస్యం")  # Telugu, from Bolna
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    assert to_agent_tts.said[0] == ("[en] ఆర్డర్ ఆలస్యం", "en")  # FakeTranslator's marker


async def test_an_early_start_hint_said_on_hold_is_not_kept():
    from crossline.turn.detector import TurnMayEnd

    def fake() -> ChainedPipeline:
        return ChainedPipeline(FakeSpeechToText(), FakeTranslator(), FakeTextToSpeech(), "te", "en")

    bridge = Bridge("b1", fake(), fake())
    hint = TurnMayEnd(pcm16=bytes(1600), sample_rate=16000, at_ms=900)
    await bridge._caller_turn(hint)
    assert bridge._waiting == []


# Following the caller's language.


async def test_hold_message_and_replies_follow_the_language_of_bolnas_summary():
    from crossline.languages import CallLanguage
    from crossline.messages import HOLD_EN, Messages

    hold = Messages(HOLD_EN, {}, FakeTranslator())
    bridge, _, to_caller_tts = make_bridge(
        hold_message=hold, language=CallLanguage("te", hint="ஆர்டர் தாமதம்")
    )
    caller, _ = await new_leg("C")
    await bridge.attach("caller", caller)
    assert to_caller_tts.said == [(f"[ta] {HOLD_EN}", "ta")]
    assert bridge.agent_to_caller.target == "ta"


async def test_a_caller_switching_to_hindi_hears_the_next_reply_in_hindi():
    from crossline.languages import CallLanguage

    bridge, _, to_caller_tts = make_bridge(language=CallLanguage("te"))
    bridge.caller_to_agent.stt = FakeSpeechToText("naa order raaledu", detected="hi")
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    for m in media_messages(silence(300) + speech(1500) + silence(800)):
        await caller.handle(m)
    await bridge.drain()
    assert bridge.language.current == "hi" and bridge.agent_to_caller.target == "hi"
    await talk(agent)
    await bridge.drain()
    assert to_caller_tts.said[-1][1] == "hi"


async def test_a_short_word_in_another_language_does_not_switch():
    from crossline.languages import CallLanguage

    bridge, _, _ = make_bridge(language=CallLanguage("te"))
    bridge.caller_to_agent.stt = FakeSpeechToText("haan", detected="hi")
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    for m in media_messages(silence(300) + speech(500) + silence(800)):
        await caller.handle(m)
    await bridge.drain()
    assert bridge.language.current == "te"


async def test_without_a_language_the_bridge_keeps_its_pipelines_language():
    bridge, _, _ = make_bridge()
    assert bridge.language.current == "te" and not bridge.language.follow


async def test_after_a_hang_up_the_other_line_is_not_translated():
    bridge, _, to_caller_tts = make_bridge()
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    await bridge.leg_ended("caller")
    said_before = list(to_caller_tts.said)
    await talk(agent)  # the agent's line is still sending audio
    await asyncio.sleep(0.05)
    assert to_caller_tts.said == said_before


async def test_common_replies_are_prepared_in_the_callers_language_once_connected():
    prepared = []

    async def prepare(pipeline):
        prepared.append(pipeline.target)

    bridge, _, _ = make_bridge(prepare=prepare)
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    assert prepared == []  # nothing until the agent joins
    await bridge.attach("agent", agent)
    await asyncio.sleep(0.05)
    assert prepared == ["te"]
    await bridge.leg_ended("caller")


async def test_preparing_stops_when_the_call_ends():
    started = asyncio.Event()

    async def prepare(pipeline):
        started.set()
        await asyncio.sleep(10)  # a slow list of phrases

    bridge, _, _ = make_bridge(prepare=prepare)
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    await started.wait()
    await bridge.leg_ended("caller")
    await asyncio.sleep(0)
    assert all(task.done() for task in bridge._preparing)


async def test_the_caller_talking_over_a_reply_reaches_the_reply_s_interpreter():
    bridge, _, _ = make_bridge()
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    assert caller.on_interrupt == bridge._to_caller.interrupted
    assert agent.on_interrupt is None  # the agent is trained not to talk over the caller
    await bridge.leg_ended("caller")


async def test_only_the_caller_s_pieces_are_joined_when_they_carry_on():
    bridge, _, _ = make_bridge(caller_rejoin_ms=1000)
    caller, _ = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    assert bridge._to_agent.rejoin_ms == 1000
    assert bridge._to_caller.rejoin_ms is None  # the agent's leg has its clause rules
    await bridge.leg_ended("caller")


# Senior review: cover the people part of the wait. When the caller finishes a turn
# they hear a short "one moment" in their language, once per turn; never over a
# reply that's already on its way, never longer than 1.5 s, made once and reused.
async def caller_says(leg: PhoneLeg, *pieces: bytes) -> None:
    for message in media_messages(b"".join(pieces)):
        await leg.handle(message)


async def connected_with_ack(ack):
    bridge, _, to_caller_tts = make_bridge(acknowledge=ack)
    caller, caller_wire = await new_leg("C")
    agent, _ = await new_leg("A")
    await bridge.attach("caller", caller)
    await bridge.attach("agent", agent)
    return bridge, caller, caller_wire, to_caller_tts


async def settle(bridge) -> None:
    await bridge.drain()
    await asyncio.sleep(0.05)


async def test_the_caller_hears_one_moment_once_per_turn():
    from crossline.acknowledge import Acknowledgement
    from crossline.messages import Messages

    ack = Acknowledgement(Messages("One moment.", {"te": "ఒక్క క్షణం."}))
    bridge, caller, wire, tts = await connected_with_ack(ack)
    await caller_says(caller, silence(400), speech(1000), silence(700))  # a turn
    await caller_says(caller, speech(1000), silence(700))  # carried on: same turn
    await settle(bridge)
    assert wire.count("mark") == 1 and ("ఒక్క క్షణం.", "te") in tts.said
    await caller_says(caller, silence(3000), speech(1000), silence(700))  # a new turn
    await settle(bridge)
    assert wire.count("mark") == 2
    await bridge.leg_ended("caller")


async def test_no_acknowledgement_while_a_reply_plays_to_the_caller():
    from crossline.acknowledge import Acknowledgement
    from crossline.messages import Messages
    from crossline.turn.detector import TurnDetector

    bridge, caller, wire, _ = await connected_with_ack(Acknowledgement(Messages("One moment.")))
    caller.use_detector(TurnDetector(sample_rate=16000, interrupt_ms=1000))  # the app's setting
    await caller.play(b"\x00\x10" * 32000, 16000)  # the agent's answer is playing
    await caller_says(caller, silence(400), speech(800), silence(700))
    await settle(bridge)
    assert wire.count("mark") == 1  # only the reply
    await bridge.leg_ended("caller")


async def test_an_acknowledgement_longer_than_one_and_a_half_seconds_is_never_played():
    from crossline.acknowledge import Acknowledgement
    from crossline.messages import Messages

    long = "Please hold on a moment while we translate what you said for our agent. " * 3
    bridge, caller, wire, _ = await connected_with_ack(Acknowledgement(Messages.fixed(long)))
    await caller_says(caller, silence(400), speech(1000), silence(700))
    await settle(bridge)
    assert wire.count("mark") == 0
    await bridge.leg_ended("caller")


async def test_the_acknowledgement_is_made_once_and_reused_across_calls():
    from crossline.acknowledge import Acknowledgement
    from crossline.messages import Messages

    ack = Acknowledgement(Messages("One moment.", {"te": "ఒక్క క్షణం."}))
    made = 0
    for _ in range(2):
        bridge, caller, _, tts = await connected_with_ack(ack)
        await caller_says(caller, silence(400), speech(1000), silence(700))
        await settle(bridge)
        made += tts.said.count(("ఒక్క క్షణం.", "te"))
        await bridge.leg_ended("caller")
    assert made == 1
