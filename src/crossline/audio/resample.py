"""Streaming resampler for 16-bit mono PCM that keeps its state between chunks.

Phone audio arrives in small chunks (often 20 ms at 8 kHz) and speech models
want 16 kHz or 24 kHz. Resampling each chunk with a fresh state drops samples
and restarts the filter at every boundary; resampling as one continuous stream
does not. This class keeps the filter state (via soxr) and also carries a lone
trailing byte into the next chunk, so odd-sized chunks never lose data.
"""

import numpy as np
import soxr


class StreamingResampler:
    def __init__(self, in_rate: int, out_rate: int, quality: str = "HQ") -> None:
        if in_rate <= 0 or out_rate <= 0:
            raise ValueError("sample rates must be positive")
        self.in_rate = in_rate
        self.out_rate = out_rate
        self._quality = quality
        self._carry = b""
        self._stream = self._new_stream()

    def _new_stream(self):
        if self.in_rate == self.out_rate:
            return None
        return soxr.ResampleStream(
            self.in_rate, self.out_rate, 1, dtype="int16", quality=self._quality
        )

    def process(self, pcm16: bytes) -> bytes:
        """Resample one chunk of little-endian 16-bit PCM; returns what's ready so far."""
        data = self._carry + pcm16
        usable = len(data) - (len(data) % 2)
        self._carry = data[usable:]
        if self._stream is None:
            return data[:usable]
        samples = np.frombuffer(data[:usable], dtype="<i2")
        return self._stream.resample_chunk(samples).astype("<i2").tobytes()

    def flush(self) -> bytes:
        """Return the audio still held inside the filter. Call once at the end of a stream."""
        self._carry = b""
        if self._stream is None:
            return b""
        tail = self._stream.resample_chunk(np.zeros(0, dtype=np.int16), last=True)
        return tail.astype("<i2").tobytes()

    def reset(self) -> None:
        """Start a new, unrelated stream (for example after a provider reconnect)."""
        self._carry = b""
        self._stream = self._new_stream()
