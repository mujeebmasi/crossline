"""Measuring a recorded call: where speech is on each channel, and how long each
person waits between finishing a sentence and hearing the translation."""

import numpy as np
import pytest

from crossline.gaps import Gap, reply_gaps, speech_segments

RATE = 8000


def tone(seconds: float, level: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return level * np.sin(2 * np.pi * 300 * t)


def quiet(seconds: float, noise: float = 0.0) -> np.ndarray:
    rng = np.random.default_rng(1)
    return noise * rng.standard_normal(int(seconds * RATE))


def test_finds_speech_to_within_a_frame():
    audio = np.concatenate([quiet(1), tone(2), quiet(1.5), tone(1), quiet(1)])
    segments = speech_segments(audio, RATE)
    assert len(segments) == 2
    for (start, end), (want_start, want_end) in zip(segments, [(1, 3), (4.5, 5.5)], strict=True):
        assert start == pytest.approx(want_start, abs=0.03)
        assert end == pytest.approx(want_end, abs=0.03)


def test_a_short_pause_inside_a_sentence_does_not_split_it():
    audio = np.concatenate([quiet(0.5), tone(1), quiet(0.3), tone(1), quiet(0.5)])
    assert len(speech_segments(audio, RATE)) == 1


def test_clicks_and_line_noise_are_not_speech():
    audio = np.concatenate([quiet(1, noise=0.003), tone(0.08), quiet(1, noise=0.003)])
    assert speech_segments(audio, RATE) == []


def test_speech_over_line_noise_is_still_found():
    noisy = quiet(4, noise=0.003)
    noisy[RATE : 3 * RATE] += tone(2)
    [(start, end)] = speech_segments(noisy, RATE)
    assert start == pytest.approx(1, abs=0.03) and end == pytest.approx(3, abs=0.03)


def test_int16_samples_work_too():
    audio = (np.concatenate([quiet(0.5), tone(1), quiet(0.5)]) * 32767).astype(np.int16)
    assert len(speech_segments(audio, RATE)) == 1


def test_the_gap_runs_from_the_end_of_the_sentence_to_the_first_sound_of_the_reply():
    gaps = reply_gaps(spoke=[(0.0, 2.0), (2.8, 4.0), (9.0, 10.0)], heard=[(5.1, 7.0), (11.5, 12)])
    assert gaps == [
        Gap(spoke_from=0.0, spoke_to=4.0, heard_at=5.1, heard_until=7.0, answered_at=9.0),
        Gap(spoke_from=9.0, spoke_to=10.0, heard_at=11.5, heard_until=12, answered_at=None),
    ]
    assert [round(g.seconds, 2) for g in gaps] == [1.1, 1.5]


def test_the_reply_runs_until_the_person_speaks_again_and_says_how_fast_they_answered():
    [gap] = reply_gaps(spoke=[(0.0, 2.0), (8.0, 9.0)], heard=[(3.0, 4.5), (4.9, 7.2)])
    assert (gap.heard_at, gap.heard_until, gap.answered_at) == (3.0, 7.2, 8.0)
    assert round(gap.reply_seconds, 2) == 4.2 and round(gap.answer_seconds, 2) == 0.8


def test_a_reply_that_starts_while_still_speaking_is_not_a_gap():
    assert reply_gaps(spoke=[(0.0, 3.0)], heard=[(2.5, 4.0)]) == []


def test_a_sentence_with_no_reply_before_the_next_one_joins_it():
    gaps = reply_gaps(spoke=[(0.0, 1.0), (6.0, 7.0)], heard=[(8.0, 9.0)])
    assert gaps == [
        Gap(spoke_from=0.0, spoke_to=7.0, heard_at=8.0, heard_until=9.0, answered_at=None)
    ]


def test_nothing_heard_after_the_last_sentence_is_no_gap():
    assert reply_gaps(spoke=[(0.0, 1.0)], heard=[]) == []


def test_a_reply_that_overlapped_the_end_of_a_turn_still_separates_it_from_the_next():
    # Call 13: they said a word just as the reply began; the next sentence is a new turn.
    gaps = reply_gaps(
        spoke=[(13.1, 16.2), (17.2, 17.9), (21.6, 23.0)], heard=[(17.6, 19.1), (24.2, 26.9)]
    )
    assert [(g.spoke_from, g.heard_at) for g in gaps] == [(21.6, 24.2)]
