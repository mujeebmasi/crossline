# Follow the caller (more languages) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Crossline replies to the caller in whatever of Sarvam's 10 Indian languages they speak; the agent stays English.

**Architecture:** Speech-to-text reports the language it heard (`Transcript.detected`). Each bridge keeps a `CallLanguage` (starts from the script of Bolna's summary, switches on a caller turn of at least 1 s in another Indian language) and sets the agent-to-caller pipeline's target from it. Fixed messages come from a `Messages` object: hand-written Telugu and Hindi, the rest translated once by Mayura and cached. Bulbul v4 Flash gets a voice per language; Malayalam and Odia use Bulbul v3.

**Tech Stack:** Python 3.14, FastAPI, pytest (fakes, httpx.MockTransport), ruff, uv.

**Spec:** `docs/superpowers/specs/2026-12-03-follow-the-caller-languages-design.md`

## Global Constraints
- Indian languages: `hi bn ta te kn ml mr gu pa od` (our short codes; Sarvam's are `xx-IN`).
- Switch only on a turn with `speech_ms >= 1000`, only to one of those 10; never to English or unknown.
- No extra API call per turn: the language comes from the speech-to-text reply already made.
- `CROSSLINE_DETECT_CALLER_LANGUAGE=false` keeps today's fixed-language behaviour.
- Commits as the user, no Claude lines; one commit per task; push after each.

## Review Focus
- A short "OK"/"thank you" detected as English: no switch (Task 2 test).
- A summary in English or empty: start language is the default (Task 2 test).
- Mayura fails while translating a fixed message: the caller still hears something (English) and the call goes on (Task 3 test).
- A plain string passed as a hold message (old callers, tests): spoken as is, no translation (Task 3 test).
- Language switch while a reply is being made: that reply finishes; the next one uses the new language (by construction: target read per turn).

---

### Task 1: Speech-to-text reports the language it heard
**Files:** Modify `src/crossline/providers/base.py` (Transcript), `src/crossline/providers/sarvam.py` (SarvamSpeechToText.transcribe), `src/crossline/providers/fake.py` (FakeSpeechToText), `src/crossline/pipeline/chained.py` (TurnResult). Test: `tests/test_sarvam.py`, `tests/test_chained_pipeline.py`.

**Produces:** `Transcript.detected: str | None = None`; `TurnResult.detected: str | None = None` (copied from the transcript); `FakeSpeechToText(text=..., delay_s=..., detected: str | None = None)`.

- [ ] Test `test_translate_mode_reports_the_language_it_heard`: mock Sarvam returns `{"transcript": "My order", "language_code": "ta-IN"}` in translate mode → `Transcript(text="My order", language="en", detected="ta")`.
- [ ] Test `test_understood_turn_carries_the_detected_language`: pipeline with `FakeSpeechToText(detected="hi")` → `result.detected == "hi"`.
- [ ] Implement; run `uv run pytest -q`; commit "Report the language speech-to-text heard".

### Task 2: The call's language
**Files:** Create `src/crossline/languages.py`; move `_SCRIPTS`/`script_language` there from `bridge.py` (bridge imports it back, so `bridge.script_language` still works). Test: `tests/test_languages.py`.

**Produces:** `INDIAN: tuple[str, ...]`; `script_language(text) -> str | None`; `class CallLanguage(default: str, hint: str | None = None, follow: bool = True)` with `.current: str` and `heard(language: str | None, speech_ms: float) -> bool` (True when it switched).

- [ ] Tests: starts from a Tamil-script hint (`"ஆர்டர் தாமதம்"` → `"ta"`); English or no hint → default; switches on `heard("hi", 1200)`; ignores `heard("hi", 600)`, `heard("en", 3000)`, `heard(None, 3000)`, `heard("ur", 3000)`; `follow=False` never switches.
- [ ] Implement; tests pass; commit "Keep each call's caller language".

### Task 3: Fixed messages in the caller's language
**Files:** Create `src/crossline/messages.py`. Test: `tests/test_messages.py`.

**Produces:** `class Messages(english: str, written: dict[str, str] | None = None, translator: Translator | None = None)`, `async get(language: str) -> str`; `Messages.fixed(text) -> Messages` (same text for every language, never translated); constants `HOLD_EN`, `HOLD_WRITTEN` (te: the current Telugu text, hi: "कृपया प्रतीक्षा करें, हम आपको हमारी टीम से जोड़ रहे हैं।"), `UNAVAILABLE_EN`, `UNAVAILABLE_WRITTEN` (te: current text, hi: "क्षमा करें, अभी कोई उपलब्ध नहीं है। हम आपको वापस कॉल करेंगे।").

- [ ] Tests: written language returned without translating; other language translated once and cached (translator called once for two `get("ta")`); `"en"` returns English; translator error → English, not cached; `fixed` returns its text for any language.
- [ ] Implement; commit "Hold messages in any caller language".

### Task 4: Voices per language
**Files:** Modify `src/crossline/providers/sarvam.py` (SarvamFlashTextToSpeech). Test: `tests/test_sarvam.py` / `tests/test_tts_stream.py`.

- [ ] `voices`: te `kavitha_te_conversation`, hi `ritu_hi_customer`, ta `aravind_ta_ads`, kn `chaitra_kn_narration`, mr `ishita_mr_conversational`, gu `bhavik_gu_conversation`, bn `arnab_bn_conversation`, pa `anand_pa_customer` (English unchanged: Sarvam's default).
- [ ] `ml` and `od`: payload uses `model="bulbul:v3"` and no speaker (no v4 Flash voices).
- [ ] Tests on the request payload for `ta` (speaker) and `ml` (v3, no speaker); commit "A voice for each caller language".

### Task 5: Wire it into the bridge and app
**Files:** Modify `src/crossline/bridge.py`, `src/crossline/interpreter.py`, `src/crossline/app.py`, `src/crossline/config.py`, `.env.example`. Test: `tests/test_bridge.py`, `tests/test_app.py`.

**Consumes:** Tasks 1–3. **Produces:** `Interpreter(..., on_understood: Callable[[TurnResult, TurnEnded], None] | None = None)` called after understanding each turn; `Bridge(..., language: CallLanguage | None = None)`, hold/unavailable accept `str | Messages | None`.

- [ ] Settings: `hold_message` / `unavailable_message` default to `HOLD_EN` / `UNAVAILABLE_EN` (English; the app uses the written tables only when they are the defaults; any other text is translated like the rest).
- [ ] Bridge: hold and unavailable spoken via `await messages.get(language.current)` in that language; caller interpreter's `on_understood` feeds `language.heard(result.detected, turn.speech_ms)`, and on a switch sets `agent_to_caller.target` (and logs "caller language te -> ta").
- [ ] App: `CallLanguage(settings.source_language, hint=briefing, follow=settings.detect_caller_language)`; the agent-to-caller pipeline starts with that language as target; one `Messages` per kind for the whole app (cache shared across calls).
- [ ] Tests: Tamil summary → hold message asked for in `ta` and agent replies spoken in `ta`; a Hindi caller turn of 1.2 s switches later replies to `hi`; detect off → stays `te`; existing tests still pass.
- [ ] Commit "Follow the caller's language".

### Task 6: Prove it, then show it
- [ ] `scripts/robot_call.py --caller-language hi|ta`: caller sentences and summary in that language (asked before running: a few rupees of Sarvam).
- [ ] README, website copy ("10 Indian languages"), notes; commit and push.
