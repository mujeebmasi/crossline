"""Turns end after a pause; noise, short pauses and long monologues are handled."""

import numpy as np
import pytest

from crossline.turn.detector import (
    NoiseIgnored,
    SpeechStarted,
    TurnDetector,
    TurnEnded,
    TurnMayEnd,
)

RATE = 16000
rng = np.random.default_rng(11)


def silence(ms: float, amplitude: float = 0.0005) -> bytes:
    n = int(RATE * ms / 1000)
    return (amplitude * rng.standard_normal(n) * 32767).astype("<i2").tobytes()


def speech(ms: float, amplitude: float = 0.2) -> bytes:
    """Voice-like test audio: syllables of ~260 ms with ~40 ms near-gaps between
    them, as real speech has (the gaps keep the background level honest)."""
    t = np.arange(int(RATE * ms / 1000)) / RATE
    wave = amplitude * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    in_gap = (t * 1000) % 300 >= 260
    in_gap &= (t * 1000) < (ms - 60)  # always end on a syllable
    wave[in_gap] *= 0.02
    return (wave * 32767).astype("<i2").tobytes()


def run(audio: bytes, chunk: int = 640, **settings) -> list:
    detector = TurnDetector(sample_rate=RATE, **settings)
    events = []
    for i in range(0, len(audio), chunk):
        events += detector.feed(audio[i : i + chunk])
    return events + detector.flush()


def turns(events) -> list[TurnEnded]:
    return [e for e in events if isinstance(e, TurnEnded)]


def ms_of(pcm16: bytes) -> float:
    return len(pcm16) / 2 / RATE * 1000


def test_one_sentence_ends_half_a_second_after_the_speaker_stops():
    events = run(silence(500) + speech(1000) + silence(1000))
    assert isinstance(events[0], SpeechStarted) and events[0].at_ms == pytest.approx(500, abs=20)
    (turn,) = turns(events)
    assert turn.reason == "pause"
    assert turn.speech_ms == pytest.approx(1000, abs=40)
    assert turn.ended_at_ms == pytest.approx(1500 + 500, abs=40)  # speech end + pause


def test_a_pause_ending_reports_how_long_the_detector_waited():
    (turn,) = turns(run(silence(500) + speech(1000) + silence(1000)))
    assert turn.reason == "pause"
    assert 500 <= turn.endpoint_ms < 520


def test_max_length_and_flush_endings_report_no_endpoint_wait():
    (long_turn,) = turns(run(silence(300) + speech(16_000)))[:1]
    assert long_turn.reason == "max_length" and long_turn.endpoint_ms == 0
    (flushed,) = turns(run(silence(300) + speech(1000)))
    assert flushed.reason == "flush" and flushed.endpoint_ms == 0


def test_turn_audio_keeps_pre_roll_and_trims_trailing_silence():
    (turn,) = turns(run(silence(500) + speech(1000) + silence(1000)))
    assert ms_of(turn.pcm16) == pytest.approx(200 + 1000 + 100, abs=40)


def test_a_click_is_ignored_not_translated():
    events = run(silence(500) + speech(100) + silence(1000))
    assert turns(events) == [] and any(isinstance(e, NoiseIgnored) for e in events)


def test_a_short_thinking_pause_does_not_split_the_turn():
    (turn,) = turns(run(silence(300) + speech(800) + silence(300) + speech(800) + silence(900)))
    assert turn.speech_ms == pytest.approx(1900, abs=60)


def test_a_long_pause_splits_into_two_turns():
    assert (
        len(turns(run(silence(300) + speech(800) + silence(700) + speech(800) + silence(900)))) == 2
    )


def test_long_monologue_is_cut_at_the_maximum_length():
    found = turns(run(silence(200) + speech(20_000) + silence(800)))
    assert found[0].reason == "max_length" and found[0].speech_ms == pytest.approx(15_000, abs=40)
    assert len(found) == 2


def test_chunk_size_does_not_change_the_result():
    audio = silence(400) + speech(900) + silence(600) + speech(700) + silence(800)
    small = [(type(e), round(getattr(e, "ended_at_ms", 0))) for e in run(audio, chunk=7)]
    large = [(type(e), round(getattr(e, "ended_at_ms", 0))) for e in run(audio, chunk=3200)]
    assert small == large


def test_speech_still_going_at_the_end_of_the_stream_is_flushed():
    (turn,) = turns(run(silence(300) + speech(1200)))
    assert turn.reason == "flush"


def on_line(voice: bytes, hiss: float) -> bytes:
    """Voice on a noisy phone line: the hiss continues underneath the speech."""
    a = np.frombuffer(voice, dtype="<i2").astype(np.int32)
    b = np.frombuffer(silence(len(a) / RATE * 1000, hiss), dtype="<i2").astype(np.int32)
    return np.clip(a + b[: len(a)], -32768, 32767).astype("<i2").tobytes()


