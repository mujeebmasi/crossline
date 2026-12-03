"""Stock phrases skip translation and voice: a support agent says "How can I help
you?" and "Thank you." on every call, so their Telugu (text and audio) is made
once and reused (senior review: "cache your top opening phrases")."""

import pytest

from crossline.pipeline.chained import ChainedPipeline
from crossline.providers.base import ProviderError, Speech, TextToSpeech, Translator
from crossline.providers.cache import CachedTextToSpeech, CachedTranslator, PhraseCache
from crossline.providers.fake import FakeSpeechToText


class CountingTranslator(Translator):
    def __init__(self, fail: bool = False) -> None:
        self.calls, self.fail = 0, fail

    async def translate(self, text, source, target, context=None) -> str:
        self.calls += 1
        if self.fail:
            raise ProviderError("fake", "down", 503)
        return f"<{target}:{text}>"


class CountingVoice(TextToSpeech):
    def __init__(self) -> None:
        self.calls = 0

    async def synthesize(self, text, language) -> Speech:
        self.calls += 1
        return Speech(pcm16=b"\x01\x00" * 160, sample_rate=8000)

    async def stream(self, text, language):
        self.calls += 1
        for piece in (b"\x7f" * 160, b"\x7e" * 160):
            yield piece


async def collect(tts, text="నమస్కారం", language="te") -> bytes:
    return b"".join([piece async for piece in tts.stream(text, language)])


async def test_a_phrase_said_again_is_not_translated_again():
    cache, inner = PhraseCache(), CountingTranslator()
    translator = CachedTranslator(inner, cache)
    first = await translator.translate("Thank you.", "en", "te")
    again = await translator.translate("thank  you", "en", "te")  # case, spaces, full stop
    assert first == again and inner.calls == 1


async def test_a_question_and_a_statement_are_different_phrases():
    cache, inner = PhraseCache(), CountingTranslator()
    translator = CachedTranslator(inner, cache)
    await translator.translate("You paid.", "en", "te")
    await translator.translate("You paid?", "en", "te")
    assert inner.calls == 2


async def test_each_language_has_its_own_translation():
    cache, inner = PhraseCache(), CountingTranslator()
    translator = CachedTranslator(inner, cache)
    await translator.translate("Thank you.", "en", "te")
    assert await translator.translate("Thank you.", "en", "hi") == "<hi:Thank you.>"


async def test_failures_are_not_remembered():
    cache = PhraseCache()
    with pytest.raises(ProviderError):
        await CachedTranslator(CountingTranslator(fail=True), cache).translate("Hi.", "en", "te")
    inner = CountingTranslator()
    assert await CachedTranslator(inner, cache).translate("Hi.", "en", "te") == "<te:Hi.>"


async def test_a_voice_made_once_is_replayed_without_asking_again():
    cache, inner = PhraseCache(), CountingVoice()
    tts = CachedTextToSpeech(inner, cache)
    first, again = await collect(tts), await collect(tts)
    assert first == again and inner.calls == 1


async def test_a_voice_cut_off_midway_is_not_kept():
    cache, inner = PhraseCache(), CountingVoice()
    tts = CachedTextToSpeech(inner, cache)
    pieces = tts.stream("నమస్కారం", "te")
    await pieces.__anext__()
    await pieces.aclose()  # the listener interrupted
    await collect(tts)
    assert inner.calls == 2


async def test_the_cache_keeps_only_the_most_recent_phrases():
    cache, inner = PhraseCache(size=2), CountingTranslator()
    translator = CachedTranslator(inner, cache)
    for text in ("One.", "Two.", "Three.", "One."):
        await translator.translate(text, "en", "te")
    assert inner.calls == 4  # "One." was pushed out by "Three."


async def test_common_phrases_are_made_ahead_once_per_language():
    cache = PhraseCache()
    translator, voice = CountingTranslator(), CountingVoice()
    pipeline = ChainedPipeline(
        FakeSpeechToText(),
        CachedTranslator(translator, cache),
        CachedTextToSpeech(voice, cache),
        "en",
        "te",
    )
    await cache.prepare(pipeline, ["How can I help you?", "Thank you."])
    await cache.prepare(pipeline, ["How can I help you?", "Thank you."])
    assert (translator.calls, voice.calls) == (2, 2)
    assert await pipeline.translator.translate("How can I help you?", "en", "te")
    assert translator.calls == 2  # a cached phrase costs nothing


async def test_contractions_are_the_same_phrase():
    # Robot call: Saaras wrote "You are welcome." for a cached "You're welcome."
    cache, inner = PhraseCache(), CountingTranslator()
    translator = CachedTranslator(inner, cache)
    await translator.translate("You're welcome.", "en", "te")
    await translator.translate("You are welcome.", "en", "te")
    await translator.translate("I'm checking it.", "en", "te")
    await translator.translate("I am checking it", "en", "te")
    assert inner.calls == 2


# Approved openings (senior review): free-form greetings miss the cache, so agents
# pick one of a few fixed openings, made ahead. Speech-to-text spells them a little
# differently ("Mujib from Quick Card"), so long ones match when close enough.
OPENING = "Hello, this is Mujeeb from QuickKart support."


async def opening_translator():
    cache, inner = PhraseCache(), CountingTranslator()
    translator = CachedTranslator(inner, cache, anchors=[OPENING, "How can I help you?"])
    await translator.translate(OPENING, "en", "te")
    await translator.translate("How can I help you?", "en", "te")
    return translator, inner


async def test_an_approved_opening_matches_when_only_ordinary_words_differ():
    cache, inner = PhraseCache(), CountingTranslator()
    opening = "Hello, thank you for calling QuickKart customer support."
    translator = CachedTranslator(inner, cache, anchors=[opening])
    await translator.translate(opening, "en", "te")
    heard = "Hello, thanks for calling QuickKart customer support."
    assert translator.has(heard, "en", "te")
    assert await translator.translate(heard, "en", "te") == f"<te:{opening}>"
    assert inner.calls == 1


@pytest.mark.parametrize(
    "heard",
    [
        "Hello, this is Mujeeb from QuickCard support.",  # another company in the ear
        "Hello, this is Mujib from Quick Card support.",  # names differ: not served
        "Hello, this is Mujeeb from QuickKart support 2.",  # a number
        "Hello, this is Mujeeb from QuickKart support, ₹50.",  # money
    ],
)
async def test_a_difference_in_a_name_number_or_money_is_never_served_from_cache(heard):
    # Senior review: "QuickKart" and "QuickCard" clear any healthy similarity
    # threshold and put the wrong company in the caller's ear.
    translator, inner = await opening_translator()
    assert not translator.has(heard, "en", "te")
    await translator.translate(heard, "en", "te")
    assert inner.calls == 3


async def test_a_short_phrase_never_matches_loosely():
    translator, inner = await opening_translator()
    await translator.translate("Who can help you?", "en", "te")  # 0.89 alike, other meaning
    assert inner.calls == 3


async def test_a_question_never_matches_a_statement():
    translator, inner = await opening_translator()
    await translator.translate("Hello, is this Mujeeb from QuickKart support?", "en", "te")
    assert inner.calls == 3


async def test_a_different_sentence_is_translated_for_itself():
    translator, inner = await opening_translator()
    await translator.translate("Hello, this is Mujeeb from the billing team.", "en", "te")
    assert inner.calls == 3
