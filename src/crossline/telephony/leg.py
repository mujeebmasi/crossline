"""One side of a phone call on Twilio.

Incoming:  Twilio media (8 kHz mu-law) -> decode -> resample to 16 kHz -> turn detector
Outgoing:  speech (any rate) -> resample to 8 kHz -> mu-law -> 20 ms media messages + a mark

Twilio echoes each mark back once the audio before it has actually been played,
so `playing` is true exactly while the caller can still hear our audio. If the
caller talks over us (the detector's interrupt_ms of real speech, not a click, a
breath or a short "okay") while we're playing, we send "clear" so Twilio drops the
rest (barge-in).

Echo guard: a phone's microphone often picks up its own speaker, so our audio
comes back to us, quieter. While we play (and for a short tail after), sound
below `echo_gate_level` is replaced with silence: echo can't cut the playback
off or become a new sentence. Loud speech still gets through and interrupts.
(The same approach as the WIGVO phone interpreter, ACL 2026.)
"""

import asyncio
from collections.abc import Awaitable, Callable

import numpy as np

from crossline.audio import mulaw
from crossline.audio.resample import StreamingResampler
from crossline.telephony import twilio
from crossline.turn.detector import (
    NoiseIgnored,
    SpeechInterrupts,
    SpeechStarted,
    TurnDetector,
    TurnDone,
    TurnEnded,
    TurnMayEnd,
)

PIPELINE_RATE = 16000

Send = Callable[[str], Awaitable[None]]
TurnHandler = Callable[
    [TurnEnded | TurnMayEnd | SpeechStarted | TurnDone], Awaitable[None]
]  # also gets early-start hints
StartHandler = Callable[[twilio.Start], Awaitable[None]]


