"""Voice activity detection: is someone speaking in this frame?

`EnergyVad` treats speech as sound clearly louder than this caller's own
background noise (the idea behind meet-translate's real-call pause detector).

The background is the quietest frame of the last `window_ms` (a rolling
minimum). Speech always has short gaps between syllables, so the minimum sits
on the real noise floor while someone talks; steady line hiss is its own
minimum, so it becomes the background at once, even at the very start of a
call. (Two earlier designs failed tests: a background that rose slowly took the
first seconds of a hissing line for speech, and a faster start missed speech in
a call's first half second.)
"""

from abc import ABC, abstractmethod
from collections import deque

import numpy as np


class VoiceActivityDetector(ABC):
    @abstractmethod
    def is_speech(self, frame: np.ndarray, frame_ms: float) -> bool:
        """`frame` is float32 audio in [-1, 1] covering `frame_ms` milliseconds."""

    def reset(self) -> None:  # noqa: B027  (optional hook)
        pass


class EnergyVad(VoiceActivityDetector):
    def __init__(
        self,
        min_level: float = 0.003,  # never treat anything quieter as speech (soft voices pass)
        above_background: float = 3.0,  # speech = this many times louder than the background
        window_ms: float = 1500.0,  # the background is the quietest frame of this window
    ) -> None:
        self.min_level, self.above_background, self.window_ms = (
            min_level,
            above_background,
            window_ms,
        )
        self._levels: deque[float] = deque()
        self._window_frames = 0

    def reset(self) -> None:
        self._levels.clear()

    @property
    def background(self) -> float:
        """Quietest recent frame, before the current one is added (0.0 with no history)."""
        return min(self._levels) if self._levels else 0.0

    @staticmethod
    def level(frame: np.ndarray) -> float:
        return float(np.sqrt(np.mean(np.square(frame, dtype=np.float64)))) if frame.size else 0.0

    def is_speech(self, frame: np.ndarray, frame_ms: float) -> bool:
        if not self._window_frames:
            self._window_frames = max(1, round(self.window_ms / frame_ms))
        level = self.level(frame)
        # Compare with the frames *before* this one: with no history yet, the first
        # frame of a call is judged against `min_level` alone.
        speech = level > max(self.min_level, self.background * self.above_background)
        self._levels.append(level)
        if len(self._levels) > self._window_frames:
            self._levels.popleft()
        return speech
