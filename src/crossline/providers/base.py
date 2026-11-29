"""What every provider must do. The pipeline only talks to these interfaces,
so a provider can be swapped by changing a setting (hub-and-spoke)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


class ProviderError(Exception):
    """A provider call failed. `status` is the HTTP status when there is one."""

    def __init__(self, provider: str, message: str, status: int | None = None) -> None:
        self.provider, self.status = provider, status
        super().__init__(f"{provider}: {message}" + (f" (HTTP {status})" if status else ""))


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str


@dataclass(frozen=True)
class Speech:
    pcm16: bytes  # little-endian 16-bit mono
    sample_rate: int


class SpeechToText(ABC):
    name: str

    @abstractmethod
    async def transcribe(self, pcm16: bytes, sample_rate: int, language: str) -> Transcript:
        """Turn one utterance of 16-bit mono audio into text."""


class Translator(ABC):
    name: str

    @abstractmethod
    async def translate(
        self, text: str, source: str, target: str, context: list[str] | None = None
    ) -> str:
        """Translate one utterance. `context` holds the last few translations."""


class TextToSpeech(ABC):
    name: str

    @abstractmethod
    async def synthesize(self, text: str, language: str) -> Speech:
        """Turn text into 16-bit mono speech."""
