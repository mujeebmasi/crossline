# Run a real call

Run Crossline on your laptop, give it a public address with ngrok, and let
Twilio send calls to it. Or skip the laptop: the same server runs on Render
(see [Deploy](../README.md#deploy)); use its `https://<service>.onrender.com`
address wherever this guide says `<your-ngrok>`, and open `/health` first to
wake it. Ways to test:

- **A. One phone (demo):** call your Twilio number and hear your own words translated back.
- **A2. One phone, called by Crossline:** `POST /bridge/start` with `"demo": true` (step 4A).
- **B. Two phones (the bridge):** Crossline phones you (the "caller") and a
  friend (the "agent") and translates both ways. Best for testing from India,
  because you don't pay for an international call.

## What you need
- Python 3.12+ and [uv](https://docs.astral.sh/uv/)
- A **Sarvam** API key with credits
- A **Twilio** account (the free trial works) with one phone number
- **ngrok** (free account) to give your laptop a public https address

## 1. Install
```bash
git clone https://github.com/mujeebmasi/crossline && cd crossline
uv sync
cp .env.example .env    # then edit .env; never commit it
```
In `.env`, set at least `SARVAM_API_KEY` and the `CROSSLINE_STT/TRANSLATOR/TTS`
lines. Quick check that Sarvam works (costs about ₹1):
```bash
uv run python -m crossline.demo --say "నా ఆర్డర్ ఇంకా రాలేదు" --source te --target en
```

## 2. Start the server and ngrok
In one terminal:
```bash
uv run uvicorn crossline.app:app --port 8000
```
In a second terminal:
```bash
ngrok http 8000
```
Copy the `https://...ngrok-free.app` address into `CROSSLINE_PUBLIC_URL` in
`.env`, then restart the server. Check: open `https://<your-ngrok>/health`.

## 3. Twilio set-up
1. In the Twilio console, note your **Account SID**, **Auth Token** and your
   **Twilio phone number**, and put them in `.env`.
2. **Trial accounts can only call verified numbers.** Add your phone and your
   friend's phone under *Phone Numbers → Verified Caller IDs*.
3. **Trial calls play a short Twilio message first** and may ask you to press a
   key before Crossline starts. That's normal on a trial.
4. For test A, set your number's *A call comes in* webhook to
   `https://<your-ngrok>/twilio/voice` (HTTP POST).

## 4A. One-phone demo
Leave `CROSSLINE_AGENT_NUMBER` empty (so bridge mode is off), restart, and call
your Twilio number. Speak a Telugu sentence, pause, and you'll hear it in English.

Or let Crossline call you, capped at 2 minutes (needs the bridge settings from 4B):
```bash
curl -X POST https://<your-ngrok>/bridge/start   -H "Content-Type: application/json"   -H "X-Crossline-Token: <your admin token>"   -d '{"caller_number": "+91<your number>", "demo": true, "record": true}'
```

## 4B. Two-phone bridge
Fill in all the `CROSSLINE_TWILIO_*` lines, `CROSSLINE_AGENT_NUMBER` (your
friend) and `CROSSLINE_ADMIN_TOKEN`, then restart. Start a bridged call:
```bash
curl -X POST https://<your-ngrok>/bridge/start \
  -H "Content-Type: application/json" \
  -H "X-Crossline-Token: <your admin token>" \
  -d '{"caller_number": "+91<your number>", "briefing": "Test call: the customer says their order is late."}'
```
Both phones ring. You speak Telugu; your friend hears English. Your friend
speaks English; you hear Telugu. Your friend hears the briefing first.

## 4C. One phone + a laptop (browser agent console)
No second phone? The agent can answer in a browser instead.
1. In the Twilio Console, create an API key (Account → API keys & tokens →
   Standard). Put its SID and secret in `.env` as `CROSSLINE_TWILIO_API_KEY_SID`
   and `CROSSLINE_TWILIO_API_KEY_SECRET`.
2. Set `CROSSLINE_AGENT_NUMBER=client:agent` and `CROSSLINE_ADMIN_TOKEN`, then restart.
3. Open `https://<your-ngrok>/agent`, type the admin token and click **Go online**
   (allow the microphone). **Wear headphones.**
4. Start a call with the `curl` command from 4B (your phone is the caller), or
   let a Bolna transfer arrive. The browser rings: click **Answer**.

You speak Telugu into the phone and English into the laptop (or ask someone to
take one side). The browser leg costs about $0.004/min.

## 5. With a Bolna agent
In your Bolna agent's **Transfer Call** tool:
- destination: your Twilio number;
- pre-call webhook URL: `https://<your-ngrok>/bolna/pre-transfer`.

Bolna's webhook sends its whole call record; Crossline reads `summary`,
`reason` and `user_number` from it, and translates the summary into the agent's
language (Bolna writes it in the caller's language).

**Set the agent's Telephony Provider to Twilio** (Agent → Calling). On Bolna's
default Indian line (Vobiz) the transfer to a US Twilio number fails with
"Invalid number"; from Twilio it works (tested 1 Dec 2026).

Bolna sends the summary, then transfers the caller to your Twilio number, and
Crossline rings the agent (phone or browser) with the summary as a briefing.

## 6. Measure a call
Add `"record": true` to `POST /bridge/start` (or set `CROSSLINE_RECORD_CALLS=true`).
Twilio records each leg in two channels: what that person said, and what they heard.
Then, with the call's SID from the Twilio console or the server log:
```bash
uv run python scripts/measure_call.py CA0123...
```
It prints, for every sentence, the silence before the reply, at Twilio's servers
(the US network included, the handset's own leg not). On a two-person call, run it
on both legs: the other leg's listening and talking time is the people's share of
the wait; the rest is Crossline and the network. The server log adds each stage's
time and p50/p90 per direction.

**Use a phone or a headset for the agent, not a laptop mic:** room noise on a
laptop mic once became fake words (call 14).

## What it costs (roughly)
- Sarvam: a few rupees per test call (well under the ₹0.5 a sentence first guessed).
- Twilio: about $0.054 a minute per Indian phone leg; the browser leg about $0.004 a minute. Recordings are free to download.

## If something goes wrong
| Symptom | Likely cause |
|---|---|
| Call connects, then silence | `CROSSLINE_PUBLIC_URL` doesn't match the current ngrok address (it changes on restart) |
| `Provider error: sarvam: No credits available` in the server log | Sarvam account has no credits |
| `Provider error ... invalid credentials` | Wrong or missing `SARVAM_API_KEY` |
| Twilio error "number is not verified" | Verify the number in the Twilio console (trial accounts) |
| Translation cuts in while you're still talking | You paused for more than 0.5 s; pause settings can be tuned |
| Caller hears "no one is available" and the call ends | The agent didn't answer within `CROSSLINE_RING_TIMEOUT_S` (30 s), was busy, or the call failed; the server log says which |
