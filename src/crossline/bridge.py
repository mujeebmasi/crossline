"""The Language Bridge: two phone legs (caller and agent), translated both ways.

  caller turns -> caller_to_agent pipeline -> played on the agent's leg
  agent turns  -> agent_to_caller pipeline -> played on the caller's leg

Before the agent answers, the caller hears a hold message and anything they
say is kept, then translated once the agent joins. The agent hears a short
briefing first (for example the summary from the AI agent's transfer). When
either side hangs up, the other side is hung up too. If one side never answers
(busy, no answer, failed), the other side hears a short message and is hung up.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from crossline.acknowledge import Acknowledgement
from crossline.interpreter import Interpreter, TurnRecord
from crossline.languages import CallLanguage, script_language
from crossline.messages import Messages
from crossline.pipeline.chained import ChainedPipeline, TurnResult
from crossline.providers.base import ProviderError, TextToSpeech
from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import SpeechStarted, TurnEnded, TurnMayEnd

log = logging.getLogger("crossline.bridge")

HangUp = Callable[[str], Awaitable[None]]


def _as_messages(message: str | Messages | None) -> Messages | None:
    if isinstance(message, str):
        return Messages.fixed(message) if message else None
    return message


# Final Twilio call statuses that mean the person never joined.
UNANSWERED = {"busy", "no-answer", "failed", "canceled"}


class Bridge:
    def __init__(
        self,
        bridge_id: str,
        caller_to_agent: ChainedPipeline,
        agent_to_caller: ChainedPipeline,
        briefing: str | None = None,
        hold_message: str | Messages | None = None,
        hang_up: HangUp | None = None,
        unavailable_message: str | Messages | None = None,
        caller_unreachable_message: str | None = None,
        play_wait_s: float = 10.0,
        stream_voice: bool = False,  # translations play piece by piece as they're made
        language: CallLanguage | None = None,  # the caller's language; fixed if not given
        clause_guard: bool = False,  # the agent's leg is cut into clauses: translate whole ones
        # Makes common replies ahead in the caller's language (the phrase cache).
        prepare: Callable[[ChainedPipeline], Awaitable[None]] | None = None,
        # The caller carrying on within this many ms, before the last piece played:
        # the two pieces are one sentence (see Interpreter). None: off.
        caller_rejoin_ms: float | None = None,
        # "One moment" to the caller when they finish a turn (None: off).
        acknowledge: Acknowledgement | None = None,
    ) -> None:
        self.id = bridge_id
        self.acknowledge = acknowledge
        self._acks: set[asyncio.Task] = set()
        self.caller_rejoin_ms = caller_rejoin_ms
        self.clause_guard = clause_guard
        self.prepare = prepare
        self._preparing: set[asyncio.Task] = set()
        # The agent's speech streamed to speech-to-text (set when their leg joins).
        self.agent_stream = None
        self.stream_voice = stream_voice
        self.caller_to_agent, self.agent_to_caller = caller_to_agent, agent_to_caller
        self.briefing, self._hang_up = briefing, hang_up
        # Said to the caller in their language (a plain string is said as it is).
        self.hold_message = _as_messages(hold_message)
        self.unavailable_message = _as_messages(unavailable_message)
        self.language = language or CallLanguage(agent_to_caller.target, follow=False)
        agent_to_caller.target = self.language.current  # replies go out in it
        self.caller_unreachable_message = caller_unreachable_message  # to the agent
        self.play_wait_s = play_wait_s
        self.caller: PhoneLeg | None = None
        self.agent: PhoneLeg | None = None
        self._waiting: list[tuple[TurnEnded, float]] = []  # (turn, perf_counter when said)
        self._to_agent: Interpreter | None = None
        self._to_caller: Interpreter | None = None
        self.unanswered: str | None = None  # the role that never joined, if any
        self.closing: asyncio.Task | None = None  # closing message + hang-up, if running
        self.calls: dict[str, str] = {}  # role -> SID of the call Crossline placed to them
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
        if self.unanswered and role != self.unanswered and not self.ended:
            # The other side already didn't answer: tell this side and hang up. In
            # the background, so the caller's stream keeps being read (marks, stop).
            setattr(self, role, leg)
            self.closing = asyncio.create_task(self._tell_and_hang_up(leg))
            return
        if role == "caller":
            self.caller = leg
            leg.set_turn_handler(self._caller_turn)
            if self.agent is None and self.hold_message:
                text = await self.hold_message.get(self.language.current)
                tts = self.agent_to_caller.tts
                await self._speak(leg, tts, text, self.language.current, unless_closing=True)
        elif role == "agent":
            self.agent = leg
            leg.set_turn_handler(self._agent_turn)
        else:
            raise ValueError(f"unknown role {role!r}")
        if self.caller and self.agent and not self.connected:
            await self._connect()

    async def _briefing_for_agent(self, text: str) -> str:
        """Bolna writes its summary in the caller's language (seen on a real
        transfer); translate it into the agent's language. English stays as is."""
        source = script_language(text)
        target = self.caller_to_agent.target
        if source is None or source == target:
            return text
        try:
            return await self.caller_to_agent.translator.translate(text, source, target)
        except ProviderError as exc:
            log.warning("bridge %s: couldn't translate the briefing: %s", self.id, exc)
            return text

    async def _connect(self) -> None:
        self._to_agent = Interpreter(
            self.caller_to_agent,
            output=self.agent,
            name=f"bridge {self.id} caller_to_agent",
            stream_voice=self.stream_voice,
            on_understood=self._caller_understood,
            rejoin_ms=self.caller_rejoin_ms,
            on_new_turn=self._caller_turn_started if self.acknowledge else None,
        )
        self._to_caller = Interpreter(
            self.agent_to_caller,
            output=self.caller,
            name=f"bridge {self.id} agent_to_caller",
            stream_voice=self.stream_voice,
            clause_guard=self.clause_guard,
            streamed=self.agent_stream.transcript if self.agent_stream else None,
        )
        # The caller talking over a reply drops what is still pending of it (senior
        # review). Not the agent's way: they're trained not to talk over the caller.
        self.caller.on_interrupt = self._to_caller.interrupted
        if self.agent_stream is not None:  # sentences heard before the agent finishes
            self.agent_stream.on_clause = self._to_caller.on_clause
        self._to_agent.warm_now()  # both directions' connections, before anyone speaks
        self._to_caller.warm_now()
        self._prepare_replies()
        self._prepare_acknowledgement()
        if self.briefing:
            text = await self._briefing_for_agent(self.briefing)
            tts = self.caller_to_agent.tts
            await self._speak(self.agent, tts, text, self.caller_to_agent.target)
        waiting, self._waiting = self._waiting, []
        for turn, said_at in waiting:
            await self._to_agent.on_turn(turn, detected_at=said_at, held=True)
        log.info("bridge %s connected (%d waiting turns)", self.id, len(waiting))

    def _caller_understood(self, result: TurnResult, turn: TurnEnded) -> None:
        """Follow the caller: a clear turn in another Indian language switches the
        language the agent's replies are spoken in, from the next reply on."""
        if self.language.heard(result.detected, turn.speech_ms):
            self.agent_to_caller.target = self.language.current
            log.info("bridge %s: replies now in %s", self.id, self.language.current)
            self._prepare_replies()
            self._prepare_acknowledgement()

    def _prepare_acknowledgement(self) -> None:
        """Make the "one moment" clip in the caller's language ahead, in the background."""
        if self.acknowledge is None or self.ended:
            return
        clip = self.acknowledge.clip(self.agent_to_caller.tts, self.language.current)
        task = asyncio.create_task(clip)
        self._preparing.add(task)
        task.add_done_callback(self._preparing.discard)

    async def _caller_turn_started(self) -> None:
        """The caller finished the first piece of a turn: tell them we're on it,
        without holding up its translation."""
        task = asyncio.create_task(self._say_one_moment())
        self._acks.add(task)
        task.add_done_callback(self._acks.discard)

    def _reply_on_its_way(self) -> bool:
        return (
            self.caller is None
            or self.caller.playing
            or bool(self._to_caller and self._to_caller.pending)
        )

    async def _say_one_moment(self) -> None:
        if self.ended or self._reply_on_its_way():
            return  # the agent's answer is already coming: it says more than "one moment"
        clip = await self.acknowledge.clip(self.agent_to_caller.tts, self.language.current)
        if clip is None or self.ended or self._reply_on_its_way():
            return
        await self.caller.play(clip.pcm16, clip.sample_rate, soft=True)
        log.info("bridge %s: told the caller one moment", self.id)

    def _prepare_replies(self) -> None:
        """Common replies, made ahead in the caller's language, in the background."""
        if self.prepare is None or self.ended:
            return
        task = asyncio.create_task(self.prepare(self.agent_to_caller))
        self._preparing.add(task)
        task.add_done_callback(self._preparing.discard)

    async def _speak(
        self,
        leg: PhoneLeg,
        tts: TextToSpeech,
        text: str,
        language: str,
        unless_closing: bool = False,
    ) -> float:
        """Say `text` on `leg`. Returns how long the audio lasts, in seconds (0 if not played).

        `unless_closing`: skip it if, while the audio was being made, one side
        turned out not to answer (so "please wait" never follows "sorry"), or
        the two sides got connected (so "please wait" never interrupts them).
        """
        try:
            speech = await tts.synthesize(text, language)
        except ProviderError as exc:
            log.warning("bridge %s: couldn't speak %r: %s", self.id, text, exc)
            return 0.0
        if unless_closing and (self.unanswered or self.ended or self.connected):
            return 0.0
        await leg.play(speech.pcm16, speech.sample_rate)
        return len(speech.pcm16) / 2 / speech.sample_rate

    async def _caller_turn(self, turn: TurnEnded | TurnMayEnd | SpeechStarted) -> None:
        if self.ended:
            return  # the call is over: nothing more is translated
        if self._to_agent:
            await self._to_agent.on_turn(turn)
        elif isinstance(turn, TurnEnded):  # an early-start hint is no use on hold
            # Translated once the agent joins; keep when it was said, for its timings.
            self._waiting.append((turn, time.perf_counter()))

    async def _agent_turn(self, turn: TurnEnded | TurnMayEnd | SpeechStarted) -> None:
        if self.ended:
            return
        if self._to_caller:
            await self._to_caller.on_turn(turn)

    async def drain(self) -> None:
        for interpreter in (self._to_agent, self._to_caller):
            if interpreter:
                await interpreter.drain()

    async def leg_unavailable(self, role: str, status: str) -> None:
        """Twilio's final status for the call we placed to `role` ("agent" or "caller").

        Busy, no answer, failed or canceled (or completed without that side ever
        joining): tell the other side and hang it up. If the other side hasn't
        joined yet, that happens when it does.
        """
        if self.ended or self.connected or self.unanswered:
            return
        joined = self.agent if role == "agent" else self.caller
        if status not in UNANSWERED and not (status == "completed" and joined is None):
            return
        self.unanswered = role
        log.info("bridge %s: the %s didn't answer (%s)", self.id, role, status)
        other_role = "caller" if role == "agent" else "agent"
        other = getattr(self, other_role)
        if other is not None:
            await self._tell_and_hang_up(other)
        elif other_role in self.calls:
            # Crossline is still ringing the other person: stop, nobody is left to talk to.
            self.ended = True
            await self._end_call(self.calls[other_role])

    async def call_placed(self, role: str, call_sid: str) -> None:
        """Crossline placed a call to `role`; remember it so it can be stopped while ringing."""
        self.calls[role] = call_sid
        if self.ended and getattr(self, role) is None:
            await self._end_call(call_sid)  # the other side already gave up

    async def _end_call(self, call_sid: str) -> None:
        if not self._hang_up:
            return
        try:
            await self._hang_up(call_sid)
        except Exception as exc:  # noqa: BLE001  (hanging up must never crash the server)
            log.warning("bridge %s: couldn't end call %s: %s", self.id, call_sid, exc)

    async def _tell_and_hang_up(self, leg: PhoneLeg) -> None:
        if leg is self.caller:
            pipeline = self.agent_to_caller
            messages = self.unavailable_message
            text = await messages.get(self.language.current) if messages else None
        else:
            pipeline, text = self.caller_to_agent, self.caller_unreachable_message
        if text:
            leg.interruptible = False  # "hello?" must not cut off why the call is ending
            await leg.clear()  # drop the rest of the hold message
            seconds = await self._speak(leg, pipeline.tts, text, pipeline.target)
            await leg.wait_until_played(seconds + self.play_wait_s)
        self.ended = True
        if leg.call_sid and not leg.ended.is_set():
            await self._end_call(leg.call_sid)

    async def leg_ended(self, role: str) -> None:
        """One side hung up: stop translating and hang up the other side."""
        if self.ended:
            return
        self.ended = True
        for task in list(self._preparing) + list(self._acks):
            task.cancel()  # nobody is left to say them to
        for interpreter in (self._to_agent, self._to_caller):
            if interpreter:
                await interpreter.close()
        other_role = "agent" if role == "caller" else "caller"
        other = getattr(self, other_role)
        if other is not None:
            if other.call_sid and not other.ended.is_set():
                await self._end_call(other.call_sid)
        elif other_role in self.calls:
            await self._end_call(self.calls[other_role])  # still ringing: stop it
        log.info("bridge %s ended by %s", self.id, role)
