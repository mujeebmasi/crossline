"""Resampling chunk by chunk must match resampling the whole stream at once."""

import numpy as np
import pytest
import soxr

from crossline.audio.resample import StreamingResampler


def _signal(rate: int, seconds: float = 2.0) -> np.ndarray:
    rng = np.random.default_rng(3)
    t = np.arange(int(rate * seconds)) / rate
    x = 7000 * np.sin(2 * np.pi * 300 * t) + 2500 * np.sin(2 * np.pi * 2100 * t)
    return (x + rng.normal(0, 300, len(t))).astype("<i2")


def _stream(resampler: StreamingResampler, pcm: bytes, sizes: list[int]) -> np.ndarray:
    out, i, k = [], 0, 0
    while i < len(pcm):
        n = sizes[k % len(sizes)]
        out.append(resampler.process(pcm[i : i + n]))
        i, k = i + n, k + 1
    out.append(resampler.flush())
    return np.frombuffer(b"".join(out), dtype="<i2")


@pytest.mark.parametrize(("in_rate", "out_rate"), [(8000, 16000), (8000, 24000), (24000, 8000)])
@pytest.mark.parametrize("sizes", [[320], [2], [7, 333, 1, 999], [3201]])
def test_chunked_output_matches_whole_stream(in_rate, out_rate, sizes):
    x = _signal(in_rate)
    whole = soxr.resample(x, in_rate, out_rate, quality="HQ").astype(np.int32)
    chunked = _stream(StreamingResampler(in_rate, out_rate), x.tobytes(), sizes).astype(np.int32)
    assert len(chunked) == len(whole)  # no samples lost at chunk boundaries
    assert np.abs(chunked - whole).max() <= 2  # rounding only


def test_twenty_ms_phone_chunks_keep_every_sample():
    x = _signal(8000, seconds=3.0)  # 150 chunks of 20 ms (320 bytes)
    out = _stream(StreamingResampler(8000, 16000), x.tobytes(), [320])
    assert len(out) == 2 * len(x)


def test_lone_byte_is_carried_into_the_next_chunk():
    x = _signal(8000).tobytes()
    even = _stream(StreamingResampler(8000, 16000), x, [320])
    odd = _stream(StreamingResampler(8000, 16000), x, [321, 319])  # split mid-sample
    assert np.array_equal(even, odd)


def test_same_rate_passes_audio_through_unchanged():
    x = _signal(16000).tobytes()
    assert _stream(StreamingResampler(16000, 16000), x, [321]).tobytes() == x


def test_reset_starts_a_fresh_stream():
    x = _signal(8000).tobytes()
    r = StreamingResampler(8000, 16000)
    first = _stream(r, x, [320])
    r.reset()
    assert np.array_equal(_stream(r, x, [320]), first)


def test_rejects_bad_rates():
    with pytest.raises(ValueError):
        StreamingResampler(0, 16000)
