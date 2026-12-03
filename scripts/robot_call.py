"""Robot two-person call: test the two-way bridge alone, with real providers, no phones.

Two robot "phones" (a caller (Telugu, Hindi or Tamil) and an English agent) talk to Crossline over
the same WebSocket protocol Twilio uses, in real time: 20 ms frames, quiet line
noise between sentences, and marks sent back when the audio would have finished
playing. The robots' sentences are spoken once by Sarvam TTS and cached.

Measured from the outside: the gap from the end of each sentence to the first
translated sound on the other phone. What each robot heard is saved as a WAV.

What it doesn't cover: the phone network itself (a real call adds roughly
0.1-0.3 s), echo, and human pauses. Twilio is faked; nothing is dialled.
Costs Sarvam only: about Rs 0.5 per sentence, plus the robots' voices the first time.

Run from the repo root:  uv run python scripts/robot_call.py
The agent's replies clause by clause: add --clauses; streamed speech-to-text:
--streaming. Pauses as short as a person's (250 ms, not the robot voice's 500+
ms): add --fluent. A caller who talks 0.6 s into each reply: --talk-over. It runs with
render.yaml's settings (the server's), not the laptop's .env.
Free check of the robots themselves (fake providers, tones instead of voices):
                         uv run python scripts/robot_call.py --fake
Another caller language: --caller-language hi (the call starts in Telugu, as
Bolna's summary is in English, and must switch to Hindi) or --caller-language ta
(Bolna's summary is in Tamil, so the call starts in Tamil, hold message too).
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import socket
import statistics
import sys
import time
from pathlib import Path

import httpx
import numpy as np
import soxr
import uvicorn
import websockets

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)  # so Settings and load_dotenv find .env
FAKE = "--fake" in sys.argv
sys.stdout.reconfigure(encoding="utf-8")  # Telugu text on a Windows console
if sys.platform == "win32":  # 1 ms timers, so the robots send a frame every 20 ms, not in bursts
    import ctypes

    ctypes.windll.winmm.timeBeginPeriod(1)
sys.path.insert(0, str(ROOT / "scripts"))
from render_env import use_render_settings  # noqa: E402

use_render_settings()  # the providers and settings Render runs, not the laptop's .env
if FAKE:  # environment variables win over .env
    for name in ("STT", "CALLER_STT", "TRANSLATOR", "TTS"):
        os.environ[f"CROSSLINE_{name}"] = "fake"
sys.path.insert(0, str(ROOT / "src"))

from crossline.app import create_app  # noqa: E402
from crossline.audio import mulaw  # noqa: E402
from crossline.audio.wav import pcm16_to_wav, wav_to_pcm16  # noqa: E402
from crossline.config import Settings  # noqa: E402
from crossline.providers.sarvam import SarvamTextToSpeech  # noqa: E402
from crossline.telephony.twilio_rest import TwilioClient  # noqa: E402

PORT = 0  # a free port, picked at start
RATE = 8000
FRAME = 160  # 20 ms of 8 kHz audio
CACHE = ROOT / ".robot-call"
LOUD = -1.0 if FAKE else 0.02  # RMS (0..1) above which a received frame counts as sound

CALLER_LANGUAGE = next(
    (sys.argv[i + 1] for i, a in enumerate(sys.argv[:-1]) if a == "--caller-language"), "te"
)
CALLER_LINES = {  # the caller's three sentences, per language
    "te": [
        "నమస్కారం, నా ఆర్డర్ నాలుగు రోజులుగా రాలేదు.",
        "నా ఆర్డర్ నంబర్ ఐదు ఆరు ఏడు.",
        "సరే, చాలా ధన్యవాదాలు.",
    ],
    "hi": [
        "नमस्ते, मेरा ऑर्डर चार दिन से नहीं आया है।",
        "मेरा ऑर्डर नंबर पांच छह सात है।",
        "ठीक है, बहुत धन्यवाद।",
    ],
    "ta": [
        "வணக்கம், என் ஆர்டர் நான்கு நாட்களாக வரவில்லை.",
        "என் ஆர்டர் எண் ஐந்து ஆறு ஏழு.",
        "சரி, மிக்க நன்றி.",
    ],
}
AGENT_LINES = [
    "Sorry about that. Can you tell me your order number?",
    "Thank you. Your order will arrive today by six in the evening.",
    "You're welcome. Have a nice day.",
]
CONVERSATION = [  # (speaker, language, sentence)
    line
    for said, reply in zip(CALLER_LINES[CALLER_LANGUAGE], AGENT_LINES, strict=True)
    for line in (("caller", CALLER_LANGUAGE, said), ("agent", "en", reply))
]
BRIEFING = {  # Bolna writes its summary in the caller's language
    "ta": "வாடிக்கையாளரின் மளிகை ஆர்டர் நான்கு நாட்கள் தாமதமாகிறது.",
}.get(CALLER_LANGUAGE, "Test call. The customer says their grocery order is four days late.")


def fluent(pcm: bytes, longest_ms: int = 250) -> bytes:
    """Shorten pauses inside a sentence to `longest_ms`, as a person talks (call 14:
    180-250 ms between sentences; the robot voice pauses 500 ms or more)."""
    frames = [pcm[i : i + FRAME * 2] for i in range(0, len(pcm), FRAME * 2)]
    loud = [i for i, f in enumerate(frames) if rms(f) > 0.01]
    if not loud:
        return pcm
    keep, quiet = [], 0
    for i, frame in enumerate(frames):
        inside = loud[0] < i < loud[-1]
        quiet = quiet + 1 if rms(frame) <= 0.01 else 0
        if inside and quiet > longest_ms // 20:
            continue  # beyond the pause a person would make
        keep.append(frame)
    return b"".join(keep)


def lead_in(pcm: bytes) -> float:
    """Seconds of quiet before the first loud frame of a robot's sentence."""
    for i in range(0, len(pcm), FRAME * 2):
        if rms(pcm[i : i + FRAME * 2]) > 0.02:
            return i / 2 / RATE
    return 0.0


