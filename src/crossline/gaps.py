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
    heard_until: float  # the last sound of the reply, before they spoke again
    answered_at: float | None  # when they spoke again (None: they didn't)

    @property
    def seconds(self) -> float:
        """The silence: from the end of their turn to the first sound of the reply."""
        return self.heard_at - self.spoke_to

    @property
    def reply_seconds(self) -> float:
        return self.heard_until - self.heard_at

    @property
    def answer_seconds(self) -> float | None:
        """From the end of the reply to their next turn: how fast they answered."""
        return None if self.answered_at is None else self.answered_at - self.heard_until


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
    heard = sorted(heard)
    turns: list[tuple[float, float]] = []
    for start, end in sorted(spoke):
        if turns and not any(turns[-1][0] < h < start for h, _ in heard):
            turns[-1] = (turns[-1][0], end)  # nothing came back yet: still the same turn
        else:
            turns.append((start, end))
    gaps = []
    for i, (start, end) in enumerate(turns):
        if any(start < h <= end for h, _ in heard):
            continue  # the reply began while they were still talking
        following = turns[i + 1][0] if i + 1 < len(turns) else None
        reply = [
            (h, until) for h, until in heard if h > end and (following is None or h < following)
        ]
        if reply:
            gaps.append(Gap(start, end, reply[0][0], max(u for _, u in reply), following))
    return gaps
