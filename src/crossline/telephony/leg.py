"""One side of a phone call on Twilio.

Incoming:  Twilio media (8 kHz mu-law) -> decode -> resample to 16 kHz -> turn detector
Outgoing:  speech (any rate) -> resample to 8 kHz -> mu-law -> 20 ms media messages + a mark

Twilio echoes each mark back once the audio before it has actually been played,
so `playing` is true exactly while the caller can still hear our audio. If the
caller starts speaking while we're playing, we send "clear" so Twilio drops the
rest (barge-in).
"""

import asyncio
from collections.abc import Awaitable, Callable

from crossline.audio import mulaw
from crossline.audio.resample import StreamingResampler
from crossline.telephony import twilio
from crossline.turn.detector import NoiseIgnored, SpeechStarted, TurnDetector, TurnEnded

PIPELINE_RATE = 16000

Send = Callable[[str], Awaitable[None]]
TurnHandler = Callable[[TurnEnded], Awaitable[None]]
StartHandler = Callable[[twilio.Start], Awaitable[None]]


class PhoneLeg:
    def __init__(
        self,
        send: Send,
        on_turn: TurnHandler | None = None,
        detector: TurnDetector | None = None,
        on_start: StartHandler | None = None,
    ) -> None:
        self._send = send
        self._on_turn = on_turn
        self._on_start = on_start
        self._detector = detector or TurnDetector(sample_rate=PIPELINE_RATE)
        self._resample_in = StreamingResampler(twilio.SAMPLE_RATE, PIPELINE_RATE)
        self._pending_marks: set[str] = set()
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

    @property
    def playing(self) -> bool:
        return bool(self._pending_marks)

    async def handle(self, message: str) -> None:
        """Process one WebSocket text message from Twilio."""
        event = twilio.parse(message)
        if isinstance(event, twilio.Start):
            self.stream_sid, self.call_sid = event.stream_sid, event.call_sid
            self.parameters = event.custom_parameters
            if self._on_start:
                await self._on_start(event)
        elif isinstance(event, twilio.Media):
            pcm8k = mulaw.decode(event.mulaw)
            await self._detected(self._detector.feed(self._resample_in.process(pcm8k)))
        elif isinstance(event, twilio.Mark):
            self._pending_marks.discard(event.name)
            if not self._pending_marks:
                self._played.set()
        elif isinstance(event, twilio.Stop):
            await self._detected(self._detector.flush())
            self.ended.set()

    def set_turn_handler(self, on_turn: TurnHandler | None) -> None:
        self._on_turn = on_turn

    async def _detected(self, events) -> None:
        for event in events:
            if isinstance(event, SpeechStarted) and self.playing and self.interruptible:
                await self.clear()
                self.barge_ins += 1
            elif isinstance(event, TurnEnded) and self._on_turn:
                await self._on_turn(event)
            elif isinstance(event, NoiseIgnored):
                self.noise_ignored += 1

    async def play(self, pcm16: bytes, sample_rate: int) -> str:
        """Send speech to the caller in 20 ms pieces, followed by a mark. Returns the mark name."""
        if self.stream_sid is None:
            raise RuntimeError("no Twilio stream yet (the 'start' message hasn't arrived)")
        resampler = StreamingResampler(sample_rate, twilio.SAMPLE_RATE)
        audio = mulaw.encode(resampler.process(pcm16) + resampler.flush())
        for i in range(0, len(audio), twilio.FRAME_BYTES):
            await self._send(
                twilio.media_message(self.stream_sid, audio[i : i + twilio.FRAME_BYTES])
            )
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
        self._played.set()
