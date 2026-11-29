"""Wrap raw 16-bit mono PCM in a WAV file, and read it back.

Speech APIs usually take and return WAV files; inside the pipeline we keep raw
PCM plus its sample rate.
"""

import io
import wave


def pcm16_to_wav(pcm16: bytes, sample_rate: int) -> bytes:
    if len(pcm16) % 2:
        raise ValueError("16-bit PCM must have an even number of bytes")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(pcm16)
    return buffer.getvalue()


def wav_to_pcm16(wav_bytes: bytes) -> tuple[bytes, int]:
    """Return (pcm16, sample_rate). Only 16-bit mono WAV is accepted."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
        if wav.getsampwidth() != 2 or wav.getnchannels() != 1:
            raise ValueError(
                f"expected 16-bit mono WAV, got {wav.getsampwidth() * 8}-bit "
                f"{wav.getnchannels()}-channel"
            )
        return wav.readframes(wav.getnframes()), wav.getframerate()
