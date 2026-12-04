"""A short "one moment" said to the caller when they finish speaking.

Senior review (after call 17): about 5 s of every wait is people (the agent hearing
the English, thinking, answering), so the wait can't get much shorter; it can stop
being dead air. The caller hears a cached "one moment" in their language once per
turn, right after they stop. It is never longer than `max_s` (so it can't run into
real audio), never played over a reply already on its way, and it stops the moment
the caller speaks again (see PhoneLeg.play(soft=True)).

Each clip is made once (Sarvam TTS) and kept for every later call.
"""

import asyncio
import logging

from crossline.messages import Messages
from crossline.providers.base import ProviderError, Speech, TextToSpeech

log = logging.getLogger("crossline.acknowledge")


class Acknowledgement:
    def __init__(self, messages: Messages, max_s: float = 1.5) -> None:
        self.messages, self.max_s = messages, max_s
        # (text, language) -> the clip being made or made (None: too long to play).
        # One task per clip, so a clip asked for twice at once is made once.
        self._clips: dict[tuple[str, str], asyncio.Task] = {}

    async def clip(self, tts: TextToSpeech, language: str) -> Speech | None:
        """The clip in `language`, made on first use; None if it can't be played."""
        text = await self.messages.get(language)
        key = (text, language)
        if key not in self._clips:
            self._clips[key] = asyncio.create_task(self._make(tts, text, language))
        task = self._clips[key]
        try:
            return await asyncio.shield(task)  # a cancelled caller doesn't cancel the clip
        except ProviderError as exc:
            log.warning("couldn't make the acknowledgement in %s: %s", language, exc)
            if self._clips.get(key) is task:
                del self._clips[key]  # tried again next turn
            return None

    async def _make(self, tts: TextToSpeech, text: str, language: str) -> Speech | None:
        speech = await tts.synthesize(text, language)
        seconds = len(speech.pcm16) / 2 / speech.sample_rate
        if seconds > self.max_s:
            log.warning(
                "acknowledgement %r in %s lasts %.1f s (over %.1f s): not played",
                text,
                language,
                seconds,
                self.max_s,
            )
            return None
        return speech
