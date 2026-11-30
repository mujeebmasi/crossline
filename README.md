# Crossline

[![CI](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml/badge.svg)](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml)

**Live translated handoff from voice AI agents to human agents.**

When a voice AI agent (for example a [Bolna](https://www.bolna.ai) agent)
transfers a Telugu or Hindi caller to a human who only speaks English,
Crossline briefs the human from the agent's transfer summary, then translates
both ways, live, on an ordinary phone call. No app on either side.

```
Caller ⇄ Voice AI agent (Telugu)
   │  "I want to talk to a person"  →  transfer + summary
   ▼
Caller ⇄ Crossline ⇄ Human agent (English)
          │  briefs the agent: "Reason: late order. Ordered 10 days ago."
          │  Telugu speech → English speech, and back
```

## Why
Voice AI agents handle most calls, but some still need a person. On a
transfer the AI agent leaves the call, and if the human doesn't speak the
caller's language the handoff fails. Indian support teams can't staff every
language on every shift. Crossline lets one English-speaking team take
transfers in any language the providers support.

## What it does
- **Briefing:** the human hears a short summary of the AI conversation before
  the caller is connected (from Bolna's pre-transfer webhook; matched to the
  call by number, else by timing, because transferred calls show the AI
  agent's number).
- **Live translation both ways**, turn by turn, over Twilio Media Streams
  (8 kHz μ-law).
- **Turn detection** tuned for phone audio: a rolling noise floor, a 0.5 s end
  pause, pre-roll so first syllables aren't lost, and a 15 s maximum turn.
- **Barge-in:** if someone talks over a translation, Twilio is told to drop
  the rest ("clear"), and marks track exactly what each side heard.
- **Hold message** in the caller's language while the agent's phone rings;
  anything the caller says meanwhile is translated once the agent joins.
- **Unanswered calls:** if the agent is busy or doesn't answer within 30 s,
  the caller is told in their language and the call ends cleanly.
- **Swappable providers:** speech-to-text, translation and text-to-speech
  are picked by name in settings (Sarvam today; fake providers for tests).

## Results so far
Measured with Sarvam on a Telugu sentence (synthetic audio, median of 3):

| Setup | From end of speech to translated audio ready |
|---|---|
| Speech-to-text → translate → speech, cold connection | 3.1 s |
| Same, warm connection | 2.1 s |
| Sarvam speech-to-English in one step, warm | **1.16 s** |

Plus the 0.5 s end-of-turn pause: about **1.7 s** from the caller stopping to
the agent hearing English. Meaning is kept, including negation:
"నా ఆర్డర్ ఇంకా రాలేదు" → "I still haven't received my order."

**Next:** numbers from real phone calls (network, line noise, real speakers).

## How it works
```
Twilio call ──WebSocket──▶ PhoneLeg ──▶ TurnDetector ──▶ Interpreter ──▶ ChainedPipeline
 (μ-law 8 kHz)            decode +       VAD + pauses     in order,        STT → translate → TTS
                          resample                       with timings      (each step timed)
                                                                  │
            the other person's PhoneLeg ◀── 20 ms μ-law frames + mark ◀──┘
```
A `Bridge` joins two legs (caller and agent) with one pipeline per direction.
See [docs/run-a-real-call.md](docs/run-a-real-call.md) for the call flow with
Twilio and Bolna.

| Part | Where |
|---|---|
| μ-law codec (matches `audioop` on all 65,536 values), streaming resampler | `src/crossline/audio/` |
| Provider interfaces, registry, Sarvam and fake providers | `src/crossline/providers/` |
| Speech-to-text → translate → speech, with per-step timings | `src/crossline/pipeline/chained.py` |
| Voice activity and turn detection | `src/crossline/turn/` |
| Twilio Media Streams protocol, phone leg, REST client | `src/crossline/telephony/` |
| Bridge (two legs, briefing, hold, hang-ups, unanswered calls) | `src/crossline/bridge.py` |
| Web server (Twilio webhooks, Bolna webhook, call status) | `src/crossline/app.py` |

## Try it
Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/mujeebmasi/crossline && cd crossline
uv sync
uv run pytest            # all tests use fake providers: free, no keys needed
```

Translate one sentence with Sarvam (needs `SARVAM_API_KEY` in `.env`, about ₹1):
```bash
uv run python -m crossline.demo --say "నా ఆర్డర్ ఇంకా రాలేదు" --source te --target en
```

Real phone calls (Twilio + ngrok, one phone or two, and the Bolna transfer
set-up): [docs/run-a-real-call.md](docs/run-a-real-call.md). All settings are
explained in [.env.example](.env.example).

## Design choices
- **Hub and spoke:** every provider talks only to Crossline, so one can be
  swapped without touching the others, and one place records timings.
- **Stage-by-stage timings** on every turn, because latency work starts with
  knowing where the time goes.
- **Skip work when possible:** if speech-to-text already outputs the target
  language, the translate step is skipped; silence and short noises (under
  0.4 s) never reach a paid provider.
- **Tests never call paid APIs:** fake providers, simulated Twilio streams, and
  a guard that keeps a developer's `.env` out of the test run.

## Roadmap
- Real-call measurements, then streaming speech-to-text and text-to-speech
  toward ~1 s.
- Plivo as a second telephony provider.
- Call records (Postgres), a call debug page, and a deploy in Mumbai.
- An evaluation set of Telugu/Hindi calls (numbers, negation) replayed in CI.

## License
MIT
