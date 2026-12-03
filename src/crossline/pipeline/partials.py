"""Clauses read from streaming speech-to-text, before the speaker finishes.

Saaras realtime sends partial text as the agent speaks. A sentence in it can be
translated straight away, instead of after the whole reply, once it is surely
finished: a word after its full stop shows the speaker moved on, and two updates
in a row agree on it (partials flip back and forth: "Thank you." -> "Thank" ->
"Thank you."). Only full stops, question and exclamation marks end a sentence here:
commas also split numbers ("five, six, seven"). The clause guard still applies,
since a full stop can follow half a clause ("this is Mujib from.").

Only sentences without a number, money, a date or a name go early: partials drift
on exactly those ("five, six, s"), so such a sentence, and everything after it,
waits for the final text (senior review).

When the final text arrives, what was already said is cut off its front.
"""

import re

from crossline.clauses import clause_end, has_sensitive

_SENTENCE_END = re.compile(r"[.?!]$")


def _norm(word: str) -> str:
    return re.sub(r"[^\w]", "", word.casefold())


class PartialClauses:
    """One utterance's partials in, finished sentences out."""

    def __init__(self) -> None:
        self.said: list[str] = []  # sentences committed so far, in order
        self._said_words: list[str] = []  # their words, normalised
        self._candidate: list[str] | None = None  # last update's next sentence
        # A sentence with a number, money, a date or a name waits for the final text
        # (partials drift on exactly those), and nothing after it may go before it.
        self._blocked = False

    def update(self, partial: str) -> list[str]:
        """Sentences that are now surely finished (usually none)."""
        if self._blocked:
            return []
        words = partial.split()
        done = len(self._said_words)
        if [_norm(w) for w in words[:done]] != self._said_words:
            self._candidate = None  # only the tail, or rewritten: no use
            return []
        rest = words[done:]
        end = next(
            (i + 1 for i, w in enumerate(rest[:-1]) if _SENTENCE_END.search(w)), None
        )  # a sentence with at least one word after it
        if end is None:
            self._candidate = None
            return []
        candidate = rest[:end]
        if has_sensitive(" ".join(candidate)):
            self._blocked = True
            return []
        agreed = self._candidate is not None and [_norm(w) for w in candidate] == [
            _norm(w) for w in self._candidate
        ]
        self._candidate = candidate
        sentence = " ".join(candidate)
        if not agreed or not clause_end(sentence):
            return []
        self.said.append(sentence)
        self._said_words += [_norm(w) for w in candidate]
        self._candidate = None
        return [sentence]

    def remainder(self, final: str) -> str:
        """The final text without what was already said."""
        if not self._said_words:
            return final.strip()
        words = final.split()
        n = len(self._said_words)
        if [_norm(w) for w in words[:n]] != self._said_words:
            # Spelled differently: find where the said part's last words end.
            tail = self._said_words[-min(3, n) :]
            normed = [_norm(w) for w in words]
            for start in range(0, min(len(words), n + 3) - len(tail) + 1):
                if normed[start : start + len(tail)] == tail:
                    n = start + len(tail)
                    break
        return " ".join(words[n:])
