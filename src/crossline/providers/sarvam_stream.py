"""The agent's speech, streamed to Saaras realtime while they talk.

Why: sentences can be translated before the agent finishes (from the partial
text), and each piece's final text arrives ~100 ms after it ends, where a REST
request took ~220 ms (measured 3 Dec on call 14's audio).

One WebSocket per agent call, manual endpointing: our own turn detector says
where speech starts and ends ("speech_start" / "speech_end"); only speech (plus
200 ms before it) is sent, so it costs what REST did. Each piece is one utterance
(utterance_idx 0, 1, 2 ... on one connection). Finished sentences in the partial
text go to `on_clause`; the final text, less what was already said, is what
`transcript` returns. If the stream fails, is late or never connected, REST
transcribes the piece instead: a call never goes quiet.

Protocol: https://docs.sarvam.ai/api-reference/speech-to-text/transcribe/realtime/ws
"""

import asyncio
import base64
import contextlib
import json
import logging
from collections import deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from urllib.parse import urlencode

from crossline.pipeline.partials import PartialClauses
from crossline.turn.detector import NoiseIgnored, SpeechStarted, TurnEnded

log = logging.getLogger("crossline.stream")

REALTIME_URL = "wss://api.sarvam.ai/speech-to-text-realtime/ws"

Connect = Callable[[], Awaitable]  # -> an open WebSocket: send(str), async iteration, close()
Rest = Callable[[bytes, int], Awaitable[str]]  # (pcm16, sample_rate) -> text


def sarvam_realtime(api_key: str, language_code: str, sample_rate: int = 8000) -> Connect:
    """Opens a Saaras realtime session for one speaker (phone audio, 8 kHz)."""
    import websockets  # here: only the server needs it

    query = urlencode(
        {
            "language_code": language_code,
            "model": "saaras:v4",
            "mode": "transcribe",
            "endpointing": "manual",  # our turn detector decides
            "encoding": "linear16",
            "sample_rate": sample_rate,
            "stream_type": "fast",  # partials about twice a second
        }
    )

    async def connect():
        return await websockets.connect(
            f"{REALTIME_URL}?{query}",
            additional_headers={"api-subscription-key": api_key},
            open_timeout=5,
        )

    return connect


@dataclass
class _Utterance:
    future: asyncio.Future
    clauses: PartialClauses = field(default_factory=PartialClauses)
    ended: bool = False


class AgentStream:
    def __init__(
        self,
        connect: Connect,
        rest: Rest,
        final_timeout_s: float = 1.5,
        ping_s: float = 20.0,  # the server closes after 60 s without audio
        pre_roll_frames: int = 10,  # 200 ms of 20 ms frames, so the first syllable is whole
    ) -> None:
        self._connect, self._rest = connect, rest
        self.final_timeout_s, self.ping_s = final_timeout_s, ping_s
        self.on_clause: Callable[[str], Awaitable[None]] | None = None
        self.broken = False
        self._closing = False
        self._ws = None
        self._tasks: list[asyncio.Task] = []
        self._pre_roll: deque[bytes] = deque(maxlen=pre_roll_frames)
        self._utterances: dict[int, _Utterance] = {}
        self._current: _Utterance | None = None
        self._results: dict[int, _Utterance] = {}  # id(TurnEnded) -> its utterance

    async def start(self) -> None:
        try:
            self._ws = await self._connect()
        except Exception as exc:  # noqa: BLE001  (REST takes over)
            log.warning("streaming speech-to-text unavailable, using REST: %s", exc)
            self.broken = True
            return
        self._tasks = [asyncio.create_task(self._read()), asyncio.create_task(self._ping())]

    async def tap(self, pcm8k: bytes, events: list) -> None:
        """Every 20 ms of the speaker's audio, with what the turn detector made of it."""
        if self._current is None and not self.broken:
            if any(isinstance(e, SpeechStarted) for e in events):
                await self._begin()
        if self._current is not None:
            await self._send_audio(pcm8k)
        else:
            self._pre_roll.append(pcm8k)
        for event in events:
            if isinstance(event, (TurnEnded, NoiseIgnored)) and self._current is not None:
                await self._send({"event": "speech_end"})
                self._current.ended = True
                if isinstance(event, TurnEnded):
                    self._results[id(event)] = self._current
                self._current = None

    async def transcript(self, turn: TurnEnded) -> str | None:
        """The piece's text, less sentences already passed on; None if the stream
        never heard this piece (transcribe it some other way)."""
        utterance = self._results.pop(id(turn), None)
        if utterance is None:
            return None
        try:
            text = await asyncio.wait_for(asyncio.shield(utterance.future), self.final_timeout_s)
        except TimeoutError:
            text = None
        if text is None:
            log.warning("streamed text missing or late: transcribing the piece with REST")
            text = await self._rest(turn.pcm16, turn.sample_rate)
        return utterance.clauses.remainder(text)

    async def close(self) -> None:
        self._closing = True  # the server closing the connection now is expected
        for task in self._tasks[1:]:  # the pinger
            task.cancel()
        if self._ws is not None:
            with contextlib.suppress(Exception):
                if not self.broken:
                    await self._ws.send(json.dumps({"event": "end"}))
                await self._ws.close()
        for task in self._tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._break("closed")

    async def _begin(self) -> None:
        index = len(self._utterances)  # the server numbers utterances 0, 1, 2 ...
        self._current = _Utterance(asyncio.get_running_loop().create_future())
        self._utterances[index] = self._current
        await self._send({"event": "speech_start"})
        while self._pre_roll:
            await self._send_audio(self._pre_roll.popleft())

    async def _send_audio(self, pcm8k: bytes) -> None:
        if pcm8k:
            await self._send({"event": "audio_input", "audio": base64.b64encode(pcm8k).decode()})

    async def _send(self, message: dict) -> None:
        if self._ws is None or self.broken:
            return
        try:
            await self._ws.send(json.dumps(message))
        except Exception as exc:  # noqa: BLE001  (REST takes over)
            self._break(f"send failed: {exc}")

    async def _read(self) -> None:
        try:
            async for raw in self._ws:
                message = json.loads(raw)
                event = message.get("event")
                utterance = self._utterances.get(message.get("utterance_idx", -1))
                if event == "transcript.partial" and utterance and not utterance.ended:
                    if self.on_clause is not None:
                        for clause in utterance.clauses.update(message.get("text", "")):
                            await self.on_clause(clause)
                elif event == "transcript.final" and utterance:
                    if not utterance.future.done():
                        utterance.future.set_result(message.get("text", ""))
                elif event == "error":
                    log.warning("streaming speech-to-text error: %s", message)
                    if message.get("is_fatal"):
                        self._break(message.get("code", "error"))
                        return
        except Exception as exc:  # noqa: BLE001  (a dropped connection: REST takes over)
            log.warning("streaming speech-to-text connection lost: %s", exc)
        self._break("connection closed")

    async def _ping(self) -> None:
        while not self.broken:
            await asyncio.sleep(self.ping_s)
            await self._send({"event": "ping"})

    def _break(self, why: str) -> None:
        if not self.broken and not self._closing:
            log.warning("streaming speech-to-text stopped (%s): REST from now on", why)
        self.broken = True
        self._current = None
        for utterance in self._utterances.values():
            if not utterance.future.done():
                utterance.future.set_result(None)  # `transcript` falls back to REST
