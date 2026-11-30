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
    assert to_caller_tts.said == [("evaru andubaatulo leru", "te")]  # no hold message
    assert hung_up == ["CAC"] and bridge.ended


async def test_caller_unreachable_tells_the_agent_in_english():
    bridge, to_agent_tts, _, hung_up = unanswered_bridge(briefing="Order is late.")
    agent, _ = await new_leg("A")
    await bridge.attach("agent", agent)
    await bridge.leg_unavailable("caller", "failed")
    assert to_agent_tts.said[-1] == ("The caller couldn't be reached.", "en")
    assert hung_up == ["CAA"] and bridge.ended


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