def test_speech_over_a_steady_noisy_line_is_still_split_into_turns():
    hiss = 0.02
    audio = silence(20_000, hiss)  # the line hisses before anyone speaks
    for _ in range(2):
        audio += on_line(speech(900, 0.3), hiss) + silence(900, hiss)
    events = run(audio)
    assert len(turns(events)) == 2
    assert not any(isinstance(e, TurnEnded) and e.ended_at_ms < 20_000 for e in events)


# Early start: a hint after a short quiet, so translation can begin before the turn ends.


def early(events) -> list[TurnMayEnd]:
    return [e for e in events if isinstance(e, TurnMayEnd)]


def test_early_start_hints_once_before_the_turn_ends_with_the_same_audio():
    events = run(silence(500) + speech(1000) + silence(1000), early_ms=200)
    (hint,) = early(events)
    (turn,) = turns(events)
    assert events.index(hint) < events.index(turn)
    assert hint.at_ms == pytest.approx(1500 + 200, abs=40)  # speech end + 200 ms of quiet
    assert hint.pcm16 == turn.pcm16  # so a translation started early can be used as is


def test_early_start_is_off_unless_asked_for():
    assert early(run(silence(500) + speech(1000) + silence(1000))) == []


def test_speech_after_a_short_pause_makes_a_new_hint_and_only_the_last_one_matches():
    audio = silence(500) + speech(1000) + silence(300) + speech(800) + silence(1000)
    events = run(audio, early_ms=200)
    first, last = early(events)
    (turn,) = turns(events)
    assert first.pcm16 != turn.pcm16  # the speaker carried on: that hint is stale
    assert last.pcm16 == turn.pcm16


def test_early_start_never_hints_for_noise():
    events = run(silence(500) + speech(200) + silence(1000), early_ms=200)
    assert early(events) == [] and turns(events) == []


def test_early_start_waits_for_the_kept_tail_so_the_audio_still_matches():
    events = run(silence(500) + speech(1000) + silence(1000), early_ms=40, tail_ms=100)
    (hint,) = early(events)
    (turn,) = turns(events)
    assert hint.pcm16 == turn.pcm16
    assert hint.at_ms == pytest.approx(1500 + 100, abs=40)


def confirmed(events) -> list:
    from crossline.turn.detector import SpeechConfirmed

    return [e for e in events if isinstance(e, SpeechConfirmed)]


def test_a_short_bump_starts_speech_but_is_never_confirmed():
    # Call 12: a 0.1 s blip as the translation began cut it off.
    events = run(silence(500) + speech(100) + silence(1000))
    assert any(isinstance(e, SpeechStarted) for e in events)
    assert confirmed(events) == []


def test_real_speech_is_confirmed_once_after_300_ms_of_it():
    [event] = confirmed(run(silence(500) + speech(1500) + silence(1000)))
    assert event.at_ms == pytest.approx(500 + 340, abs=60)  # 300 ms loud, plus a syllable gap


# Phrases (the agent's leg): a long reply is cut at its clause pauses, so the first
# clause is translated while the agent is still talking (senior review, call 14).
PHRASES = dict(phrase_pause_ms=250, phrase_min_ms=1000)


def done(events) -> list:
    from crossline.turn.detector import TurnDone

    return [e for e in events if isinstance(e, TurnDone)]


def test_a_clause_pause_after_a_second_of_speech_cuts_a_phrase():
    audio = silence(300) + speech(1500) + silence(300) + speech(1200) + silence(700)
    first, second = turns(run(audio, **PHRASES))
    assert first.reason == "phrase" and first.speech_ms == pytest.approx(1500, abs=60)
    assert first.endpoint_ms == pytest.approx(250, abs=20)
    assert second.reason == "phrase"  # 1.2 s, then quiet: cut at 250 ms too
    assert len(done(run(audio, **PHRASES))) == 1  # and the reply is over once, at 500 ms


def test_the_reply_is_over_after_the_full_pause_with_no_more_speech():
    events = run(silence(300) + speech(1500) + silence(700), **PHRASES)
    [phrase] = turns(events)
    [over] = done(events)
    assert over.at_ms == pytest.approx(300 + 1500 + 500, abs=30)
    assert events.index(phrase) < events.index(over)


def test_under_a_second_of_speech_is_never_cut_at_a_short_pause():
    audio = silence(300) + speech(700) + silence(300) + speech(700) + silence(700)
    [turn] = turns(run(audio, **PHRASES))  # not cut after the first 0.7 s
    assert turn.speech_ms == pytest.approx(1700, abs=60)
    short = run(silence(300) + speech(700) + silence(700), **PHRASES)
    [alone] = turns(short)  # a short reply waits for the full pause, like any turn
    assert alone.reason == "pause" and done(short) == []


