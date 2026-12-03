"""Pre-deploy check: one real request to every Sarvam API Crossline uses.

Builds the pipelines exactly as the server does, with the settings Render runs
(render.yaml values on top of .env), so a change to what we send Sarvam fails
here instead of on a call. Uses the robot voices saved in .robot-call/ (made by
scripts/robot_call.py). Costs a few paise. Exit code 1 if anything fails.

Run from the repo root:  uv run python scripts/check_providers.py
"""

import asyncio
import glob
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")


def render_settings() -> dict[str, str]:
    """The plain (non-secret) values render.yaml gives the server."""
    text = (ROOT / "render.yaml").read_text(encoding="utf-8")
    pairs = re.findall(r"-\s*key:\s*(\S+)[^\n]*\n\s*value:\s*\"?([^\"\n]+)\"?", text)
    return {key: value.strip() for key, value in pairs if key.startswith("CROSSLINE_")}


for key, value in render_settings().items():
    os.environ[key] = value  # environment variables win over .env in Settings

from crossline.app import build_pipeline, caller_pipeline  # noqa: E402
from crossline.audio.wav import wav_to_pcm16  # noqa: E402
from crossline.config import Settings  # noqa: E402


def robot_voice(language: str) -> tuple[bytes, int]:
    files = sorted(glob.glob(str(ROOT / ".robot-call" / f"say-{language}-*.wav")))
    if not files:
        sys.exit(f"No saved {language} robot voice: run scripts/robot_call.py once first.")
    return wav_to_pcm16(Path(files[0]).read_bytes())


async def main() -> None:
    settings = Settings()
    to_agent = caller_pipeline(settings)  # the caller's language -> English
    to_caller = build_pipeline(settings, settings.target_language, settings.source_language)
    te_pcm, te_rate = robot_voice("te")
    en_pcm, en_rate = robot_voice("en")
    failures = 0

    async def check(name: str, step):
        nonlocal failures
        start = time.perf_counter()
        try:
            detail = await step()
            print(f"  OK    {name:<44} {int((time.perf_counter() - start) * 1000):>5} ms  {detail}")
        except Exception as exc:  # noqa: BLE001  (report every failure, keep going)
            failures += 1
            print(f"  FAIL  {name:<44} {type(exc).__name__}: {exc}")

    async def heard_te():
        t = await to_agent.stt.transcribe(te_pcm, te_rate, to_agent.stt_language)
        assert t.text, "empty transcript"
        return f"{t.text!r} (heard {t.detected})"

    async def heard_en():
        t = await to_caller.stt.transcribe(en_pcm, en_rate, to_caller.stt_language)
        assert t.text, "empty transcript"
        return repr(t.text)

    async def translated():
        out = await to_caller.translator.translate("Your order will arrive today.", "en", "te")
        assert out, "empty translation"
        return repr(out)

    async def voice(pipeline, text, language):
        size = 0
        async for piece in pipeline.tts.stream(text, language):
            size += len(piece)
        assert size, "no audio"
        return f"{size} bytes of phone audio"

    print(
        f"Settings: stt={settings.caller_stt or settings.stt}/{settings.stt}, tts={settings.tts}, "
        f"pace={settings.tts_pace}, keyterms={settings.keyterms}"
    )
    await check("warm connections", lambda: to_agent.warm())
    await check("caller speech -> English (with keyterms)", heard_te)
    await check("agent speech -> text", heard_en)
    await check("English -> caller's language", translated)
    await check(
        "voice, English (streamed)", lambda: voice(to_agent, "My order has not arrived.", "en")
    )
    await check("voice, Telugu (streamed)", lambda: voice(to_caller, "మీ order ఈరోజు వస్తుంది.", "te"))
    print("All good." if not failures else f"{failures} check(s) FAILED: don't deploy.")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
