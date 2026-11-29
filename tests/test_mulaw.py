"""mu-law must decode to the standard G.711 values and survive a round trip."""

import numpy as np
import pytest

from crossline.audio import mulaw


def _pcm(values) -> bytes:
    return np.array(values, dtype="<i2").tobytes()


def _samples(pcm: bytes) -> np.ndarray:
    return np.frombuffer(pcm, dtype="<i2")


@pytest.mark.parametrize(
    ("code", "expected"),
    [(0xFF, 0), (0x7F, 0), (0x00, -32124), (0x80, 32124), (0xFE, 8), (0x7E, -8)],
)
def test_decode_matches_g711_reference_values(code, expected):
    assert _samples(mulaw.decode(bytes([code])))[0] == expected


def test_silence_encodes_to_0xff():
    assert mulaw.encode(_pcm([0])) == b"\xff"


def test_every_code_except_negative_zero_survives_decode_then_encode():
    codes = bytes(c for c in range(256) if c != 0x7F)  # 0x7F is "-0", which decodes to 0
    assert mulaw.encode(mulaw.decode(codes)) == codes


def test_pcm_round_trip_error_stays_within_one_quantisation_step():
    rng = np.random.default_rng(1)
    original = rng.integers(-32000, 32000, size=5000, dtype=np.int16)
    restored = _samples(mulaw.decode(mulaw.encode(original.astype("<i2").tobytes())))
    error = np.abs(original.astype(np.int32) - restored.astype(np.int32))
    # mu-law steps grow with loudness: at most 1/16 of the value plus a small floor.
    assert np.all(error <= np.abs(original.astype(np.int32)) // 16 + 16)


def test_loud_samples_are_clipped_not_wrapped():
    loud = _samples(mulaw.decode(mulaw.encode(_pcm([32767, -32768]))))
    assert loud[0] > 30000 and loud[1] < -30000


def test_odd_length_pcm_is_rejected():
    with pytest.raises(ValueError):
        mulaw.encode(b"\x00\x01\x02")


def test_one_byte_per_sample():
    assert len(mulaw.encode(_pcm(range(160)))) == 160  # 20 ms of 8 kHz audio


def test_matches_audioop_reference_for_every_code_and_every_sample_value():
    audioop = pytest.importorskip("audioop")  # audioop-lts on Python 3.13+
    codes = bytes(range(256))
    assert mulaw.decode(codes) == audioop.ulaw2lin(codes, 2)
    every_value = np.arange(-32768, 32768, dtype=np.int32).astype("<i2").tobytes()
    assert mulaw.encode(every_value) == audioop.lin2ulaw(every_value, 2)
