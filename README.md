# Crossline

[![CI](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml/badge.svg)](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![Tests: 358](https://img.shields.io/badge/tests-358%20passing-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

**A live phone interpreter for the moment an AI voice agent hands a caller to a human.**
The caller keeps speaking their Indian language. The support agent hears English and replies in English.

**Website:** [crossline-jet.vercel.app](https://crossline-jet.vercel.app) shows where the wait goes, what p50 and p90 mean, and the hand-off step by step.

![How Crossline works](assets/architecture.png)

## The problem
Voice AI agents like [Bolna](https://www.bolna.ai)'s answer customer calls in Indian languages, but some calls still need a person. When the AI transfers the call and that person doesn't speak the caller's language, the hand-off breaks. Support teams can't staff every language on every shift.

**Crossline joins the call at the transfer and translates both ways, live, on an ordinary phone call.** Before the two are connected, the agent hears the AI's summary of the call in English. Neither side installs anything.

## Results

### Where the wait goes
On a two-person call (call 14, both sides recorded), each person waited **9.7 to 11.3 s** for an answer. About **3.5 s** of that was Crossline and the phone network, in both directions. The other **6 to 8 s was the people**: hearing the translation, thinking and speaking. Any interpreter has that part.

So the design goes after what the machine controls: start translating before the speaker stops, never talk into someone's ear, and never guess a number.

### Speed
Each figure is the silence before the other person hears the first translated word.

| Path | p50 | p90 | How it was measured |
|---|---|---|---|
| Caller → agent, real phone, network included | **1.36 s** | 1.52 s | Twilio two-channel recording, call 12 (5 sentences); call 13: 1.28–1.36 s |
| Agent → caller, not cached | **1.89 s** | 2.47 s | Robot call, real Sarvam models (3 replies). Counted from the agent's *first word*, because replies are translated while the agent is still talking. A real call adds ~0.45 s of network |
| Agent → caller, stock phrase from the cache | ~1 s | – | One run ("Thank you." in 0.98 s). Cache hits are reported apart from everything else |
| Agent → caller, before 3 Dec | 1.75 s | 3.94 s | Call 10 (6 sentences), from the agent going quiet; one translation stalled |

**p50** is the middle sentence: half were faster, half slower, so it's the usual wait. **p90** is the time 90% of sentences beat, so it's the bad wait. The average isn't used, because one stall drags it away from every real sentence.

**Honest limits.** Each run has only 3 to 6 sentences, so the p90 column is really the slowest sentence. The new agent → caller path has been measured with robot callers, not yet on a recorded call between two people. That's the next test.

### What works
| | |
|---|---|
| Real Bolna hand-off | Works end to end: summary webhook → transfer → live translation. The call reached Crossline 5.7 s after Bolna's summary |
| Two people, two phones | Both directions on the cloud server (calls 10 and 14) |
| Languages | **10 Indian languages**: Hindi, Telugu, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia. Telugu tested on real calls; Hindi and Tamil on robot calls |
| Spoken numbers | **8 of 8** in robot tests; 546 and 567 right on real voices. A sentence with a number, money, a date or a name is never translated early or taken from the cache on a near match |
| Tests | **358**, all with fake providers: free, no keys, run on every push |

## How a hand-off works
These steps match the diagram on the [website](https://crossline-jet.vercel.app).

1. **The caller asks Bolna's AI agent for a person.**
2. **Bolna sends Crossline a webhook** (`POST /bolna/pre-transfer`) with the call summary and the caller's number. Crossline keeps it for up to 2 minutes.
3. **Bolna transfers the call** to Crossline's Twilio number.
4. **Twilio tells Crossline a call has arrived** (`POST /twilio/voice`, signature-checked). Crossline matches the summary by caller number.
5. **Crossline replies with TwiML** asking for the call's live audio over a WebSocket. From here every word passes through Crossline.
6. **At the same moment, Crossline calls the agent** through Twilio's REST API.
7. **The caller hears "please wait" in their language.** Anything they say on hold is kept and translated once the agent joins.
8. **Twilio rings the agent** (phone or browser) for up to 30 s. If nobody answers, the caller is told and the call ends cleanly.
9. **The agent hears the summary in English.** Then the two talk, each in their own language. If the caller switches language, the replies follow. When one side hangs up, so does the other.

## How a sentence is translated
**Caller → agent** (two steps):
```
caller's phone → Twilio Media Stream (WebSocket, 8 kHz μ-law, 20 ms frames)
  → PhoneLeg: decode, echo guard, resample to 16 kHz
  → TurnDetector: sentence over after 0.5 s of quiet (work starts at 0.2 s)
  → Sarvam Saaras: speech → English text in one step, plus the language it heard
  → Sarvam Bulbul: English voice, streamed back as phone audio
  → agent's PhoneLeg → Twilio → agent's phone
```

**Agent → caller** (three steps): Saaras writes down the English, **sarvam-translate** turns it into the caller's language (~0.65 s), and Bulbul speaks it. To make up for the extra step, the agent's side works **clause by clause**:
- the agent's speech streams to Saaras realtime, and a finished sentence is translated **before the agent stops talking** (REST is the fallback);
- the first piece is cut at a 150 ms pause, later ones at 180 ms, and half clauses are held back;
- a sentence with a number, money, a date or a name waits for the final transcript;
- 12 common lines and the approved openings are prepared ahead, so they play almost at once.

sarvam-translate replaced Mayura on 3 Dec: Mayura's colloquial style mixed in English and dropped words ("Of course" vanished on call 14).

**What makes it fast:** speech straight to English on the caller's side, a streamed voice (first audio in ~0.25 s whatever the length), an early start 0.3 s before the turn officially ends, clause-by-clause replies, a translation re-sent if it stalls for 1 s, and one warm HTTPS connection to Sarvam.

## What makes it work on real phones
Each of these came from a real call going wrong:
- **Echo guard:** the phone hearing its own speaker never cuts off a translation.
- **Room-noise check** on the agent's side: sound 15 dB below the agent's voice is ignored (laptop-mic noise once became fake words).
- **Barge-in:** a second of real speech over a translation stops it and drops the rest of that reply. A short "haan", "okay" or cough lets it play on (call 16: short words cut replies off). Each call counts these overlaps.
- **Mid-sentence pauses:** if the caller starts again within a second, before the last piece's translation has played, both pieces are translated as one sentence. On call 16, "Ah, four days." and "If the order comes first, I will not refund." were split at a pause and each lost its meaning.
- **No talking into someone's ear:** a translation waits, up to 5 s, until the listener finishes their sentence.
- **Marks:** Crossline knows what each person has actually heard.
- **Hold message and clean hang-ups** when someone doesn't answer.
- **Twilio webhook signatures** are checked, so nobody can fake a call.

## Inside Crossline
| Module | Job |
|---|---|
| `app.py` | FastAPI: Bolna and Twilio webhooks, the call-audio WebSocket, the browser agent console |
| `bridge.py` | One conversation: hold message, briefing, two interpreters, language, hang-ups |
| `interpreter.py` | One per direction: sentences in order, early start, streamed voice, per-stage timings |
| `briefings.py` | Bolna's summaries, matched to the arriving call by caller number |
| `pipeline/chained.py` | Speech-to-text → translate → text-to-speech (translation skipped when already English) |
| `pipeline/partials.py`, `clauses.py` | Sentences taken from streaming speech-to-text before the agent stops; whole clauses only |
| `providers/` | One interface per step; Sarvam implementations, the realtime stream, the phrase cache, the stall re-send, fakes for tests |
| `turn/` | Voice activity and end-of-turn detection |
| `telephony/` | Twilio stream protocol, phone leg, REST client, signatures, browser tokens |
| `languages.py`, `messages.py` | Following the caller's language; hold messages in every language |
| `audio/` | μ-law codec, WAV, streaming resampler |
| `gaps.py` | Measures real silence from Twilio's two-channel recordings |

## Tech stack
**Python** (asyncio) · **FastAPI** + uvicorn · websockets · httpx · numpy + soxr · **Twilio** (Programmable Voice, Media Streams, Voice SDK) · **Sarvam AI** (Saaras v4 REST and realtime, sarvam-translate, Bulbul v4 Flash) · **Bolna** (Transfer Call, pre-call webhook) · pytest · ruff · uv · GitHub Actions · Render · Next.js on Vercel (website)

## Run it
Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).

**Free, no keys:**
```bash
git clone https://github.com/mujeebmasi/crossline && cd crossline
uv sync
uv run pytest                                    # 358 tests with fake providers
uv run python scripts/robot_call.py --fake       # two robot phones talk through Crossline
```

**With a Sarvam key** in `.env` (copy [.env.example](.env.example)):
```bash
uv run python -m crossline.demo --say "నా ఆర్డర్ ఇంకా రాలేదు" --source te --target en   # one sentence, about ₹1
uv run python scripts/robot_call.py --clauses --streaming                           # robot call with the live settings
uv run python scripts/robot_call.py --caller-language ta                            # a Tamil caller
uv run python scripts/check_providers.py                                            # one real request to every Sarvam API, before a deploy
```

**Real phone calls** need a Twilio number and a public address for the server (the Render deploy below, or ngrok). One-phone demo: point the number's voice webhook at `/twilio/voice` and call it. Two-person calls: set the `CROSSLINE_TWILIO_*`, `CROSSLINE_AGENT_NUMBER` and `CROSSLINE_ADMIN_TOKEN` lines in `.env`, then `POST /bridge/start`. Add `"record": true` and measure the call afterwards with `uv run python scripts/measure_call.py <call SID>`.

## Deploy
- **Server:** [Render](https://render.com) Blueprint (`render.yaml`, which also holds the live call settings). New → Blueprint → this repo, then enter the secrets it asks for. Point your Twilio number's voice webhook at `https://<service>.onrender.com/twilio/voice`. On the free plan, open `/health` a minute before a call to wake it; it also shows the running commit.
- **Website:** Vercel, root directory `web/`, deployed on every push to `main`.
- **The server redeploys only when server code changes** (`src/`, `pyproject.toml`, `uv.lock`). A redeploy drops calls in progress, so docs, scripts and the website never trigger one.

## Design choices
- **A chained pipeline, not one speech-to-speech model:** every step is visible, timed and swappable, and numbers stay exact.
- **English as the hub:** one model from any Indian language into English, and 20 directions to test instead of 110.
- **Hub and spoke:** Bolna, Twilio and Sarvam only talk to Crossline, so any one can be swapped by a setting.
- **Measure first:** every sentence logs each stage's time, every call logs p50/p90, and recorded calls are measured at Twilio.
- **Tests never spend money:** fake providers, simulated Twilio streams, robot calls before real ones.

## Known limits
- The new agent → caller speed comes from robot calls; a recorded two-person call hasn't confirmed it yet.
- Short runs: p90 figures are the slowest of 3 to 6 sentences.
- Bolna's pre-transfer webhook isn't authenticated yet; only Twilio's webhooks are verified.
- Short Telugu words with two readings sometimes come out wrong. "ఆరు గంటల లోపు" (by six o'clock) became "within six hours", and on a 4 Dec test "లేదా" (or) was heard as "లేదు" (there is no), turning "Has it reduced, or is the latency still the same?" into "…If there is no latency, it is still the same." Speech goes to English in one Saaras step, so Crossline never sees the Telugu words. Splitting it into two steps would expose them, but adds ~0.7 s to every sentence.
- 7 of the 10 languages haven't been on a call yet.
- One server in Singapore, state in memory, on Render's free plan, which sleeps after 15 minutes. The Twilio number is American, so audio goes India → US → Singapore and back.

## Production notes
- Host in Mumbai, near Sarvam and the callers, with an Indian number.
- **Redis** for state shared between servers (Bolna's summaries); **Postgres** for companies, agents and call records.
- A shared secret on Bolna's webhook; secrets in a secrets manager; phone numbers masked in logs.
- Route agents through the company's queue (Twilio TaskRouter or its contact-centre software).

## Roadmap
- A recorded two-person call to measure the new agent → caller path at the ear.
- Clause by clause on the caller's side too (harder: Telugu puts the verb last).
- "Voice-over": each side hears the other's real voice quietly, so the people part of the wait isn't dead air.
- A smarter end-of-turn model to shrink the 0.5 s wait; native-speaker checks for the 7 untested languages.

## License
MIT
