"""G.711 mu-law <-> 16-bit PCM, in numpy.

Phone providers such as Twilio send 8 kHz mu-law audio: one byte per sample,
a compressed curve that keeps quiet sounds precise. Speech-to-text and
text-to-speech services want 16-bit linear PCM. Python's `audioop` used to do
this, but it was removed in Python 3.13, so this module does it with numpy.
"""

import numpy as np

_BIAS = 0x84  # 132: added before encoding so every value has a leading 1 bit
_CLIP14 = 8159  # largest 14-bit magnitude that still fits after adding the bias


def _build_decode_table() -> np.ndarray:
    codes = np.arange(256, dtype=np.int32)
    u = ~codes & 0xFF
    sign = u & 0x80
    exponent = (u >> 4) & 0x07
    mantissa = u & 0x0F
    magnitude = (((mantissa << 3) + _BIAS) << exponent) - _BIAS
    return np.where(sign != 0, -magnitude, magnitude).astype(np.int16)


_DECODE_TABLE = _build_decode_table()


def decode(mulaw: bytes) -> bytes:
    """Decode mu-law bytes to little-endian 16-bit PCM bytes."""
    codes = np.frombuffer(mulaw, dtype=np.uint8)
    return _DECODE_TABLE[codes].astype("<i2").tobytes()


def encode(pcm16: bytes) -> bytes:
    """Encode little-endian 16-bit PCM bytes to mu-law bytes.

    Matches the classic reference (CPython's audioop / Sun g711.c) bit for bit:
    it drops to 14 bits *before* taking the magnitude. Shifting a negative
    number rounds towards minus infinity, so negative samples near a step
    boundary land one code differently than "abs() first" would.
    """
    if len(pcm16) % 2:
        raise ValueError("16-bit PCM must have an even number of bytes")
    samples14 = np.frombuffer(pcm16, dtype="<i2").astype(np.int32) >> 2
    mask = np.where(samples14 < 0, 0x7F, 0xFF)
    magnitude = np.minimum(np.abs(samples14), _CLIP14) + (_BIAS >> 2)
    # Segment = position of the highest set bit, counting bit 5 as segment 0.
    segment = np.floor(np.log2(magnitude)).astype(np.int32) - 5
    mantissa = (magnitude >> (np.minimum(segment, 7) + 1)) & 0x0F
    codes = np.where(segment >= 8, 0x7F, (segment << 4) | mantissa) ^ mask
    return codes.astype(np.uint8).tobytes()
