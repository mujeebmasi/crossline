"""Transfer summaries waiting for their call.

An AI agent (for example Bolna, via the Transfer Call tool's pre-call webhook)
sends a summary just before it transfers the caller. On a transfer, the call
usually arrives showing the AI agent's number, not the caller's, so a summary
is matched by caller number when one was given, otherwise by timing: the most
recent summary that is still fresh.
"""

import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Briefing:
    text: str
    caller_number: str | None
    received_at: float


class BriefingStore:
    def __init__(self, max_age_s: float = 120.0, clock=time.monotonic) -> None:
        self.max_age_s, self._clock = max_age_s, clock
        self._items: list[Briefing] = []

    def put(self, text: str, caller_number: str | None = None) -> None:
        self._items.append(Briefing(text, caller_number, self._clock()))

    def take(self, caller_number: str | None = None) -> str | None:
        """Remove and return the best briefing for an arriving call, or None."""
        now = self._clock()
        self._items = [b for b in self._items if now - b.received_at <= self.max_age_s]
        match = next(
            (
                b
                for b in reversed(self._items)
                if caller_number and b.caller_number == caller_number
            ),
            None,
        )
        if match is None:
            match = next((b for b in reversed(self._items) if b.caller_number is None), None)
        if match is None and self._items:
            match = self._items[-1]
        if match is not None:
            self._items.remove(match)
            return match.text
        return None


def briefing_from_webhook(body: dict) -> tuple[str | None, str | None]:
    """Build (briefing text, caller number) from a transfer webhook body.

    Bolna's pre-call webhook sends its whole execution record (seen on a real
    transfer): `reason` and `summary` in the agent's language, and the caller's
    number as `user_number`. Other names are accepted for other platforms.
    """
    reason = (body.get("reason") or body.get("transfer_reason") or "").strip().rstrip(".")
    summary = (body.get("summary") or body.get("conversation_summary") or "").strip()
    parts = [p for p in (f"Reason: {reason}." if reason else "", summary) if p]
    caller = body.get("user_number") or body.get("caller_number") or None
    return (" ".join(parts) or None), caller
