"""Number check: are spoken Telugu numbers translated right?

Order numbers, amounts, phone numbers and times are the riskiest words in a
support call. Each test sentence is spoken once by Sarvam TTS (a robot voice,
cached in .robot-call/), squeezed through phone audio (8 kHz mu-law, as Crossline
receives it), and sent to speech-to-text in a few set-ups:

  A  speech -> English in one step, language auto-detected   (what calls use now)
  B  speech -> English in one step, language fixed to Telugu
  C  speech -> Telugu text, then a separate translation       (the older 3-step path)

A sentence passes if the English contains one of the accepted forms of its number.
Costs Sarvam only: about Rs 3 for the whole set (voices are reused on reruns).

Run from the repo root:  uv run python scripts/number_check.py [A B C] [word]
A word that is not a set-up name keeps only the sentences whose meaning contains it,
e.g. "5 6 7" (in quotes) re-checks just the order-number sentence.

Note: a robot voice can give a bad take. On 2 Dec one cached recording of
"ఐదు ఆరు ఏడు" (567) was heard as 562 in every set-up, while six fresh recordings
(other voices, slower, with pauses, full quality) were all heard as 567. If one
sentence fails everywhere, delete its cached voice and run it again before
blaming Crossline.
"""

import asyncio
import hashlib
import os
import sys
from pathlib import Path

import numpy as np
import soxr

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv  # noqa: E402

from crossline.audio import mulaw  # noqa: E402
from crossline.audio.wav import pcm16_to_wav, wav_to_pcm16  # noqa: E402
from crossline.providers.sarvam import (  # noqa: E402
    SarvamSpeechToText,
    SarvamSpeechTranslate,
    SarvamTextToSpeech,
    SarvamTranslator,
)

load_dotenv()
RATE = 8000
CACHE = ROOT / ".robot-call"

# (Telugu sentence, what it means, accepted forms of the number in English)
CASES = [
    ("నా ఆర్డర్ నంబర్ ఐదు ఆరు ఏడు.", "order number 5 6 7", ["567", "5 6 7", "five six seven"]),
    (
        "ఆర్డర్ నంబర్ నాలుగు ఎనిమిది తొమ్మిది రెండు.",
        "order number 4 8 9 2",
        ["4892", "4 8 9 2", "four eight nine two"],
    ),
    (
        "నా ఫోన్ నంబర్ తొమ్మిది ఎనిమిది నాలుగు ఒకటి సున్నా.",
        "phone 9 8 4 1 0",
        ["98410", "9 8 4 1 0", "nine eight four one zero"],
    ),
    (
        "నేను రెండు వందల యాభై రూపాయలు కట్టాను.",
        "I paid 250 rupees",
        ["250", "two hundred fifty", "two hundred and fifty"],
    ),
    (
        "మొత్తం వెయ్యి రెండు వందల రూపాయలు.",
        "total 1200 rupees",
        ["1200", "1,200", "one thousand two hundred", "twelve hundred"],
    ),
    ("నాకు పదిహేను కిలోల బియ్యం కావాలి.", "I need 15 kg of rice", ["15", "fifteen"]),
    ("ఆర్డర్ మూడు రోజుల క్రితం వచ్చింది.", "it came 3 days ago", ["3 days", "three days"]),
    (
        "సాయంత్రం ఆరున్నరకు డెలివరీ చేయండి.",
        "deliver at 6:30 pm",
        ["6:30", "6.30", "six thirty", "half past six"],
    ),
]


def phone_quality(pcm: bytes) -> bytes:
    """What Crossline actually receives: 8 kHz audio squeezed through mu-law."""
    return mulaw.decode(mulaw.encode(pcm))


async def voice(text: str) -> bytes:
    CACHE.mkdir(exist_ok=True)
    key = hashlib.sha1(f"te:{text}".encode()).hexdigest()[:12]
    path = CACHE / f"say-te-{key}.wav"
    if not path.exists():
        speech = await SarvamTextToSpeech().synthesize(text, "te")
        pcm = np.frombuffer(speech.pcm16, dtype="<i2")
        pcm8k = soxr.resample(pcm, speech.sample_rate, RATE).astype("<i2").tobytes()
        path.write_bytes(pcm16_to_wav(pcm8k, RATE))
    pcm, _ = wav_to_pcm16(path.read_bytes())
    return pcm


async def setup_a(pcm: bytes) -> str:
    return (await SarvamSpeechTranslate().transcribe(pcm, RATE, "auto")).text


async def setup_b(pcm: bytes) -> str:
    return (await SarvamSpeechTranslate().transcribe(pcm, RATE, "te")).text


async def setup_c(pcm: bytes) -> str:
    telugu = (await SarvamSpeechToText().transcribe(pcm, RATE, "te")).text
    english = await SarvamTranslator().translate(telugu, "te", "en")
    return f"{english}   [heard: {telugu}]"


SETUPS = {"A": setup_a, "B": setup_b, "C": setup_c}


def passes(english: str, accepted: list[str]) -> bool:
    text = english.lower().replace("-", " ")
    return any(form.lower() in text for form in accepted)


async def main() -> None:
    chosen = [s for s in sys.argv[1:] if s in SETUPS] or list(SETUPS)
    words = [s for s in sys.argv[1:] if s not in SETUPS]
    cases = [c for c in CASES if all(w in c[1] for w in words)]
    score = dict.fromkeys(chosen, 0)
    for telugu, meaning, accepted in cases:
        pcm = phone_quality(await voice(telugu))
        print(f"\n{telugu}  ({meaning})")
        for name in chosen:
            english = await SETUPS[name](pcm)
            ok = passes(english.split("   [heard:")[0], accepted)
            score[name] += ok
            print(f"  {name} {'✅' if ok else '❌'} {english}")
    print("\nScore: " + ", ".join(f"{n} {score[n]}/{len(cases)}" for n in chosen))


if __name__ == "__main__":
    asyncio.run(main())
