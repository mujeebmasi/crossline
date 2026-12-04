# Crossline

[![CI](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml/badge.svg)](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![Tests: 358](https://img.shields.io/badge/tests-358%20passing-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

**A live phone interpreter for the moment an AI voice agent hands a caller to a human.**
The caller keeps speaking their Indian language. The support agent hears English and replies in English.

**Website:** [crossline-jet.vercel.app](https://crossline-jet.vercel.app): where the wait goes, what p50 and p90 mean, the hand-off step by step, and the key test calls.

![How Crossline works](docs/architecture.png)

## The problem
Voice AI agents (like [Bolna](https://www.bolna.ai)'s) answer most customer calls in Indian languages, but some calls still need a person. When the AI transfers the call and the human doesn't speak the caller's language, the hand-off breaks. Support teams can't staff every language on every shift.

**Crossline joins the call at the transfer and translates both ways, live, on an ordinary phone call.** Before the two are connected, the agent hears the AI's summary of the call in English. No app on either side.

## Results
**Where the wait goes.** On a two-person call (call 14, both legs recorded) the caller waited **9.7 to 11.3 s** for each answer. About **3.5 s** of that was Crossline and the phone network, in both directions. The other **6 to 8 s was two people** listening, thinking and speaking. The design is built around that: translate early, never talk into someone's ear, never guess a number.

| Path | p50 | p90 | How measured |
|---|---|---|---|
| Caller → agent, real phone, network included | **1.36 s** | 1.52 s (slowest of 5) | Twilio two-channel recording, call 12; call 13 gave 1.28–1.36 s |
| Agent → caller, not cached | **1.89 s** | 2.47 s (slowest of 3) | Robot call, real Sarvam. From the agent's *first word*, so it overlaps the agent still talking. Add ~0.45 s of network |
| Agent → caller, stock phrase from the cache | about 1 s | not enough turns yet | One run ("Thank you." in 0.98 s). Cache hits are reported apart |
| Agent → caller, before 3 Dec | 1.75 s | 3.94 s (slowest of 6) | Call 10, from the agent going quiet; one translate stall |

Honest limits: runs so far have only a handful of turns, so the p90 column is the slowest turn, not a true 90th percentile. The new agent → caller figures are from a robot call and have **not yet been measured on a recorded two-person call**; that is the next test.

| | |
|---|---|
| Real Bolna hand-off | Works end to end: summary webhook → transfer → live translation; the call reached Crossline 5.7 s after the summary |
| Languages | **10 Indian languages** (Hindi, Telugu, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia); Telugu, Hindi and Tamil tested end to end |
| Spoken numbers | **8 / 8** right in robot tests, and 546 and 567 right on real voices. Sentences with a number, money, date or name are never sent early or served from the phrase cache on a near match |
| Tests | **358**, all with fake providers (free), CI on every push |


## How a hand-off works
1. The caller talks to **Bolna's AI agent** and asks for a person.
2. **Bolna sends Crossline a summary** of the call (pre-call webhook) and **transfers** the call to Crossline's **Twilio** number.
3. **Crossline answers**, picks the caller's language from the summary, plays "please wait" in that language, and **phones the English-speaking agent**.
4. The agent hears the summary in English, then the two talk. Every sentence is translated when the speaker pauses and spoken on the other line.
5. If the caller switches language, the replies switch too. When either hangs up, the other side is hung up.

[Run a real call](docs/run-a-real-call.md)

## How a sentence is translated
```
caller's phone ─ Twilio Media Stream (WebSocket, 8 kHz μ-law, 20 ms frames)
  → PhoneLeg: decode, echo guard, resample to 16 kHz
  → TurnDetector: sentence over after 0.5 s of quiet (work starts at 0.2 s)
  → Sarvam Saaras: speech → English text (one step) + the language it heard
  → Sarvam Bulbul: English voice, streamed back as phone audio
  → agent's PhoneLeg: 20 ms frames + a mark → Twilio → agent's phone
```
The other direction adds one step: **sarvam-translate** turns the agent's English into the caller's language (~0.65 s). It replaced Mayura on 3 Dec, whose colloquial style mixed in English and dropped words. To make up for the extra step, the agent's side works **clause by clause**:
- the agent's speech is streamed to Saaras realtime, and a finished sentence is translated **before the agent stops talking** (REST is the fallback);
- a sentence with a number, money, a date or a name waits for the final transcript, so it is never guessed early;
- **12 common lines and the approved openings** are made ahead of time; a cache hit plays almost at once, and is reported apart from the rest.

**What makes it fast:** a one-step speech-to-English model, a streamed voice (first audio in ~0.25 s whatever the length), an early start 0.3 s before the turn officially ends, clause-by-clause replies, a translation re-sent if it stalls for 1 s, and one warm HTTPS connection to Sarvam.

**What makes it work on real phones:**
- an **echo guard**, so the phone hearing its own speaker never cuts off a translation;
- a **room-noise check** on the agent's side: sound 15 dB below the agent's voice is ignored;
- **barge-in**: real speech (0.3 s, not a blip) over a translation stops it, and drops the rest of that reply; each call counts these overlaps;
- **no talking into someone's ear**: a translation waits (up to 5 s) until the listener finishes their sentence;
- **marks**, so Crossline knows what each person has actually heard;
- a **hold message** and clean hang-ups when someone doesn't answer;
- **Twilio's webhook signatures** are checked, so nobody can fake a call.

## Inside Crossline
| Module | Job |
|---|---|
| `app.py` | FastAPI: Bolna and Twilio webhooks, the call-audio WebSocket, the browser agent console |
| `bridge.py` | One call between two people: hold message, briefing, two interpreters, language, hang-ups |
| `interpreter.py` | One per direction: sentences in order, early start, streamed voice, per-stage timings |
| `pipeline/chained.py` | Speech-to-text → translate → text-to-speech (translation skipped when already English) |
| `pipeline/partials.py`, `clauses.py` | Sentences read from streaming speech-to-text before the agent stops; whole clauses only, sensitive ones wait |
| `providers/cache.py`, `providers/hedge.py` | Stock phrases made ahead; a stalled translation re-sent after 1 s |
| `providers/sarvam_stream.py` | Saaras realtime WebSocket for the agent's speech |
| `gaps.py` | Measures real silence from Twilio's two-channel recordings |
| `turn/` | Voice activity and end-of-turn detection |
| `telephony/` | Twilio stream protocol, phone leg, REST client, signatures, browser tokens |
| `providers/` | Interfaces for each step, Sarvam implementations, fakes for tests, a registry |
| `languages.py`, `messages.py` | Following the caller's language; hold messages in every language |
| `audio/` | μ-law codec, WAV, streaming resampler |

## Tech stack
**Python** (asyncio) · **FastAPI** + uvicorn · websockets · httpx · numpy + soxr · **Twilio** (Programmable Voice, Media Streams, Voice SDK) · **Sarvam AI** (Saaras v4 REST and realtime, sarvam-translate, Bulbul v4 Flash) · **Bolna** (Transfer Call, pre-call webhook) · pytest · ruff · uv · GitHub Actions · Next.js (website)

## Run it
Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).
```bash
git clone https://github.com/mujeebmasi/crossline && cd crossline
uv sync
uv run pytest                                   # 358 tests, fake providers: free, no keys
uv run python scripts/robot_call.py --fake      # a two-person call between two robot phones, free
```
With a Sarvam key in `.env` (see [.env.example](.env.example)):
```bash
uv run python -m crossline.demo --say "నా ఆర్డర్ ఇంకా రాలేదు" --source te --target en   # one sentence, about ₹1
uv run python scripts/robot_call.py --caller-language ta                            # robot call in Tamil, a few rupees
```
Real phone calls (Twilio + ngrok: one phone, two phones, or a phone and the browser agent console), and the Bolna transfer set-up: [docs/run-a-real-call.md](docs/run-a-real-call.md).

## Deploy
- **Server:** [Render](https://render.com) Blueprint (`render.yaml`): New → Blueprint → this repo, then enter the secrets it asks for. Point your Twilio number's voice webhook at `https://<service>.onrender.com/twilio/voice`. On the free plan, open `/health` a minute before a call to wake it.
- **Website:** Vercel, root directory `web/`, deployed on every push to `main`.
- **Server redeploys only when server code changes** (`src/`, `pyproject.toml`, `uv.lock`): a redeploy restarts the server and drops calls in progress, so scripts, tests, docs and the website never trigger one.

## Design choices
- **A chained pipeline, not one speech-to-speech model:** every step is visible, timed and swappable, and numbers stay exact.
- **English as the hub:** a one-step model from any Indian language into English, and 20 directions to test instead of 110.
- **Hub and spoke:** Bolna, Twilio and Sarvam only talk to Crossline, so any one can be replaced by a setting.
- **Measure first:** every sentence logs each stage's time, and every call logs p50/p90.
- **Tests never spend money:** fake providers, simulated Twilio streams, robot calls before real ones.

## Production notes
Today it's one server (Render, free plan, Singapore) with no database, because each call is self-contained. For production:
- host it in Mumbai, near Sarvam and the callers;
- use **Redis** for state shared between servers (Bolna's summaries);
- use **Postgres** for companies, agents and call records;
- keep secrets in a secrets manager;
- add a shared secret to Bolna's pre-transfer webhook (today only Twilio's webhooks are verified);
- route agents through the company's queue (e.g. Twilio TaskRouter or its contact-centre software);
- mask phone numbers in logs.

## Roadmap
- A recorded two-person call to measure the new agent → caller path at the ear.
- Clause by clause on the caller's side too (harder: Telugu puts the verb last).
- "Voice-over": each side hears the other's real voice quietly, so the people part of the wait isn't dead air.
- A smarter end-of-turn model to shrink the 0.5 s wait; native-speaker checks for the 7 untested languages; a deploy in Mumbai.

## License
MIT
