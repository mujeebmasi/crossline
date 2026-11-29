"""Helpers to fake a Twilio caller in tests: speech-like audio as Twilio messages."""

import base64
import json

import numpy as np

from crossline.audio import mulaw

RATE = 8000
_rng = np.random.default_rng(21)


def silence(ms: float, amplitude: float = 0.0005) -> bytes:
    n = int(RATE * ms / 1000)
    return (amplitude * _rng.standard_normal(n) * 32767).astype("<i2").tobytes()


def speech(ms: float, amplitude: float = 0.25) -> bytes:
    """Syllable-like bursts with short gaps, ending on a syllable."""
    t = np.arange(int(RATE * ms / 1000)) / RATE
    wave = amplitude * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    gap = ((t * 1000) % 300 >= 260) & ((t * 1000) < ms - 60)
    wave[gap] *= 0.02
    return (wave * 32767).astype("<i2").tobytes()


def start_message(stream_sid: str = "MZtest", call_sid: str = "CAtest") -> str:
    return json.dumps(
        {
            "event": "start",
            "streamSid": stream_sid,
            "start": {"streamSid": stream_sid, "callSid": call_sid, "customParameters": {}},
        }
    )


def media_messages(pcm8k: bytes) -> list[str]:
    """Split 8 kHz PCM into 20 ms Twilio media messages."""
    audio = mulaw.encode(pcm8k)
    return [
        json.dumps(
            {
                "event": "media",
                "media": {
                    "track": "inbound",
                    "timestamp": str(i // 8),
                    "payload": base64.b64encode(audio[i : i + 160]).decode(),
                },
            }
        )
        for i in range(0, len(audio), 160)
    ]
