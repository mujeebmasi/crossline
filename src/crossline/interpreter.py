"""Translate each finished turn and play the result.

`Interpreter` takes turns from one phone leg, translates them in order, and
plays the speech on an output leg. In the one-phone demo the output leg is the
same as the input leg (you hear your own words translated); in the bridge the
output is the other person's leg.
"""

import asyncio
import logging
import time
from dataclasses import dataclass

from crossline.pipeline.chained import ChainedPipeline, Timings
from crossline.providers.base import ProviderError
from crossline.telephony.leg import PhoneLeg
from crossline.turn.detector import TurnEnded

log = logging.getLogger("crossline.interpreter")


@dataclass(frozen=True)
class TurnRecord:
    source_text: str
    translated_text: str
    timings: Timings
    turn_to_first_audio_ms: float  # turn detected -> first translated audio sent


class Interpreter:
    def __init__(self, pipeline: ChainedPipeline, output: PhoneLeg) -> None:
        self.pipeline, self.output = pipeline, output
        self.records: list[TurnRecord] = []
        self.errors: list[str] = []
        self._queue: asyncio.Queue[tuple[TurnEnded, float]] = asyncio.Queue()
        self._worker = asyncio.create_task(self._run())

    async def on_turn(self, turn: TurnEnded) -> None:
        await self._queue.put((turn, time.perf_counter()))

    async def _run(self) -> None:
        while True:
            turn, detected_at = await self._queue.get()
            try:
                await self._translate(turn, detected_at)
            except ProviderError as exc:
                log.warning("translation failed: %s", exc)
                self.errors.append(str(exc))
            finally:
                self._queue.task_done()

    async def _translate(self, turn: TurnEnded, detected_at: float) -> None:
        result = await self.pipeline.translate_turn(turn.pcm16, turn.sample_rate)
        if result.speech is None:
            return  # no words were heard
        first_audio_ms = round((time.perf_counter() - detected_at) * 1000, 1)
        await self.output.play(result.speech.pcm16, result.speech.sample_rate)
        record = TurnRecord(
            result.source_text, result.translated_text, result.timings, first_audio_ms
        )
        self.records.append(record)
        log.info(
            "turn: %r -> %r | stt %.0f ms, translate %.0f ms, tts %.0f ms | first audio %.0f ms",
            record.source_text,
            record.translated_text,
            record.timings.stt_ms,
            record.timings.translate_ms,
            record.timings.tts_ms,
            first_audio_ms,
        )

    async def drain(self) -> None:
        """Wait until every queued turn has been translated and played."""
        await self._queue.join()

    async def close(self) -> None:
        self._worker.cancel()