def rms(pcm: bytes) -> float:
    samples = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768
    return float(np.sqrt(np.mean(samples**2))) if len(samples) else 0.0


class RobotPhone:
    """Plays one side of the call the way Twilio would."""

    def __init__(self, role: str, bridge_id: str, t0: float) -> None:
        self.role, self.bridge_id, self.t0 = role, bridge_id, t0
        self.outgoing: list[bytes] = []  # 20 ms PCM frames still to send
        self.heard: list[tuple[float, bytes]] = []  # (when it plays, 20 ms PCM)
        self.play_end = 0.0  # when the audio received so far finishes playing
        self.last_media = 0.0
        self.sent_all = asyncio.Event()
        self._noise = np.random.default_rng(len(role))

    async def connect(self) -> None:
        self.ws = await websockets.connect(f"ws://127.0.0.1:{PORT}/twilio/stream")
        start = {
            "streamSid": f"MZ{self.role}",
            "callSid": f"CA{self.role}",
            "customParameters": {"bridge": self.bridge_id, "role": self.role},
        }
        await self.ws.send(json.dumps({"event": "connected", "protocol": "Call"}))
        await self.ws.send(
            json.dumps({"event": "start", "streamSid": start["streamSid"], "start": start})
        )
        self._tasks = [
            asyncio.create_task(self._send_loop()),
            asyncio.create_task(self._recv_loop()),
        ]

    def _line_noise(self) -> bytes:
        return (0.0005 * self._noise.standard_normal(FRAME) * 32767).astype("<i2").tobytes()

    async def _send_loop(self) -> None:
        loop = asyncio.get_running_loop()
        next_at, n = loop.time(), 0
        while True:
            frame = self.outgoing.pop(0) if self.outgoing else self._line_noise()
            if not self.outgoing:
                self.sent_all.set()
            payload = base64.b64encode(mulaw.encode(frame)).decode()
            media = {"track": "inbound", "timestamp": str(n * 20), "payload": payload}
            try:
                await self.ws.send(json.dumps({"event": "media", "media": media}))
            except websockets.ConnectionClosed:
                return
            n += 1
            next_at += 0.02
            await asyncio.sleep(max(0.0, next_at - loop.time()))

    async def _recv_loop(self) -> None:
        async for message in self.ws:
            data = json.loads(message)
            now = time.perf_counter()
            event = data.get("event")
            if event == "media":
                pcm = mulaw.decode(base64.b64decode(data["media"]["payload"]))
                plays_at = max(now, self.play_end)
                self.heard.append((plays_at, pcm))
                self.play_end = plays_at + len(pcm) / 2 / RATE
                self.last_media = now
            elif event == "mark":
                name = data["mark"]["name"]
                asyncio.create_task(self._echo_mark(name, self.play_end - now))
            elif event == "clear":
                self.play_end = now

    async def _echo_mark(self, name: str, delay: float) -> None:
        await asyncio.sleep(max(0.0, delay))
        try:
            await self.ws.send(json.dumps({"event": "mark", "mark": {"name": name}}))
        except websockets.ConnectionClosed:
            pass

    async def say(self, pcm: bytes) -> float:
        """Speak `pcm` (8 kHz); returns the moment its last frame was sent."""
        self.sent_all.clear()
        pcm += b"\0" * (-len(pcm) % (FRAME * 2))
        self.outgoing.extend(pcm[i : i + FRAME * 2] for i in range(0, len(pcm), FRAME * 2))
        await self.sent_all.wait()
        return time.perf_counter()

    async def first_sound_after(self, t: float, timeout: float = 12.0) -> float | None:
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            for plays_at, pcm in self.heard:
                if plays_at >= t and rms(pcm) > LOUD:
                    return plays_at
            await asyncio.sleep(0.01)
        return None

    async def wait_quiet(self, seconds: float = 1.0, timeout: float = 20.0) -> None:
        """Until nothing has arrived for `seconds` and everything has played."""
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            now = time.perf_counter()
            if now - self.last_media > seconds and now > self.play_end:
                return
            await asyncio.sleep(0.05)

    def save(self, path: Path, until: float) -> None:
        audio = np.zeros(int((until - self.t0) * RATE) + RATE, dtype="<i2")
        for plays_at, pcm in self.heard:
            start = int((plays_at - self.t0) * RATE)
            samples = np.frombuffer(pcm, dtype="<i2")[: max(0, len(audio) - start)]
            audio[start : start + len(samples)] = samples
        path.write_bytes(pcm16_to_wav(audio.tobytes(), RATE))

    async def hang_up(self) -> None:
        try:
            await self.ws.send(json.dumps({"event": "stop"}))
            await self.ws.close()
        except websockets.ConnectionClosed:
            pass
        for task in self._tasks:
            task.cancel()


