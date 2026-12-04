"""Turn detection: split a stream of caller audio into finished turns.

Feed 16-bit mono PCM in chunks of any size; get events back:
- SpeechStarted: a sound began (it may turn out to be a click or a breath).
- SpeechConfirmed: that sound has had `confirm_ms` of loud audio, so it's someone
  talking (they're mid-sentence: a translation waits for them). A bump never gets here.
- SpeechInterrupts: that sound has had `interrupt_ms` of loud audio: the moment to
  stop our own audio (barge-in). By default the same moment as SpeechConfirmed; set
  longer so a short "haan" or "okay" over a reply doesn't cut it off (call 16).
- TurnEnded: the caller finished; carries the turn's audio, ready for speech-to-text.
- NoiseIgnored: a sound too short to be speech (a click, a breath, a bump).
- TurnDone (only with phrases): after a phrase, the speaker stayed quiet for the
  full `pause_ms`: their reply is over.
- TurnMayEnd (only with `early_ms`): the speaker has been quiet a little while.
  If the quiet lasts, the turn ends with exactly this audio, so translation can
  start now instead of after the whole pause ("early start").

Rules (from meet-translate's real calls):
- a turn ends after `pause_ms` of quiet;
- sounds shorter than `min_speech_ms` are ignored, so noise never becomes a
  made-up sentence;
- very long speech is cut at `max_turn_ms`, so a monologue is translated in pieces;
- phrases (with `phrase_pause_ms`): once someone has spoken for `phrase_min_ms`, a
  short pause (a clause boundary) already ends the piece, with reason "phrase", so
  it's translated while they carry on; a short word right after it is kept; the
  first piece of a reply can have its own, shorter rules (`first_phrase_*`);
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
class SpeechConfirmed:
    at_ms: float


@dataclass(frozen=True)
class SpeechInterrupts:
    at_ms: float


@dataclass(frozen=True)
class TurnEnded:
    pcm16: bytes
    sample_rate: int
    speech_ms: float  # from first to last loud frame
    ended_at_ms: float  # when the end was decided
    reason: str  # "pause", "phrase", "max_length" or "flush"
    endpoint_ms: float = 0.0  # waited after the last loud audio before ending ("pause"/"phrase")
    started_at_ms: float = 0.0  # when its speech began


@dataclass(frozen=True)
class TurnMayEnd:
    pcm16: bytes  # equal to the TurnEnded audio if the speaker doesn't carry on
    sample_rate: int
    at_ms: float


@dataclass(frozen=True)
class TurnDone:
    at_ms: float


@dataclass(frozen=True)
class NoiseIgnored:
    duration_ms: float
    at_ms: float


Event = (
    SpeechStarted
    | SpeechConfirmed
    | SpeechInterrupts
    | TurnEnded
    | TurnMayEnd
    | TurnDone
    | NoiseIgnored
)


def _rms(samples: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0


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
        early_ms: float | None = None,  # hint (TurnMayEnd) after this much quiet
        confirm_ms: float = 300,  # loud audio before a sound counts as speech
        # Loud audio before speech interrupts what we're playing (None: confirm_ms).
        interrupt_ms: float | None = None,
        phrase_pause_ms: float | None = None,  # a pause this long ends a phrase...
        phrase_min_ms: float = 1000,  # ...once there's been this much speech
        follow_on_min_ms: float = 150,  # speech right after a phrase: shorter is noise
        # The first piece of a reply may be cut sooner: the listener is timing the
        # opening words (None: same rules as every piece).
        first_phrase_pause_ms: float | None = None,
        first_phrase_min_ms: float | None = None,
        # A sound this many dB quieter than this person's voice so far is room
        # noise, not a sentence (call 14's laptop mic: noise -45 dB, voice -25 dB,
        # and speech-to-text made words of the noise). None = off.
        quiet_turn_db: float | None = None,
    ) -> None:
        self.quiet_turn_db = quiet_turn_db
        self._voice_db: float | None = None  # how loud this person's sentences are
        self._loud_levels: list[float] = []  # RMS of the current sound's loud frames
        self.first_phrase_pause_ms, self.first_phrase_min_ms = (
            first_phrase_pause_ms,
            first_phrase_min_ms,
        )
        self.phrase_pause_ms, self.phrase_min_ms = phrase_pause_ms, phrase_min_ms
        self.follow_on_min_ms = follow_on_min_ms
        self._after_phrase = False  # a phrase ended and the full pause hasn't passed
        self._turn_min_ms = min_speech_ms  # shorter than this, the current sound is noise
        self._follow_on = False  # the current sound began right after a phrase
        self.confirm_ms = confirm_ms
        self.interrupt_ms = max(interrupt_ms or confirm_ms, confirm_ms)
        self._interrupting = False
        self._loud_ms = 0.0  # loud audio in the current turn
        self._confirmed = False
        self.sample_rate, self.frame_ms = sample_rate, frame_ms
        self.pause_ms, self.min_speech_ms, self.max_turn_ms = pause_ms, min_speech_ms, max_turn_ms
        self.tail_frames = round(tail_ms / frame_ms)
        # Never before the kept tail is in, so the hint's audio equals the turn's.
        self.early_ms = max(early_ms, self.tail_frames * frame_ms) if early_ms else None
        self._hinted = False  # a TurnMayEnd was sent for the current pause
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

    @property
    def talking(self) -> bool:
        """Someone is mid-sentence: speech confirmed and the turn not ended yet."""
        return self._speaking and self._confirmed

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
                if self._after_phrase and self._now_ms - self._last_loud_end_ms >= self.pause_ms:
                    self._after_phrase = False
                    return [TurnDone(at_ms=self._now_ms)]
                return []
            # Speech right after a phrase carries the same reply on: a short word
            # there ("five") is speech, not a click.
            self._follow_on = self._after_phrase
            self._turn_min_ms = self.follow_on_min_ms if self._follow_on else self.min_speech_ms
            self._after_phrase = False
            self._speaking = True
            self._start_ms = frame_start
            self._turn = list(self._pre_roll)
            self._pre_roll.clear()
            self._turn.append(frame)
            self._loud_levels = [_rms(samples)]
            self._last_loud_end_ms, self._last_loud_index = self._now_ms, len(self._turn) - 1
            self._hinted = False
            self._loud_ms, self._confirmed, self._interrupting = self.frame_ms, False, False
            return [SpeechStarted(at_ms=frame_start)]

        self._turn.append(frame)
        events: list[Event] = []
        if loud:
            self._last_loud_end_ms, self._last_loud_index = self._now_ms, len(self._turn) - 1
            self._hinted = False  # the speaker carried on
            self._loud_ms += self.frame_ms
            self._loud_levels.append(_rms(samples))
            if not self._confirmed and self._loud_ms >= self.confirm_ms:
                self._confirmed = True
                events.append(SpeechConfirmed(at_ms=self._now_ms))
            if not self._interrupting and self._loud_ms >= self.interrupt_ms:
                self._interrupting = True
                events.append(SpeechInterrupts(at_ms=self._now_ms))
        if events:
            return events
        quiet_ms = self._now_ms - self._last_loud_end_ms
        if quiet_ms >= self.pause_ms:
            return [self._finish("pause")]
        pause, least = self.phrase_pause_ms, self.phrase_min_ms
        if not self._follow_on:  # the first piece of a reply
            pause = self.first_phrase_pause_ms or pause
            least = self.first_phrase_min_ms or least
        if (
            self.phrase_pause_ms is not None
            and quiet_ms >= pause
            and self._last_loud_end_ms - self._start_ms >= least
        ):
            self._after_phrase = True
            return [self._finish("phrase")]
        if self._now_ms - self._start_ms >= self.max_turn_ms:
            return [self._finish("max_length")]
        if (
            self.early_ms is not None
            and not self._hinted
            and quiet_ms >= self.early_ms
            and self._last_loud_end_ms - self._start_ms >= self.min_speech_ms
        ):
            self._hinted = True
            return [TurnMayEnd(b"".join(self._kept()), self.sample_rate, at_ms=self._now_ms)]
        return []

    def _too_quiet(self) -> bool:
        """Far quieter than this person's voice: noise. Otherwise learn the voice."""
        if self.quiet_turn_db is None or not self._loud_levels:
            return False
        level = 20 * np.log10(float(np.percentile(self._loud_levels, 90)) + 1e-9)
        if self._voice_db is not None and level < self._voice_db - self.quiet_turn_db:
            return True
        # Follows the voice up at once, down slowly (a softer sentence is still speech).
        voice = level if self._voice_db is None else (self._voice_db + level) / 2
        self._voice_db = max(level, voice)
        return False

    def _kept(self) -> list[bytes]:
        """The turn's audio up to the last loud frame plus the tail."""
        return self._turn[: self._last_loud_index + 1 + self.tail_frames]

    def _finish(self, reason: str) -> Event:
        self._speaking = False
        speech_ms = self._last_loud_end_ms - self._start_ms
        keep = self._kept()
        self._turn = []
        if speech_ms < self._turn_min_ms or self._too_quiet():
            if self._follow_on:
                self._after_phrase = True  # a click after a phrase: the reply can still end
            return NoiseIgnored(duration_ms=speech_ms, at_ms=self._start_ms)
        return TurnEnded(
            pcm16=b"".join(keep),
            sample_rate=self.sample_rate,
            speech_ms=speech_ms,
            ended_at_ms=self._now_ms,
            reason=reason,
            endpoint_ms=self._now_ms - self._last_loud_end_ms
            if reason in ("pause", "phrase")
            else 0.0,
            started_at_ms=self._start_ms,
        )
