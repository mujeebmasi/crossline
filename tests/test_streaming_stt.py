"""The agent's speech streams to Saaras realtime while they talk: finished sentences
are passed on early, the final text arrives ~100 ms after each piece (REST took
~220 ms), and anything that goes wrong falls back to REST, so a call never goes
quiet. Message shapes are from a real session (3 Dec)."""

import asyncio
import json

import pytest

from crossline.providers.sarvam_stream import AgentStream
from crossline.turn.detector import NoiseIgnored, SpeechStarted, TurnEnded

FRAME = b"\x01\x00" * 160  # 20 ms at 8 kHz


class FakeServer:
    """Stands in for Saaras realtime: records what is sent, replies when told."""

    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.incoming: asyncio.Queue = asyncio.Queue()
        self.closed = False

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    def events(self) -> list[str]:
        return [m["event"] for m in self.sent]

    async def reply(self, **message) -> None:
        await self.incoming.put(json.dumps(message))
        await asyncio.sleep(0.01)

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        message = await self.incoming.get()
        if message is None:
            raise StopAsyncIteration
        return message

    async def close(self) -> None:
        self.closed = True
        await self.incoming.put(None)


def turn() -> TurnEnded:
    return TurnEnded(b"\x02\x00" * 1600, 16000, 900.0, 2000.0, "phrase")


async def stream(server: FakeServer | None = None, rest_text: str = "from REST", **options):
    server = server or FakeServer()
    rest_calls = []

    async def connect():
        if isinstance(server, Exception):
            raise server
        return server

    async def rest(pcm16, sample_rate):
        rest_calls.append(len(pcm16))
        return rest_text

    agent = AgentStream(connect, rest, **options)
    await agent.start()
    return agent, server, rest_calls


async def test_audio_streams_only_while_someone_speaks_with_a_little_before_it():
    agent, server, _ = await stream()
    for _ in range(15):
        await agent.tap(FRAME, [])  # quiet: kept back, not sent
    assert server.events() == []
    await agent.tap(FRAME, [SpeechStarted(at_ms=300)])
    await agent.tap(FRAME, [])
    await agent.tap(FRAME, [turn()])
    events = server.events()
    assert events[0] == "speech_start" and events[-1] == "speech_end"
    assert events.count("audio_input") == 10 + 3  # 200 ms before the speech, then 3 frames
    await agent.close()


async def test_the_final_text_comes_from_the_stream():
    agent, server, rest = await stream()
    ended = turn()
    await agent.tap(FRAME, [SpeechStarted(at_ms=0)])
    await agent.tap(FRAME, [ended])
    await server.reply(event="transcript.final", utterance_idx=0, text="How much did you pay?")
    assert await agent.transcript(ended) == "How much did you pay?"
    assert rest == []
    await agent.close()


async def test_a_finished_sentence_is_passed_on_before_the_speaker_stops():
    said = []

    async def on_clause(text):
        said.append(text)

    agent, server, _ = await stream()
    agent.on_clause = on_clause
    ended = turn()
    await agent.tap(FRAME, [SpeechStarted(at_ms=0)])
    for text in ("Thank you.", "Thank you. I", "Thank you. I can"):
        await server.reply(event="transcript.partial", utterance_idx=0, text=text)
    assert said == ["Thank you."]
    await agent.tap(FRAME, [ended])
    await server.reply(
        event="transcript.final", utterance_idx=0, text="Thank you. I can see order 567."
    )
    assert await agent.transcript(ended) == "I can see order 567."  # not said twice
    await agent.close()


async def test_each_piece_is_its_own_utterance_on_one_connection():
    agent, server, _ = await stream()
    first, second = turn(), turn()
    for ended in (first, second):
        await agent.tap(FRAME, [SpeechStarted(at_ms=0)])
        await agent.tap(FRAME, [ended])
    await server.reply(event="transcript.final", utterance_idx=1, text="second")
    await server.reply(event="transcript.final", utterance_idx=0, text="first")
    assert await agent.transcript(first) == "first"
    assert await agent.transcript(second) == "second"
    await agent.close()


async def test_noise_ends_its_utterance_and_nothing_waits_for_it():
    agent, server, _ = await stream()
    await agent.tap(FRAME, [SpeechStarted(at_ms=0)])
    await agent.tap(FRAME, [NoiseIgnored(duration_ms=80, at_ms=0)])
    ended = turn()
    await agent.tap(FRAME, [SpeechStarted(at_ms=500)])
    await agent.tap(FRAME, [ended])
    await server.reply(event="transcript.final", utterance_idx=1, text="real words")
    assert await agent.transcript(ended) == "real words"
    await agent.close()


async def test_a_late_final_falls_back_to_rest():
    agent, server, rest = await stream(final_timeout_s=0.05)
    ended = turn()
    await agent.tap(FRAME, [SpeechStarted(at_ms=0)])
    await agent.tap(FRAME, [ended])
    assert await agent.transcript(ended) == "from REST" and len(rest) == 1
    await agent.close()


async def test_a_dropped_connection_falls_back_to_rest_without_repeating_what_was_said():
    said = []

    async def on_clause(text):
        said.append(text)

    agent, server, rest = await stream(rest_text="Thank you. I can see order 567.")
    agent.on_clause = on_clause
    ended = turn()
    await agent.tap(FRAME, [SpeechStarted(at_ms=0)])
    for text in ("Thank you. I", "Thank you. I can"):
        await server.reply(event="transcript.partial", utterance_idx=0, text=text)
    await agent.tap(FRAME, [ended])
    await server.close()  # the connection drops before the final
    await asyncio.sleep(0.02)
    assert said == ["Thank you."]
    assert await agent.transcript(ended) == "I can see order 567."
    assert agent.broken and len(rest) == 1
    await agent.close()


async def test_if_it_cannot_connect_every_turn_uses_rest():
    agent, _, rest = await stream(server=OSError("no route"))
    ended = turn()
    await agent.tap(FRAME, [SpeechStarted(at_ms=0)])
    await agent.tap(FRAME, [ended])
    assert agent.broken and await agent.transcript(ended) is None  # the caller uses REST
    await agent.close()


async def test_a_turn_it_never_heard_is_left_to_rest():
    agent, _, _ = await stream()
    assert await agent.transcript(turn()) is None
    await agent.close()


async def test_pings_keep_the_connection_open_while_nobody_talks():
    agent, server, _ = await stream(ping_s=0.02)
    await asyncio.sleep(0.07)
    assert server.events().count("ping") >= 2
    await agent.close()
    assert server.closed and server.events()[-1] == "end"


@pytest.mark.parametrize("fatal", [True])
async def test_a_fatal_error_marks_the_stream_broken(fatal):
    agent, server, _ = await stream()
    await server.reply(event="error", code="invalid_request", is_fatal=fatal, message="bad")
    assert agent.broken
    await agent.close()


async def test_without_anyone_taking_early_sentences_the_final_is_kept_whole():
    agent, server, _ = await stream()
    ended = turn()
    await agent.tap(FRAME, [SpeechStarted(at_ms=0)])
    for text in ("Thank you. I", "Thank you. I can"):
        await server.reply(event="transcript.partial", utterance_idx=0, text=text)
    await agent.tap(FRAME, [ended])
    await server.reply(event="transcript.final", utterance_idx=0, text="Thank you. I can see.")
    assert await agent.transcript(ended) == "Thank you. I can see."
    await agent.close()
