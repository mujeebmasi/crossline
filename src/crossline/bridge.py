"""The Language Bridge: two phone legs (caller and agent), translated both ways.

  caller turns -> caller_to_agent pipeline -> played on the agent's leg
  agent turns  -> agent_to_caller pipeline -> played on the caller's leg

Before the agent answers, the caller hears a hold message and anything they
say is kept, then translated once the agent joins. The agent hears a short
briefing first (for example the summary from the AI agent's transfer). When
either side hangs up, the other side is hung up too.
"""

import logging
from collections.abc import Awaitable, Callable

from crossline.interpreter import Interpreter, TurnRecord
from crossline.pipeline.chained import ChainedPipeline
from crossline.providers.base import ProviderError, TextToSpeech
from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import TurnEnded

log = logging.getLogger("crossline.bridge")

HangUp = Callable[[str], Awaitable[None]]


class Bridge:
    def __init__(
        self,
        bridge_id: str,
        caller_to_agent: ChainedPipeline,
        agent_to_caller: ChainedPipeline,
        briefing: str | None = None,
        hold_message: str | None = None,
        hang_up: HangUp | None = None,
    ) -> None:
        self.id = bridge_id
        self.caller_to_agent, self.agent_to_caller = caller_to_agent, agent_to_caller
        self.briefing, self.hold_message, self._hang_up = briefing, hold_message, hang_up
        self.caller: PhoneLeg | None = None
        self.agent: PhoneLeg | None = None
        self._waiting: list[TurnEnded] = []
        self._to_agent: Interpreter | None = None
        self._to_caller: Interpreter | None = None
        self.ended = False

    @property
    def connected(self) -> bool:
        return self._to_agent is not None

    @property
    def records(self) -> dict[str, list[TurnRecord]]:
        return {
            "caller_to_agent": self._to_agent.records if self._to_agent else [],
            "agent_to_caller": self._to_caller.records if self._to_caller else [],
        }

    async def attach(self, role: str, leg: PhoneLeg) -> None:
        if role == "caller":
            self.caller = leg
            leg.set_turn_handler(self._caller_turn)
            if self.agent is None and self.hold_message:
                tts = self.agent_to_caller.tts
                await self._speak(leg, tts, self.hold_message, self.agent_to_caller.target)
        elif role == "agent":
            self.agent = leg
            leg.set_turn_handler(self._agent_turn)
        else:
            raise ValueError(f"unknown role {role!r}")
        if self.caller and self.agent and not self.connected:
            await self._connect()

    async def _connect(self) -> None:
        self._to_agent = Interpreter(self.caller_to_agent, output=self.agent)
        self._to_caller = Interpreter(self.agent_to_caller, output=self.caller)
        if self.briefing:
            tts = self.caller_to_agent.tts
            await self._speak(self.agent, tts, self.briefing, self.caller_to_agent.target)
        waiting, self._waiting = self._waiting, []
        for turn in waiting:
            await self._to_agent.on_turn(turn)
        log.info("bridge %s connected (%d waiting turns)", self.id, len(waiting))

    async def _speak(self, leg: PhoneLeg, tts: TextToSpeech, text: str, language: str) -> None:
        try:
            speech = await tts.synthesize(text, language)
        except ProviderError as exc:
            log.warning("bridge %s: couldn't speak %r: %s", self.id, text, exc)
            return
        await leg.play(speech.pcm16, speech.sample_rate)

    async def _caller_turn(self, turn: TurnEnded) -> None:
        if self._to_agent:
            await self._to_agent.on_turn(turn)
        else:
            self._waiting.append(turn)  # translated once the agent joins

    async def _agent_turn(self, turn: TurnEnded) -> None:
        if self._to_caller:
            await self._to_caller.on_turn(turn)

    async def drain(self) -> None:
        for interpreter in (self._to_agent, self._to_caller):
            if interpreter:
                await interpreter.drain()

    async def leg_ended(self, role: str) -> None:
        """One side hung up: stop translating and hang up the other side."""
        if self.ended:
            return
        self.ended = True
        for interpreter in (self._to_agent, self._to_caller):
            if interpreter:
                await interpreter.close()
        other = self.agent if role == "caller" else self.caller
        if self._hang_up and other is not None and other.call_sid and not other.ended.is_set():
            try:
                await self._hang_up(other.call_sid)
            except Exception as exc:  # noqa: BLE001  (hanging up must never crash the server)
                log.warning("bridge %s: couldn't hang up %s: %s", self.id, other.call_sid, exc)
        log.info("bridge %s ended by %s", self.id, role)
