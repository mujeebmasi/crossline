"""Turn detection: split a stream of caller audio into finished turns.

Feed 16-bit mono PCM in chunks of any size; get events back:
- SpeechStarted: the caller began speaking (useful for barge-in).
- TurnEnded: the caller finished; carries the turn's audio, ready for speech-to-text.
- NoiseIgnored: a sound too short to be speech (a click, a breath, a bump).

Rules (from meet-translate's real calls):
- a turn ends after `pause_ms` of quiet;
- sounds shorter than `min_speech_ms` are ignored, so noise never becomes a
  made-up sentence;
- very long speech is cut at `max_turn_ms`, so a monologue is translated in pieces;
- `pre_roll_ms` of audio before speech is kept, so the first syllable isn't clipped;
- trailing silence is trimmed to `tail_ms` (speech-to-text is billed by length).

All times are audio time in milliseconds since the stream started.
"""

from collections import deque
from dataclasses import dataclass

import numpy as np

from crossline.turn.vad import EnergyVad, VoiceActivityDetector


@dataclass(frozen=True)
class SpeechStarted:
    at_ms: float


@dataclass(frozen=True)
class TurnEnded:
    pcm16: bytes
    sample_rate: int
    speech_ms: float  # from first to last loud frame
    ended_at_ms: float  # when the end was decided
    reason: str  # "pause", "max_length" or "flush"
    endpoint_ms: float = 0.0  # waited after the last loud audio before ending ("pause" only)


@dataclass(frozen=True)
class NoiseIgnored:
    duration_ms: float
    at_ms: float


Event = SpeechStarted | TurnEnded | NoiseIgnored


class TurnDetector:
    def __init__(
        self,
        sample_rate: int = 16000,
        frame_ms: int = 20,
        pause_ms: float = 500,
        min_speech_ms: float = 400,
        max_turn_ms: float = 15_000,
        pre_roll_ms: float = 200,
        tail_ms: float = 100,
        vad: VoiceActivityDetector | None = None,
    ) -> None:
        self.sample_rate, self.frame_ms = sample_rate, frame_ms
        self.pause_ms, self.min_speech_ms, self.max_turn_ms = pause_ms, min_speech_ms, max_turn_ms
        self.tail_frames = round(tail_ms / frame_ms)
        self.vad = vad or EnergyVad()
        self._frame_bytes = sample_rate * frame_ms // 1000 * 2
        self._pending = b""
        self._now_ms = 0.0
        self._pre_roll: deque[bytes] = deque(maxlen=round(pre_roll_ms / frame_ms))
        self._speaking = False
        self._turn: list[bytes] = []
        self._start_ms = 0.0
        self._last_loud_end_ms = 0.0
        self._last_loud_index = 0  # index in self._turn of the last loud frame

    def feed(self, pcm16: bytes) -> list[Event]:
        data = self._pending + pcm16
        events: list[Event] = []
        offset = 0
        while len(data) - offset >= self._frame_bytes:
            frame = data[offset : offset + self._frame_bytes]
            offset += self._frame_bytes
            events.extend(self._process_frame(frame))
        self._pending = data[offset:]
        return events

    def flush(self) -> list[Event]:
        """End of stream: finish any turn in progress."""
        self._pending = b""
        return [self._finish("flush")] if self._speaking else []

    def _process_frame(self, frame: bytes) -> list[Event]:
        samples = np.frombuffer(frame, dtype="<i2").astype(np.float32) / 32768.0
        loud = self.vad.is_speech(samples, self.frame_ms)
        frame_start, self._now_ms = self._now_ms, self._now_ms + self.frame_ms

        if not self._speaking:
            if not loud:
                self._pre_roll.append(frame)
                return []
            self._speaking = True
            self._start_ms = frame_start
            self._turn = list(self._pre_roll)
            self._pre_roll.clear()
            self._turn.append(frame)
            self._last_loud_end_ms, self._last_loud_index = self._now_ms, len(self._turn) - 1
            return [SpeechStarted(at_ms=frame_start)]

        self._turn.append(frame)
        if loud:
            self._last_loud_end_ms, self._last_loud_index = self._now_ms, len(self._turn) - 1
        if self._now_ms - self._last_loud_end_ms >= self.pause_ms:
            return [self._finish("pause")]
        if self._now_ms - self._start_ms >= self.max_turn_ms:
            return [self._finish("max_length")]
        return []

    def _finish(self, reason: str) -> Event:
        self._speaking = False
        speech_ms = self._last_loud_end_ms - self._start_ms
        keep = self._turn[: self._last_loud_index + 1 + self.tail_frames]
        self._turn = []
        if speech_ms < self.min_speech_ms:
            return NoiseIgnored(duration_ms=speech_ms, at_ms=self._start_ms)
        return TurnEnded(
            pcm16=b"".join(keep),
            sample_rate=self.sample_rate,
            speech_ms=speech_ms,
            ended_at_ms=self._now_ms,
            reason=reason,
            endpoint_ms=self._now_ms - self._last_loud_end_ms if reason == "pause" else 0.0,
        )