def test_a_short_word_right_after_a_phrase_is_kept_not_ignored_as_noise():
    # "...my order number is" (pause) "five" — a follow-on word must not be lost.
    audio = silence(300) + speech(1500) + silence(300) + speech(260) + silence(700)
    found = turns(run(audio, **PHRASES))
    assert len(found) == 2 and found[1].speech_ms == pytest.approx(260, abs=40)


def test_a_phrase_reports_when_its_speech_started():
    [turn] = turns(run(silence(300) + speech(1500) + silence(700), **PHRASES))
    assert turn.started_at_ms == pytest.approx(300, abs=20)


def test_phrases_are_off_unless_asked_for():
    audio = silence(300) + speech(1500) + silence(300) + speech(1200) + silence(700)
    events = run(audio)
    assert [t.reason for t in turns(events)] == ["pause"] and done(events) == []


def test_a_click_right_after_a_phrase_still_lets_the_reply_end():
    audio = silence(300) + speech(1500) + silence(300) + speech(60) + silence(800)
    events = run(audio, **PHRASES)
    assert [t.reason for t in turns(events)] == ["phrase"] and len(done(events)) == 1


# The first piece of a reply goes out sooner than the rest: the caller is timing
# the opening words (senior review, round 2).
FIRST = dict(PHRASES, first_phrase_pause_ms=150, first_phrase_min_ms=400)


def test_the_first_piece_of_a_reply_is_cut_at_a_shorter_pause_and_length():
    audio = silence(300) + speech(600) + silence(170) + speech(1500) + silence(700)
    first, *rest = turns(run(audio, **FIRST))
    assert first.reason == "phrase" and first.speech_ms == pytest.approx(600, abs=60)
    assert first.endpoint_ms == pytest.approx(150, abs=20)
    assert len(rest) == 1  # the next piece follows the longer rules


def test_later_pieces_keep_the_longer_rules():
    # After the first piece, 0.6 s then a 170 ms pause is not enough to cut again.
    audio = silence(300) + speech(600) + silence(170) + speech(600) + silence(170)
    audio += speech(600) + silence(700)
    found = turns(run(audio, **FIRST))
    assert len(found) == 2 and found[1].speech_ms == pytest.approx(1370, abs=80)


def test_without_first_piece_settings_every_piece_uses_the_same_rules():
    audio = silence(300) + speech(600) + silence(170) + speech(1500) + silence(700)
    [turn] = turns(run(audio, **PHRASES))  # 0.6 s < 1 s: not cut at the first pause
    assert turn.speech_ms == pytest.approx(2270, abs=80)


# Call 14's laptop mic: background noise at -45 dB (the agent's voice: -25 dB) made
# pieces that speech-to-text turned into words ("Quick.", "Yes.").
QUIET = dict(quiet_turn_db=15)


def test_a_sound_far_quieter_than_this_persons_voice_is_noise_not_a_sentence():
    audio = silence(300) + speech(1000, amplitude=0.2) + silence(700)
    audio += speech(800, amplitude=0.01) + silence(700)  # 26 dB quieter: room noise
    audio += speech(900, amplitude=0.15) + silence(700)  # the person again
    events = run(audio, **QUIET)
    assert [round(t.speech_ms, -2) for t in turns(events)] == [1000, 900]
    assert any(isinstance(e, NoiseIgnored) for e in events)


def test_the_first_sound_is_kept_since_there_is_no_voice_to_compare_with_yet():
    [turn] = turns(run(silence(300) + speech(800, amplitude=0.01) + silence(700), **QUIET))
    assert turn.speech_ms == pytest.approx(800, abs=60)


def test_a_slightly_softer_sentence_is_still_a_sentence():
    audio = silence(300) + speech(1000, amplitude=0.2) + silence(700)
    audio += speech(900, amplitude=0.06) + silence(700)  # 10 dB softer
    assert len(turns(run(audio, **QUIET))) == 2


# Talking over a reply (call 16): a short "haan" or "okay" must not cut the reply
# off; only a longer stretch of speech counts as interrupting it.
def interrupts(events) -> list:
    from crossline.turn.detector import SpeechInterrupts

    return [e for e in events if isinstance(e, SpeechInterrupts)]


def test_by_default_speech_interrupts_as_soon_as_it_is_confirmed():
    events = run(silence(500) + speech(1500) + silence(1000))
    [confirm] = confirmed(events)
    [interrupt] = interrupts(events)
    assert interrupt.at_ms == confirm.at_ms


def test_a_short_word_is_speech_but_not_an_interruption_when_one_needs_a_second():
    events = run(silence(500) + speech(600) + silence(1000), interrupt_ms=1000)
    assert len(confirmed(events)) == 1  # still someone talking (the listener waits for it)
    assert interrupts(events) == []


def test_a_second_of_speech_interrupts_once():
    events = run(silence(500) + speech(2500) + silence(1000), interrupt_ms=1000)
    [interrupt] = interrupts(events)
    assert interrupt.at_ms == pytest.approx(500 + 1150, abs=120)  # 1 s loud, plus gaps
