"""Voice activity detection: is someone speaking in this frame?

`EnergyVad` is the adaptive loudness detector proven in meet-translate's real
calls: speech is sound clearly louder than this caller's own background noise.
The background is learned all the time, following the level down quickly and
up slowly, so it settles on the noise floor between syllables. (Learning it
only "while quiet" broke on a line with steady noise: the noise was taken for
endless speech and no pause was ever seen.)
"""

import math
from abc import ABC, abstractmethod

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
        fall_ms: float = 140.0,  # background follows the level down within ~0.1 s
        rise_ms: float = 10_000.0,  # ...and up only over ~10 s
    ) -> None:
        self.min_level, self.above_background = min_level, above_background
        self.fall_ms, self.rise_ms = fall_ms, rise_ms
        self.reset()

    def reset(self) -> None:
        self.background = self.min_level / self.above_background

    @staticmethod
    def level(frame: np.ndarray) -> float:
        return float(np.sqrt(np.mean(np.square(frame, dtype=np.float64)))) if frame.size else 0.0

    def is_speech(self, frame: np.ndarray, frame_ms: float) -> bool:
        level = self.level(frame)
        tau = self.fall_ms if level < self.background else self.rise_ms
        keep = math.exp(-frame_ms / tau)
        self.background = self.background * keep + level * (1 - keep)
        return level > max(self.min_level, self.background * self.above_background)
