"""A translation that stalls is sent again, and whichever answer comes first is
used (call 10: one Mayura translation took 3.0 s instead of ~0.8 s)."""

import asyncio
import time

import pytest

from crossline.providers.base import ProviderError, Translator
from crossline.providers.hedge import HedgedTranslator


class Scripted(Translator):
    """Each call waits its own delay, then answers or fails."""

    def __init__(self, steps: list[tuple[float, str | None]]) -> None:
        self.steps, self.calls = list(steps), 0

    async def translate(self, text, source, target, context=None) -> str:
        delay, answer = self.steps[self.calls]
        self.calls += 1
        await asyncio.sleep(delay)
        if answer is None:
            raise ProviderError("fake", "down", 503)
        return answer


async def test_a_fast_answer_is_used_and_nothing_is_sent_twice():
    inner = Scripted([(0.01, "fast")])
    assert await HedgedTranslator(inner, after_s=0.2).translate("x", "en", "te") == "fast"
    assert inner.calls == 1


async def test_a_stalled_translation_is_sent_again_and_the_quicker_one_wins():
    inner = Scripted([(3.0, "slow"), (0.05, "second")])
    start = time.perf_counter()
    assert await HedgedTranslator(inner, after_s=0.2).translate("x", "en", "te") == "second"
    assert time.perf_counter() - start < 0.6
    assert inner.calls == 2


async def test_if_the_first_comes_back_while_the_second_is_running_it_still_counts():
    inner = Scripted([(0.3, "first"), (2.0, "second")])
    assert await HedgedTranslator(inner, after_s=0.2).translate("x", "en", "te") == "first"


async def test_a_slow_failure_is_rescued_by_the_second_request():
    inner = Scripted([(0.4, None), (0.3, "rescued")])
    assert await HedgedTranslator(inner, after_s=0.2).translate("x", "en", "te") == "rescued"


async def test_when_both_fail_the_error_is_raised():
    inner = Scripted([(0.3, None), (0.1, None)])
    with pytest.raises(ProviderError):
        await HedgedTranslator(inner, after_s=0.2).translate("x", "en", "te")


async def test_a_quick_failure_is_raised_at_once_without_a_second_request():
    inner = Scripted([(0.01, None)])
    with pytest.raises(ProviderError):
        await HedgedTranslator(inner, after_s=0.2).translate("x", "en", "te")
    assert inner.calls == 1
