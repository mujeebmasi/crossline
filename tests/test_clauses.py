"""The agent's reply is translated clause by clause while they're still talking,
but never from half a clause: Telugu flips word order, so a piece that stops
mid-clause ("this is Mujib from") is held and joined to the next one.

Seen in call 14's audio cut at 140 ms pauses: "this is Mujib from." | "Cart
support." became "బండికి ఆధారం" ("support for a cart"); Saaras even put a full stop
after "from", so punctuation alone can't tell.
"""

import asyncio
import json

import pytest

from crossline.interpreter import Interpreter, clause_end
from crossline.pipeline.chained import ChainedPipeline
from crossline.providers.base import SpeechToText, Transcript, Translator
from crossline.providers.fake import FakeTextToSpeech
from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import TurnDone, TurnEnded


@pytest.mark.parametrize(
    "text, ends",
    [
        ("Can you tell me your order number?", True),
        ("Thank you. I can see order 567.", True),
        ("Of course,", True),
        ("Sorry about that.", True),  # pronouns end clauses (robot call: held by mistake)
        ("Thank you.", True),
        ("How can I help you?", True),
        ("I will check it.", True),
        ("Okay. Hello, this is Mujib from.", False),  # a preposition, full stop or not
        ("I can see the.", False),
        ("Your order will arrive by six", False),  # no punctuation: still talking
        ("", False),
    ],
)
def test_what_counts_as_the_end_of_a_clause(text, ends):
    assert clause_end(text) is ends


class Scripted(SpeechToText):
    def __init__(self, texts: list[str]) -> None:
        self.texts = list(texts)

    async def transcribe(self, pcm16, sample_rate, language) -> Transcript:
        return Transcript(text=self.texts.pop(0), language=language)


class Recording(Translator):
    def __init__(self) -> None:
        self.inputs: list[str] = []

    async def translate(self, text, source, target, context=None) -> str:
        self.inputs.append(text)
        return f"<{text}>"


async def leg_and_sent():
    sent: list[str] = []

    async def send(message: str) -> None:
        sent.append(json.loads(message)["event"])

    leg = PhoneLeg(send)
    await leg.handle(json.dumps({"event": "start", "start": {"streamSid": "S", "callSid": "CA1"}}))
    return leg, sent


def phrase(reason: str = "phrase") -> TurnEnded:
    return TurnEnded(
        pcm16=b"\x01\x00" * 1600, sample_rate=16000, speech_ms=1200, ended_at_ms=2000, reason=reason
    )


async def interpreter(texts: list[str], clause_guard: bool = True):
    translator = Recording()
    pipeline = ChainedPipeline(Scripted(texts), translator, FakeTextToSpeech(), "en", "te")
    leg, sent = await leg_and_sent()
    return Interpreter(pipeline, output=leg, clause_guard=clause_guard), translator, sent


async def test_a_finished_clause_is_translated_at_once():
    agent, translator, sent = await interpreter(["Thank you. I can see order 567."])
    await agent.on_turn(phrase())
    await agent.drain()
    assert translator.inputs == ["Thank you. I can see order 567."] and "media" in sent
    await agent.close()


async def test_half_a_clause_is_held_and_joined_to_the_next_piece():
    agent, translator, sent = await interpreter(
        ["Okay. Hello, this is Mujib from.", "QuickKart support."]
    )
    await agent.on_turn(phrase())
    await agent.drain()
    assert translator.inputs == [] and "media" not in sent  # nothing from half a clause
    await agent.on_turn(phrase())
    await agent.drain()
    assert translator.inputs == ["Okay. Hello, this is Mujib from QuickKart support."]
    assert "media" in sent
    await agent.close()


async def test_a_held_piece_is_spoken_when_the_reply_is_over():
    agent, translator, sent = await interpreter(["Your order will arrive by six"])
    await agent.on_turn(phrase())
    await agent.on_turn(TurnDone(at_ms=2500))
    await agent.drain()
    assert translator.inputs == ["Your order will arrive by six"] and "media" in sent
    await agent.close()


async def test_a_whole_turn_is_never_held():
    agent, translator, _ = await interpreter(["Your order will arrive by six"])
    await agent.on_turn(phrase(reason="pause"))
    await agent.drain()
    assert translator.inputs == ["Your order will arrive by six"]
    await agent.close()


async def test_without_the_guard_every_piece_is_translated_as_it_comes():
    agent, translator, _ = await interpreter(["this is Mujib from."], clause_guard=False)
    await agent.on_turn(phrase())
    await agent.drain()
    assert translator.inputs == ["this is Mujib from."]
    await agent.close()


class Slow(FakeTextToSpeech):
    async def synthesize(self, text, language):
        await asyncio.sleep(0.3)
        return await super().synthesize(text, language)


class Timed(Scripted):
    def __init__(self, texts):
        super().__init__(texts)
        self.calls = 0

    async def transcribe(self, pcm16, sample_rate, language):
        self.calls += 1
        return await super().transcribe(pcm16, sample_rate, language)


