"""Hedged requests: when a translation is slower than usual, send it again and use
whichever answer arrives first.

Most Mayura translations take ~0.7-0.8 s, but now and then one stalls for 2-3 s
(seen on real calls 1 and 10). A second copy of the request usually comes back
quickly, so waiting `after_s` and then racing two requests trims those stalls,
at the cost of an occasional duplicate request (a few paise).
"""

import asyncio
import contextlib
import logging

from crossline.providers.base import Translator

log = logging.getLogger("crossline.hedge")


class HedgedTranslator(Translator):
    def __init__(self, inner: Translator, after_s: float = 1.0) -> None:
        self.inner, self.after_s = inner, after_s

    async def warm(self) -> None:
        await self.inner.warm()

    async def translate(self, text, source, target, context=None) -> str:
        def attempt() -> asyncio.Task:
            return asyncio.create_task(self.inner.translate(text, source, target, context))

        first = attempt()
        done, _ = await asyncio.wait({first}, timeout=self.after_s)
        if done:
            return first.result()  # the usual case: on time (or failed fast)
        log.info("translation slower than %.1f s: sending it again", self.after_s)
        pending = {first, attempt()}
        error: BaseException | None = None
        try:
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if task.exception() is None:
                        return task.result()
                    error = task.exception()
            assert error is not None
            raise error
        finally:
            for task in pending:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
