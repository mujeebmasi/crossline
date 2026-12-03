# Crossline

[![CI](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml/badge.svg)](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml)

**Live translated handoff from voice AI agents to human agents.**

When a voice AI agent (for example a [Bolna](https://www.bolna.ai) agent)
transfers a caller who speaks an Indian language (any of Sarvam's ten: Hindi,
Telugu, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia)
to a human who only speaks English,
Crossline briefs the human from the agent's transfer summary, then translates
both ways, live, on an ordinary phone call. No app on either side.

```
Caller ⇄ Voice AI agent (the caller's language)
   │  "I want to talk to a person"  →  transfer + summary
   ▼
Caller ⇄ Crossline ⇄ Human agent (English)
          │  briefs the agent: "Reason: late order. Ordered 10 days ago."
          │  the caller's language → English speech, and back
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

## Results on real phone calls
Twilio calls to a mobile in Hyderabad, 8 kHz audio, server on a laptop behind
ngrok, Sarvam APIs. Time from the caller stopping to the translated speech being
sent back, measured by Crossline's per-stage timing log:

| Setup | p50 | slowest | Breakdown (typical) |
|---|---|---|---|
| Speech-to-text → translate → speech (Bulbul v3), language fixed to Telugu | 2.17 s | 3.45 s | 0.5 wait + 0.4 STT + 0.6 translate (one stall at 2.1 s) + 0.5 voice |
| Speech → English in one step, language auto-detect, Bulbul v4 Flash | 1.40 s | 1.48 s | 0.5 wait + 0.25 STT + 0.65 voice, **but playback was cut off by echo** |
| Same + echo guard (caller heard every sentence in full) | 1.61 s | 1.99 s | 0.5 wait + 0.3 STT + 0.75–1.2 voice (longer sentence, longer voice) |
| **Same + streaming voice** (first words play while the rest is made; smooth) | **1.24 s** | **1.31 s** | 0.5 wait + 0.45 STT + 0.26 until the voice starts, whatever the sentence length |

- **Meaning kept**, including negation and numbers: "నా ఆర్డర్ ఇంకా రాలేదు" → "My order has not arrived yet."; "…four days since I placed the order…".
- **Mixed languages:** a Hindi sentence in a "Telugu" call was mistranslated with the language fixed. With auto-detect it came out right ("Have you eaten food?").
- **Echo:** on one call the translations were cut off after the first word. The phone's mic picked up its own speaker, and Crossline took that for the caller interrupting. An echo guard fixed it: quiet sound during and just after playback is ignored, and loud speech still interrupts.
- **Accuracy is not perfect:** on the latest call, one of three sentences was translated wrong (cause still being checked).
- **Next:** a smarter end-of-turn wait (0.5 s of the remaining 1.24 s), and saving test-call audio so wrong translations can be replayed and checked.

## Architecture: who does what

![How Crossline works: the caller, Bolna, Twilio, Crossline, Sarvam and the support agent, with the 4 steps of a hand-off](docs/architecture.png)

Every part inside Crossline: [detailed architecture](docs/architecture-detailed.png). Both are drawn by scripts in `scripts/`. The same flow as a chart:

```mermaid
flowchart TD
    caller["📱 Caller<br/>speaks one of 10 Indian languages"]
    bolna["🤖 Bolna AI agent<br/>talks first, in the caller's language"]
    twilio["☎️ Twilio<br/>phone number + live call audio"]
    ngrok["🌐 ngrok<br/>public address for the laptop"]
    crossline["🧩 Crossline<br/>the interpreter in the middle"]
    sarvam["🗣️ Sarvam AI<br/>Saaras: speech → text<br/>Mayura: translate<br/>Bulbul: text → speech"]
    agent["🎧 Human agent<br/>speaks English"]

    caller -->|"1 · calls customer care"| bolna
    bolna -->|"2 · summary of the chat"| ngrok
    bolna -->|"3 · transfers the call"| twilio
    twilio <-->|"4 · call events + live audio"| ngrok
    ngrok <--> crossline
    crossline -->|"5 · phone the agent"| twilio
    twilio <-->|"6 · caller's call"| caller
    twilio <-->|"6 · agent's call"| agent
    crossline <-->|"7 · each finished sentence"| sarvam
```

**The flow in plain words:**
1. **The caller phones customer care** and talks to **Bolna's AI agent** in their language.
2. When they ask for a person, **Bolna sends Crossline a short summary** of the conversation (a "pre-call webhook").
3. **Bolna transfers the call** to Crossline's **Twilio phone number**.
4. **Twilio asks Crossline what to do.** During development, Crossline runs on a laptop, and **ngrok** gives it a public internet address Twilio can reach.
5. **Crossline puts the caller on hold** (a "please wait" message in their language) and asks Twilio to **phone the English-speaking agent**.
6. **Twilio streams both calls' live audio** to Crossline and plays back whatever Crossline sends.
7. **Crossline waits for a finished sentence** (a short pause), then sends it to **Sarvam**:
   - caller → agent: speech straight to English text, in one step
   - agent → caller: English text, then translated into the caller's language
   **Sarvam's Bulbul turns the translation into speech**, and Crossline plays it to the other person. The agent first hears the **briefing** from step 2.

**Who's who:**
| Piece | What it is | Its job here |
|---|---|---|
| **Bolna** | Voice AI platform (YC F25) | The AI agent that talks first, then hands over with a summary |
| **Twilio** | Phone network for programs | Phone numbers, placing and receiving calls, live audio streams |
| **ngrok** | Secure tunnel | A public address for the laptop during development (a server in Mumbai later) |
| **Sarvam** | Indian speech AI | Understanding speech (Saaras), translating (Mayura), speaking (Bulbul) |
| **Crossline** | This project | The interpreter in the middle: turns, translation order, briefing, hang-ups, timing |

**A few technical facts:**
- **Phone audio** is 8 kHz μ-law, in 20 ms frames, sent as base64 inside JSON over a WebSocket (Twilio Media Streams). Crossline resamples it to 16 kHz for Sarvam and back to 8 kHz for the phone.
- **Hub and spoke:** Sarvam, Twilio and Bolna only talk to Crossline, never to each other, so any one of them can be swapped by changing a setting.
- **Turn detection:** a sentence ends after 0.5 s of quiet. Under 0.4 s of sound is ignored as noise, and a turn is cut at 15 s.
- **Echo guard:** while Crossline is speaking (and 0.5 s after), quiet sound from that phone counts as its own echo and is ignored; loud speech still interrupts.
- **Marks:** Twilio confirms when audio has actually been heard, so Crossline knows when to hang up after a message, and what to drop when someone interrupts.
- **Every sentence is timed by stage** (wait, speech-to-text, translate, voice), with a p50/p90 summary per call. That's where the numbers in "Results" come from.
- **Unanswered calls:** if the agent doesn't answer within 30 s or is busy, the caller hears a "no one is available" message in their language and the call ends cleanly.
- **Following the caller's language:** a call starts in the language of Bolna's summary (Bolna writes it in the caller's language) and switches when the caller speaks at least a second of another Indian language; short words like "OK" never switch it. The language comes back with each speech-to-text reply, so following it costs no extra request. Tested on robot calls in Telugu, Hindi (switching from Telugu) and Tamil (started from a Tamil summary).

## Inside Crossline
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

Real phone calls (Twilio + ngrok; one phone, two phones, or one phone plus
the **browser agent console** at `/agent`; and the Bolna transfer set-up): [docs/run-a-real-call.md](docs/run-a-real-call.md). All settings are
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
- Shorter end-of-turn wait and streaming speech-to-text, toward ~0.8 s.
- Plivo as a second telephony provider.
- Call records (Postgres), a call debug page, and a deploy in Mumbai.
- An evaluation set of Telugu/Hindi calls (numbers, negation) replayed in CI.

## License
MIT
