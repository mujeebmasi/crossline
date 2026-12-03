"""Stock phrases skip translation and voice.

A support agent says "How can I help you?" and "Thank you." on every call. Their
translation and their voice are made once, kept in memory (most recent first),
and reused: no Sarvam request, no ~0.65 s translation, no ~0.35 s wait for the
voice. Common opening phrases are made ahead when a call connects (senior
review: "cache your top opening phrases").
"""

import logging
import re
from collections import OrderedDict
from collections.abc import AsyncIterator
from difflib import SequenceMatcher

from crossline.clauses import differs_in_sensitive
from crossline.providers.base import ProviderError, Speech, TextToSpeech, Translator

log = logging.getLogger("crossline.cache")

# What agents say most, in the order they usually say it.
COMMON_AGENT_PHRASES = [
    "How can I help you?",
    "Sorry about that.",
    "Can you tell me your order number?",
    "Thank you.",
    "Okay.",
    "Yes.",
    "Let me check.",
    "Please wait a moment.",
    "I understand.",
    "Is there anything else I can help you with?",
    "You're welcome.",
    "Have a nice day.",
]


_CONTRACTIONS = {
    "you're": "you are", "we're": "we are", "they're": "they are", "i'm": "i am",
    "it's": "it is", "that's": "that is", "there's": "there is", "what's": "what is",
    "let's": "let us", "i'll": "i will", "we'll": "we will", "you'll": "you will",
    "it'll": "it will", "i've": "i have", "we've": "we have", "you've": "you have",
    "i'd": "i would", "we'd": "we would", "don't": "do not", "doesn't": "does not",
    "didn't": "did not", "can't": "cannot", "won't": "will not", "isn't": "is not",
    "aren't": "are not", "wasn't": "was not", "haven't": "have not",
}  # fmt: skip


def phrase_key(text: str) -> str:
    """The same phrase however it was transcribed: case, spaces, full stops and
    contractions ("you're" / "you are") don't matter; a question mark does ("You
    paid?" isn't "You paid.")."""
    text = text.casefold().replace("’", "'")
    text = re.sub(r"[\w']+", lambda m: _CONTRACTIONS.get(m.group(), m.group()), text)
    return re.sub(r"[^\w?]+", " ", text).strip()


class PhraseCache:
    """Translations and voices, shared by every call on this server."""

    def __init__(self, size: int = 500) -> None:
        self.size = size
        self._items: OrderedDict[tuple, object] = OrderedDict()

    def get(self, key: tuple):
        if key in self._items:
            self._items.move_to_end(key)
            return self._items[key]
        return None

    def put(self, key: tuple, value) -> None:
        self._items[key] = value
        self._items.move_to_end(key)
        while len(self._items) > self.size:
            self._items.popitem(last=False)

    async def prepare(self, pipeline, phrases: list[str]) -> None:
        """Translate and voice `phrases` into the pipeline's language ahead of time
        (cached ones cost nothing). Failures only mean those phrases aren't ready."""
        for text in phrases:
            try:
                translated = await pipeline.translator.translate(
                    text, pipeline.source, pipeline.target
                )
                async for _ in pipeline.tts.stream(translated, pipeline.target):
                    pass
            except ProviderError as exc:
                log.warning("couldn't prepare %r: %s", text, exc)
                return


# Loose matching is only for long approved sentences: short ones that look alike can
# mean something else ("Who can help you?" is 0.89 like "How can I help you?").
LOOSE_MIN_WORDS = 6
LOOSE_MIN_RATIO = 0.85  # "Mujib from Quick Card support" vs "Mujeeb from QuickKart": 0.91


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.?!])\s+", text.strip()) if s.strip()]


class CachedTranslator(Translator):
    def __init__(self, inner: Translator, cache: PhraseCache, anchors: list[str] = ()) -> None:
        """`anchors`: approved sentences (e.g. openings) that match loosely, since
        speech-to-text spells names its own way."""
        self.inner, self.cache = inner, cache
        self.anchors = list(anchors)

    async def warm(self) -> None:
        await self.inner.warm()

    def _key(self, text: str, source: str, target: str) -> tuple:
        """The cache key for `text`: its own, or a close approved sentence's."""
        key = ("translation", source, target, phrase_key(text))
        if self.cache.get(key) is not None:
            return key
        heard = phrase_key(text)
        best, best_ratio = key, LOOSE_MIN_RATIO
        for anchor in self.anchors:
            near = phrase_key(anchor)
            words = len(near.split())
            if words < LOOSE_MIN_WORDS or near.endswith("?") != heard.endswith("?"):
                continue
            if abs(words - len(heard.split())) > 2:
                continue
            candidate = ("translation", source, target, near)
            ratio = SequenceMatcher(None, near, heard).ratio()
            if ratio < best_ratio or self.cache.get(candidate) is None:
                continue
            if differs_in_sensitive(anchor, text):
                continue  # a name, number, money or date differs: never guess those
            best, best_ratio = candidate, ratio
        return best

    def has(self, text: str, source: str, target: str) -> bool:
        return self.cache.get(self._key(text, source, target)) is not None

    async def translate(self, text, source, target, context=None) -> str:
        key = self._key(text, source, target)
        cached = self.cache.get(key)
        if cached is not None:
            return cached
        translated = await self.inner.translate(text, source, target, context)
        self.cache.put(key, translated)
        return translated


class CachedTextToSpeech(TextToSpeech):
    def __init__(self, inner: TextToSpeech, cache: PhraseCache) -> None:
        self.inner, self.cache = inner, cache
        self.name = getattr(inner, "name", type(inner).__name__)

    async def warm(self) -> None:
        await self.inner.warm()

    def has(self, text: str, language: str, streamed: bool = True) -> bool:
        kind = "voice" if streamed else "speech"
        return self.cache.get((kind, self.name, language, text)) is not None

    async def synthesize(self, text: str, language: str) -> Speech:
        key = ("speech", self.name, language, text)
        cached = self.cache.get(key)
        if cached is None:
            cached = await self.inner.synthesize(text, language)
            self.cache.put(key, cached)
        return cached

    async def stream(self, text: str, language: str) -> AsyncIterator[bytes]:
        key = ("voice", self.name, language, text)
        cached = self.cache.get(key)
        if cached is not None:
            yield cached
            return
        pieces = []
        async for piece in self.inner.stream(text, language):
            pieces.append(piece)
            yield piece
        self.cache.put(key, b"".join(pieces))  # only a voice heard to the end is kept
