# Crossline

**Live translated handoff from voice AI agents to human agents.**

When a voice AI agent (for example a [Bolna](https://www.bolna.ai) agent)
transfers a Telugu or Hindi caller to a human who only speaks English,
Crossline briefs the human from the agent's transfer summary, then translates
both ways, live, on the phone.

```
Caller ⇄ Voice AI agent (Telugu)
   │ transfer + summary
   ▼
Caller ⇄ Crossline ⇄ Human agent (English)
```

> Status: early development. Built in Python, with swappable speech-to-text,
> translation and text-to-speech providers.

## Why
On a transfer, the AI agent leaves the call. If the human doesn't speak the
caller's language, the handoff fails. Indian support teams can't staff every
language on every shift.

## License
MIT
