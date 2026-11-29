"""The energy VAD hears soft voices, ignores quiet rooms, and adapts to noisy lines."""

import numpy as np

from crossline.turn.vad import EnergyVad

FRAME_MS = 20
N = 320  # 20 ms at 16 kHz
rng = np.random.default_rng(5)


def tone(amplitude: float) -> np.ndarray:
    t = np.arange(N) / 16000
    return (amplitude * np.sin(2 * np.pi * 220 * t)).astype(np.float32)


def noise(amplitude: float) -> np.ndarray:
    return (amplitude * rng.standard_normal(N)).astype(np.float32)


def run(vad: EnergyVad, frames) -> list[bool]:
    return [vad.is_speech(f, FRAME_MS) for f in frames]


def test_quiet_room_is_not_speech():
    assert not any(run(EnergyVad(), [noise(0.0005)] * 100))


def test_normal_voice_is_speech():
    vad = EnergyVad()
    run(vad, [noise(0.0005)] * 25)
    assert all(run(vad, [tone(0.2)] * 10))


def test_soft_voice_on_a_laptop_mic_is_still_speech():
    vad = EnergyVad()
    run(vad, [noise(0.0005)] * 25)
    assert all(run(vad, [tone(0.008)] * 10))  # quiet, but well above the room


def test_steady_line_noise_stops_counting_as_speech_after_it_is_learned():
    vad = EnergyVad()
    decisions = run(vad, [noise(0.02)] * 1500)  # 30 s of steady hiss
    assert not any(decisions[-250:])  # last 5 s: learned as background
    run(vad, [noise(0.02)] * 5)
    assert all(run(vad, [tone(0.3) + noise(0.02)] * 10))  # speech over the hiss is heard


def test_reset_forgets_the_background():
    vad = EnergyVad()
    run(vad, [noise(0.05)] * 100)
    vad.reset()
    assert vad.background == 0.0


def test_speech_in_the_very_first_frame_of_a_call_is_heard():
    assert run(EnergyVad(), [tone(0.2)])[0]


def test_a_call_that_starts_on_a_hissing_line_settles_within_a_second():
    decisions = run(EnergyVad(), [noise(0.02)] * 250)  # 5 s of hiss from the very start
    assert sum(decisions) <= 2  # at most a frame or two, never a turn
