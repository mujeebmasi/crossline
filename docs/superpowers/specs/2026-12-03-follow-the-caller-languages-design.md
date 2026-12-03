# Follow the caller: more languages (design)

## Why
Crossline only replies in Telugu today. Bolna's customers serve callers in many
Indian languages, so Crossline should reply in whatever language the caller
speaks, with no setup per language.

## Goals
- Callers in any of Sarvam's 10 Indian languages: Hindi, Bengali, Tamil, Telugu,
  Kannada, Malayalam, Marathi, Gujarati, Punjabi, Odia.
- Crossline picks the caller's language by itself and replies in it.
- The hold and "nobody's available" messages are in the caller's language too.

## Non-goals
- An agent who speaks something other than English (the agent stays English).
- Languages outside Sarvam's list (Urdu is heard, but replies can't be spoken).

## Anti-goals (would be a failure even if it "works")
- A caller's "OK" or "thank you" flipping the replies into English.
- Slower turns: deciding the language must add no extra API call to a turn.

## Approaches considered
- **A. Follow the caller (chosen):** start from the language of Bolna's summary,
  then switch whenever the caller speaks another Indian language. No setup and
  copes with mixing.
- B. One language per phone number or setting: simple, but setup per language.
- C. Bolna says the language: depends on a webhook field Bolna may not send.

## Design
1. **What was said, as well as what came out.** `Transcript` gets a `detected`
   field: Sarvam's `language_code` from every speech-to-text reply, translate
   mode included (it's already in the response; today it is thrown away).
2. **The call's language.** Each bridge keeps the caller's language:
   - starts as the script of Bolna's summary (Telugu letters mean Telugu,
     Tamil letters mean Tamil), else `CROSSLINE_SOURCE_LANGUAGE`;
   - switches when a caller turn of at least 1 s is detected in another of the
     10 Indian languages. English and unknown detections never switch it.
   - The agent-to-caller pipeline's target is set from it, so the next reply
     goes out in the new language. A log line records each switch.
3. **Voices.** One Bulbul v4 Flash voice per language (from Sarvam's voice list,
   customer or conversation styles where there is one). Malayalam and Odia have
   no v4 Flash voice, so those two use Bulbul v3, automatically.
4. **Fixed messages.** Written once in English. Telugu (the current text) and
   Hindi are written out by hand; the other languages are translated by Mayura
   the first time they're needed and kept in memory. Native speakers should check
   them.
5. **Settings.** `CROSSLINE_SOURCE_LANGUAGE` becomes the default caller language.
   Following the caller needs `CROSSLINE_DETECT_CALLER_LANGUAGE=true` (already set);
   with it off, the language stays fixed as today.

## Testing
- Fakes: detection carried through, switching rules (1 s minimum, no English
  switch), starting language from the summary, the voice table and v3 fallback,
  messages translated once and cached.
- One paid robot call with a Hindi caller and a Tamil caller (a few rupees of
  Sarvam, asked first).

## Left to the builder
- Exact voice names per language, taken from Sarvam's list.
- Where the language state lives (bridge or a small class), as long as both
  interpreters read the same one.
