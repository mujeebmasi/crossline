"""Fixed messages (hold, nobody available) in the caller's language: written
ones as they are, the rest translated once and kept."""

from crossline.messages import HOLD_EN, HOLD_WRITTEN, UNAVAILABLE_WRITTEN, Messages
from crossline.providers.base import ProviderError, Translator


class CountingTranslator(Translator):
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.fail = fail

    async def translate(self, text, source, target, context=None) -> str:
        self.calls.append((text, source, target))
        if self.fail:
            raise ProviderError("fake", "down", 503)
        return f"[{target}] {text}"


async def test_a_written_language_is_used_as_is():
    t = CountingTranslator()
    m = Messages(HOLD_EN, HOLD_WRITTEN, t)
    assert await m.get("te") == HOLD_WRITTEN["te"]
    assert await m.get("hi") == HOLD_WRITTEN["hi"]
    assert t.calls == []


async def test_other_languages_are_translated_once_and_kept():
    t = CountingTranslator()
    m = Messages(HOLD_EN, HOLD_WRITTEN, t)
    assert await m.get("ta") == f"[ta] {HOLD_EN}"
    assert await m.get("ta") == f"[ta] {HOLD_EN}"
    assert t.calls == [(HOLD_EN, "en", "ta")]


async def test_english_needs_no_translation():
    t = CountingTranslator()
    assert await Messages(HOLD_EN, HOLD_WRITTEN, t).get("en") == HOLD_EN
    assert t.calls == []


async def test_a_failed_translation_falls_back_to_english_and_is_tried_again_later():
    t = CountingTranslator(fail=True)
    m = Messages(HOLD_EN, HOLD_WRITTEN, t)
    assert await m.get("kn") == HOLD_EN
    t.fail = False
    assert await m.get("kn") == f"[kn] {HOLD_EN}"


async def test_a_fixed_message_is_the_same_in_every_language():
    m = Messages.fixed("దయచేసి వేచి ఉండండి")
    assert await m.get("ta") == "దయచేసి వేచి ఉండండి"


def test_telugu_and_hindi_are_written_out():
    assert set(HOLD_WRITTEN) == {"te", "hi"} == set(UNAVAILABLE_WRITTEN)
