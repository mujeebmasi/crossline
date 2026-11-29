"""PCM survives a trip through a WAV file; unsupported WAVs are rejected."""

import io
import wave

import pytest

from crossline.audio.wav import pcm16_to_wav, wav_to_pcm16


def test_round_trip_keeps_samples_and_rate():
    pcm = bytes(range(256)) * 10
    assert wav_to_pcm16(pcm16_to_wav(pcm, 16000)) == (pcm, 16000)


def test_odd_length_pcm_is_rejected():
    with pytest.raises(ValueError):
        pcm16_to_wav(b"\x00\x01\x02", 16000)


def test_stereo_wav_is_rejected():
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00" * 400)
    with pytest.raises(ValueError, match="2-channel"):
        wav_to_pcm16(buffer.getvalue())
