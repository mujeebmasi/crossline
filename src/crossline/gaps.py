"""Measure a recorded call: how long each person waits, after finishing a
sentence, before they hear the translation.

Works on Twilio's two-channel recording of one phone leg: one channel is what
that person said, the other is what they heard. Speech is found by loudness in
20 ms frames, relative to the line's own noise floor; short pauses inside a
sentence are bridged and clicks are dropped.

The times are at Twilio's media server, so the phone network between Twilio and
the handset (roughly 0.1-0.3 s each way) is not included.
"""

from dataclasses import dataclass

import numpy as np

FRAME_MS = 20


@dataclass(frozen=True)
class Gap:
    spoke_from: float  # the turn (one or more sentences) started, seconds into the call
    spoke_to: float  # ...and ended
    heard_at: float  # the first sound of the reply

    @property
    def seconds(self) -> float:
        return self.heard_at - self.spoke_to


def speech_segments(
    samples: np.ndarray,
    rate: int,
    min_ms: int = 250,
    join_ms: int = 600,
    above_floor_db: float = 15.0,
    quietest_db: float = -50.0,
) -> list[tuple[float, float]]:
    """(start, end) seconds of each stretch of speech."""
    audio = samples.astype(np.float64)
    if samples.dtype == np.int16:
        audio /= 32768.0
    frame = rate * FRAME_MS // 1000
    count = len(audio) // frame
    if count == 0:
        return []
    frames = audio[: count * frame].reshape(count, frame)
    db = 10 * np.log10(np.mean(frames**2, axis=1) + 1e-10)
    floor = np.percentile(db, 10)
    loud = db > max(floor + above_floor_db, quietest_db)

    segments: list[list[int]] = []
    for i in np.flatnonzero(loud):
        if segments and i - segments[-1][1] <= join_ms // FRAME_MS:
            segments[-1][1] = i + 1
        else:
            segments.append([i, i + 1])
    seconds = FRAME_MS / 1000
    return [
        (start * seconds, end * seconds)
        for start, end in segments
        if (end - start) * FRAME_MS >= min_ms
    ]


def reply_gaps(spoke: list[tuple[float, float]], heard: list[tuple[float, float]]) -> list[Gap]:
    """Pair each turn with the reply that follows it. Sentences said one after
    another with nothing heard in between are one turn; a reply that starts
    before the turn ends (talking over each other) is not a gap."""
    gaps: list[Gap] = []
    turn: tuple[float, float] | None = None
    heard_starts = sorted(start for start, _ in heard)
    for start, end in sorted(spoke):
        if turn and not any(turn[1] < h < start for h in heard_starts):
            turn = (turn[0], end)  # nothing came back yet: still the same turn
        else:
            if turn:
                gaps += _reply(turn, heard_starts)
            turn = (start, end)
    if turn:
        gaps += _reply(turn, heard_starts)
    return gaps


def _reply(turn: tuple[float, float], heard_starts: list[float]) -> list[Gap]:
    if any(turn[0] < h <= turn[1] for h in heard_starts):
        return []  # the reply began while they were still talking
    after = [h for h in heard_starts if h > turn[1]]
    return [Gap(turn[0], turn[1], after[0])] if after else []
