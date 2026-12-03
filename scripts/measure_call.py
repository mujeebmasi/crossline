"""Measure a real call from Twilio's two-channel recording: after each sentence,
how long until the person hears the reply.

The call must have been placed with recording on (CROSSLINE_RECORD_CALLS=true,
or "record": true in POST /bridge/start). Channel 1 is what the person on that
leg said, channel 2 what they heard (checked on call 11).

Columns: "silence" is from the end of their turn to the first sound of the reply;
"reply" is how long the reply played; "answered after" is from the end of the
reply to their next turn.

On a two-person call the silence is the whole round trip: translation, the other
person hearing it, answering and speaking, and translation back. Run it on both
legs: the other leg's "reply" (the translation they heard), "answered after" and
"talked" are the people's share of this leg's silence; the rest is Crossline and
the network.

Run from the repo root:
  uv run python scripts/measure_call.py CA0123...         (downloads the recording)
  uv run python scripts/measure_call.py path/to/call.wav  (a recording already saved)
Downloads go to .measure/ (git-ignored). Twilio charges nothing to download.
"""

import argparse
import io
import statistics
import sys
import wave
from pathlib import Path

import httpx
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.stdout.reconfigure(encoding="utf-8")

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from crossline.config import Settings  # noqa: E402
from crossline.gaps import reply_gaps, speech_segments  # noqa: E402

API = "https://api.twilio.com/2010-04-01"


def download(call_sid: str) -> Path:
    settings = Settings()
    sid, token = settings.twilio_account_sid, settings.twilio_auth_token
    if not (sid and token):
        sys.exit("Twilio account SID and auth token are not in .env.")
    with httpx.Client(base_url=f"{API}/Accounts/{sid}", auth=(sid, token), timeout=60) as http:
        listing = http.get(f"/Calls/{call_sid}/Recordings.json").raise_for_status().json()
        recordings = listing.get("recordings", [])
        if not recordings:
            sys.exit(f"No recording for {call_sid}: was recording on for that call?")
        recording = recordings[0]
        wav = http.get(
            f"/Recordings/{recording['sid']}.wav", params={"RequestedChannels": 2}
        ).raise_for_status()
    path = ROOT / ".measure" / f"{call_sid}.wav"
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(wav.content)
    print(
        f"Saved {path.relative_to(ROOT)} ({recording['duration']} s, "
        f"{recording.get('channels')} channels)"
    )
    return path


def channels(path: Path) -> tuple[np.ndarray, np.ndarray, int]:
    with wave.open(io.BytesIO(path.read_bytes())) as w:
        if w.getnchannels() != 2 or w.getsampwidth() != 2:
            sys.exit(f"Expected 16-bit two-channel audio, got {w.getnchannels()} channel(s).")
        rate = w.getframerate()
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).reshape(-1, 2)
    return samples[:, 0], samples[:, 1], rate


def clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("call", help="a Twilio call SID (CA...) or a two-channel WAV file")
    parser.add_argument("--swap", action="store_true", help="channel 2 spoke, channel 1 heard")
    args = parser.parse_args()

    path = download(args.call) if args.call.startswith("CA") else Path(args.call)
    spoke_audio, heard_audio, rate = channels(path)
    if args.swap:
        spoke_audio, heard_audio = heard_audio, spoke_audio
    spoke, heard = speech_segments(spoke_audio, rate), speech_segments(heard_audio, rate)
    gaps = reply_gaps(spoke, heard)

    print(f"\nSpoke {len(spoke)} stretches, heard {len(heard)}; {len(gaps)} turns with a reply.\n")
    print(
        f"{'#':>3}  {'spoke':<17} {'talked':>6}  {'heard at':>8}  {'silence':>7}  "
        f"{'reply':>6}  {'answered after':>14}"
    )
    for n, gap in enumerate(gaps, 1):
        span = f"{clock(gap.spoke_from)}-{clock(gap.spoke_to)}"
        answer = "-" if gap.answer_seconds is None else f"{gap.answer_seconds:.1f}s"
        print(
            f"{n:>3}  {span:<17} {gap.spoke_to - gap.spoke_from:>5.1f}s  "
            f"{clock(gap.heard_at):>8}  {gap.seconds:>6.2f}s  {gap.reply_seconds:>5.1f}s  "
            f"{answer:>14}"
        )
    if gaps:
        waits = sorted(g.seconds for g in gaps)
        p90 = waits[min(len(waits) - 1, int(0.9 * len(waits)))]
        print(
            f"\nSilence after speaking: median {statistics.median(waits):.2f} s, "
            f"p90 {p90:.2f} s, worst {waits[-1]:.2f} s"
        )
    print("(At Twilio's servers: the handset's own network adds roughly 0.1-0.3 s each way.)")


if __name__ == "__main__":
    main()