async def test_the_next_piece_is_heard_while_the_last_one_is_still_being_voiced():
    # Robot call: "Have a nice day." waited 361 ms in the queue behind "You are welcome."
    stt = Timed(["You are welcome.", "Have a nice day."])
    pipeline = ChainedPipeline(stt, Recording(), Slow(), "en", "te")
    leg, _ = await leg_and_sent()
    agent = Interpreter(pipeline, output=leg, clause_guard=True)
    await agent.on_turn(phrase())
    await agent.on_turn(phrase())
    await asyncio.sleep(0.1)  # the first piece's voice takes 0.3 s
    assert stt.calls == 2
    await agent.drain()
    await agent.close()


async def test_a_sentence_heard_early_is_spoken_before_the_rest_of_the_reply():
    translator = Recording()
    pipeline = ChainedPipeline(Scripted([]), translator, FakeTextToSpeech(), "en", "te")
    leg, _ = await leg_and_sent()

    async def streamed(turn):
        return "I can see order 567."  # the final text, less what was already said

    agent = Interpreter(pipeline, output=leg, clause_guard=True, streamed=streamed)
    await agent.on_clause("Thank you.")
    await agent.on_turn(phrase())
    await agent.drain()
    assert translator.inputs == ["Thank you.", "I can see order 567."]
    await agent.close()


async def test_a_piece_the_stream_did_not_hear_is_transcribed_as_before():
    translator = Recording()
    pipeline = ChainedPipeline(
        Scripted(["How much did you pay?"]), translator, FakeTextToSpeech(), "en", "te"
    )
    leg, _ = await leg_and_sent()

    async def streamed(turn):
        return None

    agent = Interpreter(pipeline, output=leg, clause_guard=True, streamed=streamed)
    await agent.on_turn(phrase())
    await agent.drain()
    assert translator.inputs == ["How much did you pay?"]
    await agent.close()


# Senior review, round 4: "at 1.8 s the caller starts talking before the translation
# has finished playing. If nothing cancels, they hear the answer to their last
# sentence while their new one gets translated on top of it."
class Gate(Recording):
    """A translator that waits until let through, to keep work in flight."""

    def __init__(self) -> None:
        super().__init__()
        self.open = asyncio.Event()

    async def translate(self, text, source, target, context=None) -> str:
        await self.open.wait()
        return await super().translate(text, source, target, context)


async def guarded(texts, translator):
    pipeline = ChainedPipeline(Scripted(texts), translator, FakeTextToSpeech(), "en", "te")
    leg, sent = await leg_and_sent()
    return Interpreter(pipeline, output=leg, clause_guard=True), sent


async def test_the_caller_talking_over_a_reply_cancels_its_pending_pieces():
    gate = Gate()
    agent, sent = await guarded(["Thank you.", "Your order comes today."], gate)
    await agent.on_turn(phrase())
    await agent.on_turn(phrase())
    await asyncio.sleep(0.05)  # the first piece is being translated, the second waits
    await agent.interrupted()
    gate.open.set()
    await agent.drain()
    assert "media" not in sent  # neither piece reaches the caller late
    assert agent.overlaps == 1
    await agent.close()


async def test_a_half_clause_on_hold_is_dropped_too():
    agent, sent = await guarded(["Your order will arrive by six"], Recording())
    await agent.on_turn(phrase())
    await agent.drain()  # held: no end punctuation
    await agent.interrupted()
    await agent.on_turn(TurnDone(at_ms=3000))
    await agent.drain()
    assert "media" not in sent and agent.overlaps == 1
    await agent.close()


async def test_talking_when_nothing_is_pending_is_not_an_overlap():
    agent, _ = await guarded(["Thank you."], Recording())
    await agent.on_turn(phrase())
    await agent.drain()
    for name in list(agent.output._pending_marks):  # Twilio: it has finished playing
        await agent.output.handle(json.dumps({"event": "mark", "mark": {"name": name}}))
    await agent.interrupted()
    assert agent.overlaps == 0
    await agent.close()


async def test_pieces_said_after_the_interruption_are_translated_as_usual():
    translator = Recording()
    agent, sent = await guarded(["Sorry, let me repeat."], translator)
    await agent.interrupted()  # nothing pending
    await agent.on_turn(phrase())
    await agent.drain()
    assert translator.inputs == ["Sorry, let me repeat."] and "media" in sent
    await agent.close()


async def test_overlaps_are_in_the_call_summary(caplog):
    import logging

    caplog.set_level(logging.INFO, logger="crossline.interpreter")
    gate = Gate()
    agent, _ = await guarded(["Thank you.", "Your order comes today."], gate)
    await agent.on_turn(phrase())
    await agent.on_turn(phrase())
    await asyncio.sleep(0.05)
    await agent.interrupted()
    gate.open.set()
    await agent.drain()
    await agent.close()
    assert any("talked over" in r.message for r in caplog.records)