class PhoneLeg:
    def __init__(
        self,
        send: Send,
        on_turn: TurnHandler | None = None,
        detector: TurnDetector | None = None,
        on_start: StartHandler | None = None,
        echo_gate_level: float = 0.03,  # RMS (full scale = 1.0); about -30 dBFS
        echo_tail_ms: float = 500.0,  # keep guarding this long after playback ends
    ) -> None:
        self.echo_gate_level, self.echo_tail_ms = echo_gate_level, echo_tail_ms
        self._echo_tail_left_ms = 0.0
        self.echo_blocked_ms = 0.0
        self._send = send
        self._on_turn = on_turn
        self._on_start = on_start
        self._detector = detector or TurnDetector(sample_rate=PIPELINE_RATE)
        self._resample_in = StreamingResampler(twilio.SAMPLE_RATE, PIPELINE_RATE)
        self._pending_marks: set[str] = set()
        self._soft_marks: set[str] = set()  # clips that stop as soon as the person speaks
        self._marks_sent = 0
        self.stream_sid: str | None = None
        self.call_sid: str | None = None
        self.parameters: dict = {}
        self.ended = asyncio.Event()
        self._played = asyncio.Event()  # set while nothing we sent is still playing
        self._played.set()
        self.barge_ins = 0
        self.noise_ignored = 0
        self.interruptible = True  # False: talking doesn't stop our audio (closing messages)
        # Sees every 20 ms of this person's audio (8 kHz, after the echo guard) and the
        # turn detector's events for it, before the turn handler does.
        self.audio_tap: Callable[[bytes, list], Awaitable[None]] | None = None
        # Told when this person really talks over us (the detector's interrupt_ms of
        # speech, not a blip or a short "okay"), e.g. to drop the rest of the reply.
        self.on_interrupt: Callable[[], Awaitable[None]] | None = None
        # Half duplex: the mic is closed while our audio plays and reopened the moment
        # it ends (no barge-in). Off: talking over it long enough stops our audio.
        self.half_duplex = False
        # A streamed reply: open while accepting pieces; streaming once audio has gone
        # out (only then is there something to interrupt or guard against).
        self._stream_open = False
        self._streaming = False
        self._stream_buffer = b""
        # One reply at a time on this leg: a whole clip never splices into a stream.
        self._play_lock = asyncio.Lock()
        self._stream_holds_lock = False

    @property
    def listener_talking(self) -> bool:
        """This leg's person is in the middle of a sentence (a blip doesn't count)."""
        return self._detector.talking

    async def wait_until_listener_quiet(self, max_s: float) -> float:
        """Don't talk over them: wait (up to `max_s`) until they finish their
        sentence. Returns the seconds waited."""
        loop = asyncio.get_running_loop()
        start = loop.time()
        while self.listener_talking and not self.ended.is_set():
            if loop.time() - start >= max_s:
                break
            await asyncio.sleep(0.02)
        return loop.time() - start

    @property
    def playing(self) -> bool:
        return bool(self._pending_marks) or self._streaming

    async def begin_stream(self) -> None:
        """Start a reply that arrives in pieces (8 kHz mu-law); see stream_chunk.
        Waits if another reply is still being sent on this leg."""
        if self.stream_sid is None:
            raise RuntimeError("no Twilio stream yet (the 'start' message hasn't arrived)")
        await self._play_lock.acquire()
        self._stream_holds_lock = True
        self._stream_open, self._streaming, self._stream_buffer = True, False, b""

    async def stream_chunk(self, mulaw: bytes) -> bool:
        """Send whole 20 ms frames now and keep the rest. False once interrupted."""
        if not self._stream_open:
            return False
        data = self._stream_buffer + mulaw
        whole = len(data) - len(data) % twilio.FRAME_BYTES
        for i in range(0, whole, twilio.FRAME_BYTES):
            if not self._stream_open:
                return False  # interrupted between frames: send nothing more
            if not self._streaming:  # the first audio of this reply goes out now
                self._streaming = True
                self._played.clear()
            await self._send(
                twilio.media_message(self.stream_sid, data[i : i + twilio.FRAME_BYTES])
            )
        self._stream_buffer = data[whole:]
        return self._stream_open

    async def end_stream(self) -> str | None:
        """Send what's left, then a mark. Returns the mark name, or None if
        interrupted or nothing was sent."""
        try:
            if self._stream_open and self._stream_buffer:
                if not self._streaming:
                    self._streaming = True
                    self._played.clear()
                await self._send(twilio.media_message(self.stream_sid, self._stream_buffer))
            if not (self._stream_open and self._streaming):
                return None
            return await self._send_mark()
        finally:
            self.abort_stream()

    def abort_stream(self) -> None:
        """Forget the current stream without sending anything (e.g. the call ended)."""
        self._stream_open, self._streaming, self._stream_buffer = False, False, b""
        if self._stream_holds_lock:
            self._stream_holds_lock = False
            self._play_lock.release()

    async def handle(self, message: str) -> None:
        """Process one WebSocket text message from Twilio."""
        event = twilio.parse(message)
        if isinstance(event, twilio.Start):
            self.stream_sid, self.call_sid = event.stream_sid, event.call_sid
            self.parameters = event.custom_parameters
            if self._on_start:
                await self._on_start(event)
        elif isinstance(event, twilio.Media):
            pcm8k = self._guard_echo(mulaw.decode(event.mulaw))
            events = self._detector.feed(self._resample_in.process(pcm8k))
            if self.audio_tap is not None:  # e.g. streaming speech-to-text, before the handler
                await self.audio_tap(pcm8k, events)
            await self._detected(events)
        elif isinstance(event, twilio.Mark):
            self._pending_marks.discard(event.name)
            self._soft_marks.discard(event.name)
            if not self._pending_marks and not self._streaming:
                self._played.set()
                self._echo_tail_left_ms = self.echo_tail_ms
        elif isinstance(event, twilio.Stop):
            events = self._detector.flush()
            if self.audio_tap is not None:
                await self.audio_tap(b"", events)
            await self._detected(events)
            self.ended.set()

    def _guard_echo(self, pcm8k: bytes) -> bytes:
        """While our audio plays (or just finished), quiet sound is our own echo."""
        frame_ms = len(pcm8k) / 2 / twilio.SAMPLE_RATE * 1000
        if self.half_duplex and self.playing:
            self.echo_blocked_ms += frame_ms
            return bytes(len(pcm8k))  # the mic is closed while the translation plays
        if not self.playing:
            if self._echo_tail_left_ms <= 0:
                return pcm8k
            self._echo_tail_left_ms -= frame_ms
        samples = np.frombuffer(pcm8k, dtype="<i2").astype(np.float32) / 32768.0
        level = float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0
        if level >= self.echo_gate_level:
            return pcm8k  # loud: a real person talking over us
        self.echo_blocked_ms += frame_ms
        return bytes(len(pcm8k))  # silence, so the turn detector keeps its timing

    def use_detector(self, detector: TurnDetector) -> None:
        """Switch turn detector (e.g. once the role is known), before audio arrives."""
        self._detector = detector

    def set_turn_handler(self, on_turn: TurnHandler | None) -> None:
        self._on_turn = on_turn

    async def _detected(self, events) -> None:
        for event in events:
            if isinstance(event, SpeechInterrupts):
                if self.playing and self.interruptible:
                    await self.clear()
                    self.barge_ins += 1
                if self.on_interrupt is not None and self.interruptible:
                    await self.on_interrupt()
            elif isinstance(event, SpeechStarted):
                if self._only_soft_playing:
                    await self.clear()  # "one moment" is never worth talking over them
                if self._on_turn:
                    await self._on_turn(event)  # e.g. to warm connections early
            elif isinstance(event, (TurnEnded, TurnMayEnd, TurnDone)) and self._on_turn:
                await self._on_turn(event)
            elif isinstance(event, NoiseIgnored):
                self.noise_ignored += 1
                if self._on_turn:
                    await self._on_turn(event)  # a translation held for it can go now

    @property
    def _only_soft_playing(self) -> bool:
        pending = self._pending_marks
        return bool(pending) and pending <= self._soft_marks and not self._streaming

    async def play(self, pcm16: bytes, sample_rate: int, soft: bool = False) -> str:
        """Send speech to the caller in 20 ms pieces, followed by a mark. Returns the mark name.

        `soft`: a clip that stops the moment this person starts speaking (any sound,
        not a second of it), e.g. an acknowledgement."""
        if self.stream_sid is None:
            raise RuntimeError("no Twilio stream yet (the 'start' message hasn't arrived)")
        resampler = StreamingResampler(sample_rate, twilio.SAMPLE_RATE)
        audio = mulaw.encode(resampler.process(pcm16) + resampler.flush())
        async with self._play_lock:  # wait for a streamed reply on this leg to finish
            for i in range(0, len(audio), twilio.FRAME_BYTES):
                await self._send(
                    twilio.media_message(self.stream_sid, audio[i : i + twilio.FRAME_BYTES])
                )
            name = await self._send_mark()
            if soft:
                self._soft_marks.add(name)
            return name

    async def _send_mark(self) -> str:
        """Twilio echoes the mark once everything sent before it has been heard."""
        self._marks_sent += 1
        name = f"play-{self._marks_sent}"
        self._pending_marks.add(name)
        self._played.clear()
        await self._send(twilio.mark_message(self.stream_sid, name))
        return name

    async def wait_until_played(self, timeout: float) -> bool:
        """Wait until the caller has heard everything we sent (or the call ended).

        Returns False if that takes longer than `timeout` seconds, for example
        because Twilio never echoed the mark.
        """
        if self._played.is_set() or self.ended.is_set():
            return True
        waits = [asyncio.create_task(self._played.wait()), asyncio.create_task(self.ended.wait())]
        done, pending = await asyncio.wait(
            waits, timeout=timeout, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        return bool(done)

    async def clear(self) -> None:
        """Stop playing: Twilio drops any of our audio it hasn't played yet."""
        if self.stream_sid is not None:
            await self._send(twilio.clear_message(self.stream_sid))
        self._pending_marks.clear()
        self._soft_marks.clear()
        # What already played can still come back through the phone's mic.
        self._echo_tail_left_ms = self.echo_tail_ms
        # Drop the rest of a stream; its owner sees stream_chunk return False and
        # releases the leg with end_stream.
        self._stream_open, self._streaming, self._stream_buffer = False, False, b""
        self._played.set()