async def robot_voice(text: str, language: str) -> bytes:
    """The robot's sentence as 8 kHz PCM, from Sarvam TTS once, then from the cache."""
    if FAKE:  # syllable-like tone bursts, about as long as the sentence
        t = np.arange(int(RATE * min(3.0, 0.07 * len(text)))) / RATE
        wave = 0.25 * np.sin(2 * np.pi * 180 * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
        return (wave * 32767).astype("<i2").tobytes()
    CACHE.mkdir(exist_ok=True)
    key = hashlib.sha1(f"{language}:{text}".encode()).hexdigest()[:12]
    path = CACHE / f"say-{language}-{key}.wav"
    if not path.exists():
        speech = await SarvamTextToSpeech().synthesize(text, language)
        pcm = np.frombuffer(speech.pcm16, dtype="<i2")
        pcm8k = soxr.resample(pcm, speech.sample_rate, RATE).astype("<i2").tobytes()
        path.write_bytes(pcm16_to_wav(pcm8k, RATE))
    pcm, rate = wav_to_pcm16(path.read_bytes())
    assert rate == RATE
    # Drop the voice's trailing quiet, so "said at" is when the speech really ends.
    frames = [pcm[i : i + FRAME * 2] for i in range(0, len(pcm), FRAME * 2)]
    while frames and rms(frames[-1]) < 0.01:
        frames.pop()
    return b"".join(frames)


class TurnLog(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


async def main() -> None:
    global PORT
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    PORT = sock.getsockname()[1]
    fake_twilio = TwilioClient(
        "ACrobot",
        "x",
        transport=httpx.MockTransport(lambda r: httpx.Response(201, json={"sid": "CArobot"})),
    )
    settings = Settings().model_copy(
        update={
            "agent_number": "+10000000000",
            "twilio_account_sid": "ACrobot",
            "twilio_auth_token": "x",
            "twilio_number": "+10000000001",
            "admin_token": "robot",
            "public_url": f"http://127.0.0.1:{PORT}",
        }
        # --clauses: the agent's replies are translated clause by clause (180 ms pauses).
        | {"agent_phrase_pause_ms": 180 if "--clauses" in sys.argv else 0}
        # --streaming: the agent's speech streams to Saaras realtime (early sentences).
        | {"agent_streaming_stt": "--streaming" in sys.argv}
        # --no-cache: no phrase cache, to measure the pipeline itself (senior review).
        | ({"phrase_cache": False} if "--no-cache" in sys.argv else {})
    )
    print(
        f"providers: caller stt={settings.caller_stt or settings.stt}, tts={settings.tts}, "
        f"stream_tts={settings.stream_tts}, detect_language={settings.detect_caller_language}, "
        f"caller speaks {CALLER_LANGUAGE}, "
        f"agent clauses={settings.agent_phrase_pause_ms or 'off'}, "
        f"streaming={settings.agent_streaming_stt}, phrase cache={settings.phrase_cache}"
    )

    app = create_app(settings, twilio_client=fake_twilio)
    turns = TurnLog()
    logging.getLogger("crossline.interpreter").addHandler(turns)
    logging.getLogger("crossline.languages").addHandler(turns)  # language switches

    CACHE.mkdir(exist_ok=True)
    voices = [await robot_voice(text, lang) for _, lang, text in CONVERSATION]
    if "--fluent" in sys.argv:  # pauses as short as a person's
        voices = [fluent(v) for v in voices]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    serving = asyncio.create_task(server.serve(sockets=[sock]))
    while not server.started:
        await asyncio.sleep(0.05)

    async with httpx.AsyncClient() as http:
        started = await http.post(
            f"http://127.0.0.1:{PORT}/bridge/start",
            headers={"X-Crossline-Token": "robot"},
            json={"caller_number": "+10000000002", "briefing": BRIEFING},
        )
    bridge_id = started.json()["bridge_id"]
    t0 = time.perf_counter()
    phones = {role: RobotPhone(role, bridge_id, t0) for role in ("caller", "agent")}
    await phones["caller"].connect()
    await asyncio.sleep(1.5)  # the caller hears "please wait" while the agent's phone rings
    await phones["agent"].connect()
    await asyncio.sleep(0.5)
    await phones["agent"].wait_quiet(1.0)  # the briefing
    await phones["caller"].wait_quiet(1.0)

    results = []
    for (speaker, _, text), voice in zip(CONVERSATION, voices, strict=True):
        listener = phones["agent" if speaker == "caller" else "caller"]
        first_word_at = time.perf_counter() + lead_in(voice)  # the first loud frame goes out
        said_at = await phones[speaker].say(voice)
        heard_at = await listener.first_sound_after(first_word_at)
        gap = None if heard_at is None else (heard_at - said_at) * 1000
        from_start = None if heard_at is None else (heard_at - first_word_at) * 1000
        results.append((speaker, text, gap, from_start))
        if gap is None:
            heard = "NOTHING"
        else:
            after = f"{gap:.0f} ms after the last" if gap >= 0 else f"{-gap:.0f} ms BEFORE the last"
            heard = f"{from_start:.0f} ms after the first word, {after}"
        print(f"{speaker:>6} said: {text}\n        other side heard it {heard}")
        if "--talk-over" in sys.argv and speaker == "agent" and heard_at is not None:
            # An impatient caller: talks 0.6 s into the reply (the rest must be dropped).
            await asyncio.sleep(max(0.0, heard_at + 0.6 - time.perf_counter()))
            continue
        # The whole reply first: with early sentences, a gap mid-reply isn't its end.
        await asyncio.sleep(2.0)
        await listener.wait_quiet(1.2)
        await asyncio.sleep(0.4)

    end = time.perf_counter()
    await phones["caller"].hang_up()
    await asyncio.sleep(1.0)
    await phones["agent"].hang_up()
    for role, phone in phones.items():
        phone.save(CACHE / f"{role}-heard.wav", end)

    print("\nCrossline's own turn log:")
    for line in turns.lines:
        if " turn: " in line or "summary" in line:
            print("  " + line)
    print("\nOutside measurement (first translated sound on the other phone):")
    caller = {"te": "Telugu", "hi": "Hindi", "ta": "Tamil"}[CALLER_LANGUAGE]
    for direction, label in (("caller", f"{caller} -> English"), ("agent", f"English -> {caller}")):
        done = [(g, f) for s, _, g, f in results if s == direction and g is not None]
        if done:
            ends, starts = [g for g, _ in done], [f for _, f in done]
            print(
                f"  {label}: after the last word median {statistics.median(ends):.0f} ms"
                f" (worst {max(ends):.0f}); after the first word median"
                f" {statistics.median(starts):.0f} ms (worst {max(starts):.0f}), {len(done)} turns"
            )
    print(f"\nWhat each robot heard: {CACHE / 'caller-heard.wav'} and {CACHE / 'agent-heard.wav'}")
    server.should_exit = True
    await serving


if __name__ == "__main__":
    asyncio.run(main())
