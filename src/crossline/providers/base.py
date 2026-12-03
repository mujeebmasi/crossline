"""What every provider must do. The pipeline only talks to these interfaces,
so a provider can be swapped by changing a setting (hub-and-spoke)."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


class ProviderError(Exception):
    """A provider call failed. `status` is the HTTP status when there is one."""

    def __init__(self, provider: str, message: str, status: int | None = None) -> None:
        self.provider, self.status = provider, status
        super().__init__(f"{provider}: {message}" + (f" (HTTP {status})" if status else ""))


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str  # the language of `text`
    detected: str | None = None  # the language that was spoken, if the provider said


@dataclass(frozen=True)
class Speech:
    pcm16: bytes  # little-endian 16-bit mono
    sample_rate: int


class SpeechToText(ABC):
    name: str

    async def warm(self) -> None:  # noqa: B027  (optional hook)
        """Open a connection ahead of time, so the next real request is quicker."""

    @abstractmethod
    async def transcribe(self, pcm16: bytes, sample_rate: int, language: str) -> Transcript:
        """Turn one utterance of 16-bit mono audio into text."""


class Translator(ABC):
    name: str

    async def warm(self) -> None:  # noqa: B027  (optional hook)
        """Open a connection ahead of time, so the next real request is quicker."""

    @abstractmethod
    async def translate(
        self, text: str, source: str, target: str, context: list[str] | None = None
    ) -> str:
        """Translate one utterance. `context` holds the last few translations."""


PHONE_RATE = 8000  # telephone audio: 8 kHz mu-law


class TextToSpeech(ABC):
    name: str

    async def warm(self) -> None:  # noqa: B027  (optional hook)
        """Open a connection ahead of time, so the next real request is quicker."""

    @abstractmethod
    async def synthesize(self, text: str, language: str) -> Speech:
        """Turn text into 16-bit mono speech."""

    async def stream(self, text: str, language: str) -> AsyncIterator[bytes]:
        """Speech as 8 kHz mu-law pieces, ready for the phone, as soon as they exist.

        Default: the whole clip as one piece. Providers that can stream override it.
        """
        from crossline.audio import mulaw  # here, to keep this module dependency-free
        from crossline.audio.resample import StreamingResampler

        speech = await self.synthesize(text, language)
        resampler = StreamingResampler(speech.sample_rate, PHONE_RATE)
        yield mulaw.encode(resampler.process(speech.pcm16) + resampler.flush())
