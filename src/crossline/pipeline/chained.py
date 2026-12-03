"""Chained translation: speech-to-text -> translate -> text-to-speech.

One utterance in, translated speech out, with the time each stage took.
"""

import asyncio
import time
from collections import deque
from dataclasses import dataclass

from crossline.providers.base import Speech, SpeechToText, TextToSpeech, Transcript, Translator


@dataclass(frozen=True)
class Timings:
    stt_ms: float
    translate_ms: float
    tts_ms: float

    @property
    def total_ms(self) -> float:
        return self.stt_ms + self.translate_ms + self.tts_ms


@dataclass(frozen=True)
class TurnResult:
    source_text: str
    translated_text: str
    speech: Speech | None  # None when nothing was worth translating
    timings: Timings
    detected: str | None = None  # the language the speaker used, if speech-to-text said
    cached: bool = False  # the translation came from the phrase cache


def _ms_since(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


class ChainedPipeline:
    """Translates one direction of a call (for example Telugu caller -> English agent)."""

    def __init__(
        self,
        stt: SpeechToText,
        translator: Translator,
        tts: TextToSpeech,
        source: str,
        target: str,
        context_turns: int = 3,
        stt_language: str | None = None,
    ) -> None:
        self.stt, self.translator, self.tts = stt, translator, tts
        self.source, self.target = source, target
        # What speech-to-text listens for: "auto" detects it (callers mix Telugu,
        # Hindi and Urdu). Defaults to the source language.
        self.stt_language = stt_language or source
        # The last few translations give the translator context ("he", "that order").
        self._context: deque[str] = deque(maxlen=context_turns)

    async def warm(self) -> None:
        """Warm every provider's connection at once (they may be used together)."""
        await asyncio.gather(self.stt.warm(), self.translator.warm(), self.tts.warm())

    async def translate_turn(self, pcm16: bytes, sample_rate: int) -> TurnResult:
        """Understand the turn, then make the whole translated clip."""
        return await self.speak(await self.understand(pcm16, sample_rate))

    async def speak(self, result: TurnResult) -> TurnResult:
        """Make the whole voice for an understood turn."""
        if not result.translated_text:
            return result
        start = time.perf_counter()
        speech = await self.tts.synthesize(result.translated_text, self.target)
        timings = Timings(result.timings.stt_ms, result.timings.translate_ms, _ms_since(start))
        return TurnResult(
            result.source_text, result.translated_text, speech, timings, result.detected
        )

    async def understand(self, pcm16: bytes, sample_rate: int, remember: bool = True) -> TurnResult:
        """Speech-to-text and translation only (speech is None): the caller makes the
        voice, for example by streaming it. `remember=False` keeps the translation out
        of the context (an early start that may be thrown away); call `remember` if
        it's used."""
        transcript, stt_ms = await self.transcribe(pcm16, sample_rate)
        return await self.finish(
            transcript.text, transcript.language, stt_ms, transcript.detected, remember
        )

    async def transcribe(self, pcm16: bytes, sample_rate: int) -> tuple[Transcript, float]:
        """Speech-to-text alone, and how long it took (ms)."""
        start = time.perf_counter()
        transcript = await self.stt.transcribe(pcm16, sample_rate, self.stt_language)
        return transcript, _ms_since(start)

    async def finish(
        self,
        text: str,
        heard: str | None,
        stt_ms: float = 0.0,
        detected: str | None = None,
        remember: bool = True,
    ) -> TurnResult:
        """Translate text that speech-to-text heard (in language `heard`)."""
        text = text.strip()
        if not text:
            # Breathing or background noise: translating it would invent a sentence.
            return TurnResult("", "", None, Timings(stt_ms, 0.0, 0.0), detected)

        cached = False
        if heard == self.target:
            # The speech-to-text step already produced the target language
            # (for example Saaras translate mode), so skip a whole round trip.
            translated, translate_ms = text, 0.0
        else:
            start = time.perf_counter()
            source = heard if heard and heard != "auto" else self.source  # what was said
            has = getattr(self.translator, "has", None)
            cached = bool(has and has(text, source, self.target))
            translated = await self.translator.translate(
                text, source, self.target, context=list(self._context)
            )
            translate_ms = _ms_since(start)

        if remember:
            self.remember(translated)
        return TurnResult(
            text, translated, None, Timings(stt_ms, translate_ms, 0.0), detected, cached
        )

    def remember(self, translated: str) -> None:
        """Add a used translation to the context for the next turns."""
        if translated:
            self._context.append(translated)
