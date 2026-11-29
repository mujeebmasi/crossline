"""Translate one utterance end to end and save the result.

Examples:
  # Make Telugu test audio with Sarvam's voice, then translate it to English:
  uv run python -m crossline.demo --say "నా ఆర్డర్ ఇంకా రాలేదు" --source te --target en

  # Translate your own 16-bit mono WAV recording:
  uv run python -m crossline.demo --input my_recording.wav --source te --target en

Needs a Sarvam key (SARVAM_API_KEY, or injected by a proxy) and Sarvam credits.
"""

import argparse
import asyncio
import statistics
from pathlib import Path

from dotenv import load_dotenv

from crossline.audio.wav import pcm16_to_wav, wav_to_pcm16
from crossline.pipeline.chained import ChainedPipeline
from crossline.providers import sarvam  # noqa: F401  (registers Sarvam providers)
from crossline.providers.base import ProviderError
from crossline.providers.registry import create

# Load provider keys (e.g. SARVAM_API_KEY) from a local .env file, if there is one.
load_dotenv()


async def run(args: argparse.Namespace) -> int:
    tts = create("tts", args.tts)
    if args.input:
        pcm16, rate = wav_to_pcm16(Path(args.input).read_bytes())
    else:
        source_speech = await tts.synthesize(args.say, args.source)
        pcm16, rate = source_speech.pcm16, source_speech.sample_rate
        Path(args.out_dir, "input.wav").write_bytes(pcm16_to_wav(pcm16, rate))

    pipeline = ChainedPipeline(
        create("stt", args.stt),
        create("translator", args.translator),
        tts,
        source=args.source,
        target=args.target,
    )
    totals = []
    for run_number in range(1, args.repeat + 1):
        result = await pipeline.translate_turn(pcm16, rate)
        t = result.timings
        totals.append(t.total_ms)
        if run_number == 1:
            heard = args.target if args.stt.endswith("-translate") else args.source
            print(f"Heard ({heard}):      {result.source_text or '(no words)'}")
            print(f"Translated ({args.target}): {result.translated_text or '-'}")
        print(
            f"Run {run_number}: speech-to-text {t.stt_ms:.0f} ms | translate {t.translate_ms:.0f}"
            f" ms | text-to-speech {t.tts_ms:.0f} ms | total {t.total_ms:.0f} ms"
        )
    if args.repeat > 1:
        print(f"Median total: {statistics.median(totals):.0f} ms over {args.repeat} runs")
    if result.speech:
        out = Path(args.out_dir, "output.wav")
        out.write_bytes(pcm16_to_wav(result.speech.pcm16, result.speech.sample_rate))
        print(f"Saved translated speech to {out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--say", help="text to speak in the source language as test audio")
    source.add_argument("--input", help="16-bit mono WAV file to translate")
    parser.add_argument("--source", default="te")
    parser.add_argument("--target", default="en")
    parser.add_argument("--stt", default="sarvam")
    parser.add_argument("--translator", default="sarvam")
    parser.add_argument("--tts", default="sarvam")
    parser.add_argument("--out-dir", default=".")
    parser.add_argument("--repeat", type=int, default=1, help="run the turn N times (timing)")
    args = parser.parse_args()
    try:
        return asyncio.run(run(args))
    except ProviderError as exc:
        print(f"Provider error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
