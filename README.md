# Crossline

[![CI](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml/badge.svg)](https://github.com/mujeebmasi/crossline/actions/workflows/ci.yml)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)
![Tests: 382](https://img.shields.io/badge/tests-382%20passing-brightgreen)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

**A live phone interpreter for the moment an AI voice agent hands a caller to a human.**
The caller keeps speaking their Indian language. The support agent hears English and replies in English.

**Website:** [crossline-jet.vercel.app](https://crossline-jet.vercel.app) shows where the wait goes, what p50 and p90 mean, and the hand-off step by step.

### Demo: a real call, from the caller's side (1:44)
[![A real call: the caller waits while the agent hears the English and answers](assets/demo-poster.jpg)](https://crossline-jet.vercel.app/crossline-demo.mp4)

You hear only what the caller heard on his phone: his Telugu, the wait, and the Telugu answer. Nothing is cut. While he waits, the screen shows the agent's side, with Crossline's time for each step from the server log. Made-up order details; two lines show the call script's wording, because the server log for that minute wasn't saved.

![How Crossline works](assets/architecture.png)

## The problem
Voice AI agents like [Bolna](https://www.bolna.ai)'s answer customer calls in Indian languages, but some calls still need a person. When the AI transfers the call and that person doesn't speak the caller's language, the hand-off breaks. Support teams can't staff every language on every shift.

**Crossline joins the call at the transfer and translates both ways, live, on an ordinary phone call.** Before the two are connected, the agent hears the AI's summary of the call in English. Neither side installs anything.

## Results

### Where the wait goes
On a recorded call between two people (call 17), the caller waited **about 8.4 s at his ear** for each answer (7.4 to 9.6 s). On call 14, before the latest fixes, it was 10 to 12 s.

| Part of each wait | Time |
|---|---|
| Crossline, both directions | **1.3 s** (a cached reply) to **2.3 s** (a live one) |
| Phone network: India → Twilio (US) → server (Singapore) → back, plus the handset | ~1.3 s |
| People: hearing the translation, thinking, speaking | **~5 s** |

The handset's share (~0.66 s there and back) was measured by lining up the caller's own phone recording with Twilio's. Any interpreter has the people part.

So the design goes after what the machine controls: start translating before the speaker stops, never talk into someone's ear, and never guess a number.

### Speed
Each figure is the silence before the other person hears the first translated word.

| Path | p50 | p90 | How it was measured |
|---|---|---|---|
| Caller → agent (call 17) | **0.94 s** | 0.99 s | Server, from the caller going quiet; 5 sentences |
| Caller → agent, network included (call 12) | 1.36 s | 1.52 s | Twilio two-channel recording, 5 sentences; call 13: 1.28–1.36 s |
| Agent → caller, live translation (call 17) | **1.35 s** | 2.26 s | Server, from the end of each piece of the agent's reply, translated while they kept talking. The slowest was a Sarvam stall, re-sent after 1 s |
| Agent → caller, stock phrase from the cache (call 17) | **0.32 s** | – | 5 of 12 pieces. They hit the cache because the agent followed a script; free wording hits it less |
| Agent → caller, before 3 Dec (call 10) | 1.75 s | 3.94 s | Server, from the agent going quiet; one translation stalled |

**p50** is the middle sentence: half were faster, half slower, so it's the usual wait. **p90** is the time 90% of sentences beat, so it's the bad wait. The average isn't used, because one stall drags it away from every real sentence.

**Honest limits.** Each run has only 5 to 12 sentences, so the p90 column is really the slowest one. Call 17 followed a script, which helped the cache; an unscripted call will have fewer 0.3 s replies. The agent's own wait for the caller's answers is still about 10 s: that side isn't translated clause by clause yet.

### What works
| | |
|---|---|
| Real Bolna hand-off | Works end to end: summary webhook → transfer → live translation. The call reached Crossline 5.7 s after Bolna's summary |
| Two people, two phones | Both directions on the cloud server (calls 10, 14, 16 and 17) |
| Languages | **10 Indian languages**: Hindi, Telugu, Tamil, Kannada, Malayalam, Marathi, Bengali, Gujarati, Punjabi, Odia. Telugu tested on real calls; Hindi and Tamil on robot calls |
| Spoken numbers | **8 of 8** in robot tests; 546 and 567 right on real voices. A sentence with a number, money, a date or a name is never translated early or taken from the cache on a near match |
| Tests | **382**, all with fake providers: free, no keys, run on every push |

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
- **Mid-sentence pauses:** the first piece of a caller's turn always goes out at once, since their clock starts when they stop. A later piece is held 350 ms, and if the caller carries on in that time, it's joined to what comes next and translated as one sentence. On call 16, "Ah, four days." and "If the order comes first, I will not refund." were split at a pause and each lost its meaning; a split right after the first piece can still happen, as the price of a fast first answer.
- **No talking into someone's ear:** a translation waits, up to 5 s, until the listener finishes their sentence.
- **"One moment":** when the caller finishes a turn, they hear a short cached "ఒక్క క్షణం" in their own language, so the wait for the agent's answer has an owner instead of being dead air. Once per turn, under 1.5 s, never over a reply already on its way, and it stops the instant the caller speaks again.
- **Marks:** Crossline knows what each person has actually heard.
- **Hold message and clean hang-ups** when someone doesn't answer.
- **Twilio webhook signatures** are checked, so nobody can fake a call.
- **Bolna's webhook needs a shared secret.** Bolna sends it with no signature or custom headers, so the secret goes in the address Bolna calls (`/bolna/pre-transfer?secret=…`, set as `CROSSLINE_BOLNA_WEBHOOK_SECRET`). Without it, anyone who found the address could attach a forged summary to a live call.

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
uv run pytest                                    # 382 tests with fake providers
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
- Call 17's cache hits came from a scripted agent; free wording will be slower on those lines.
- Joining a sentence split by a mid-sentence pause is tested, but hasn't yet happened on a real call.
- Short runs: p90 figures are the slowest of 3 to 6 sentences.
- Bolna's webhook secret travels in the address, so it can show up in Bolna's request logs. A signed request (an HMAC header) would be better, if Bolna adds one.
- Short Telugu words with two readings sometimes come out wrong. "ఆరు గంటల లోపు" (by six o'clock) became "within six hours", and on a 4 Dec test "లేదా" (or) was heard as "లేదు" (there is no), turning "Has it reduced, or is the latency still the same?" into "…If there is no latency, it is still the same." Speech goes to English in one Saaras step, so Crossline never sees the Telugu words. Splitting it into two steps would expose them, but adds ~0.7 s to every sentence.
- 7 of the 10 languages haven't been on a call yet.
- One server in Singapore, state in memory, on Render's free plan, which sleeps after 15 minutes. The Twilio number is American, so audio goes India → US → Singapore and back.

## Production notes
- Host in Mumbai, near Sarvam and the callers, with an Indian number.
- **Redis** for state shared between servers (Bolna's summaries); **Postgres** for companies, agents and call records.
- Secrets in a secrets manager; phone numbers masked in logs.
- Route agents through the company's queue (Twilio TaskRouter or its contact-centre software).

## Roadmap
- **"One moment" turn rule:** start a new caller turn only after the agent has answered, not after a 1.5 s gap, so a hesitant caller who pauses to think between sentences doesn't hear it again.
- **Slow or hesitant callers:** learn each caller's pauses (wait longer for someone who keeps resuming after ~1 s), or a small model that judges from the words whether a sentence is finished.
- **Network:** measure a Mumbai server and an Indian phone number (Exotel, Plivo or Vobiz) against today's US Twilio number → Singapore server; about 1.3 s of each wait is network.
- **Clause by clause on the caller's side** (for accuracy more than speed; most Indian languages put the verb last).
- **Live English transcript for desktop agents,** as a panel inside the tool they already use (Bolna console or CRM); not for agents on handsets.
- **An unscripted recorded call,** to measure without the script's cache hits; native-speaker checks for the 7 untested languages.

## License
MIT
