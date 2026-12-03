"""Fake providers for tests and offline development: no network, no cost."""

import asyncio

from crossline.providers.base import Speech, SpeechToText, TextToSpeech, Transcript, Translator
from crossline.providers.registry import register


@register("stt", "fake")
class FakeSpeechToText(SpeechToText):
    """Returns a fixed transcript after an optional delay."""

    def __init__(
        self,
        text: str = "naa order inka raaledu",
        delay_s: float = 0.0,
        detected: str | None = None,
    ) -> None:
        self.text, self.delay_s, self.detected = text, delay_s, detected

    async def transcribe(self, pcm16: bytes, sample_rate: int, language: str) -> Transcript:
        await asyncio.sleep(self.delay_s)
        return Transcript(
            text=self.text if pcm16 else "", language=language, detected=self.detected
        )


@register("translator", "fake")
class FakeTranslator(Translator):
    """Looks the text up in a small dictionary; otherwise tags it with the target language."""

    def __init__(self, table: dict[str, str] | None = None, delay_s: float = 0.0) -> None:
        self.table = table or {"naa order inka raaledu": "my order hasn't arrived yet"}
        self.delay_s = delay_s

    async def translate(self, text, source, target, context=None) -> str:
        await asyncio.sleep(self.delay_s)
        return self.table.get(text, f"[{target}] {text}")


@register("tts", "fake")
class FakeTextToSpeech(TextToSpeech):
    """Returns silence whose length grows with the text (10 ms per character)."""

    def __init__(self, sample_rate: int = 16000, delay_s: float = 0.0) -> None:
        self.sample_rate, self.delay_s = sample_rate, delay_s

    async def synthesize(self, text: str, language: str) -> Speech:
        await asyncio.sleep(self.delay_s)
        samples = len(text) * self.sample_rate // 100
        return Speech(pcm16=b"\x00\x00" * samples, sample_rate=self.sample_rate)
