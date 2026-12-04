"""Fixed messages Crossline says itself, in the caller's language.

Telugu and Hindi are written out by hand (native speakers: please check them).
Any other language is translated from the English the first time it's needed,
then kept for every later call.
"""

import logging

from crossline.providers.base import ProviderError, Translator

log = logging.getLogger("crossline.messages")

# While the agent's phone rings.
HOLD_EN = "Please wait, we are connecting you to our team."
HOLD_WRITTEN = {
    "te": "దయచేసి వేచి ఉండండి, మిమ్మల్ని మా బృందంతో కలుపుతున్నాము.",
    "hi": "कृपया प्रतीक्षा करें, हम आपको हमारी टीम से जोड़ रहे हैं।",
}

# Said to the caller once per turn, the moment they finish: the wait for the
# agent's answer has an owner (senior review). Kept under 1.5 s.
ACK_EN = "One moment."
ACK_WRITTEN = {
    "te": "ఒక్క క్షణం.",
    "hi": "एक पल।",
}

# When the agent is busy or doesn't answer; then the call ends.
UNAVAILABLE_EN = "Sorry, nobody is available right now. We will call you back."
UNAVAILABLE_WRITTEN = {
    "te": "క్షమించండి, ప్రస్తుతం ఎవరూ అందుబాటులో లేరు. మేము మీకు తిరిగి కాల్ చేస్తాము.",
    "hi": "क्षमा करें, अभी कोई उपलब्ध नहीं है। हम आपको वापस कॉल करेंगे।",
}


class Messages:
    """One message in every caller language."""

    def __init__(
        self,
        english: str,
        written: dict[str, str] | None = None,
        translator: Translator | None = None,
        translate: bool = True,
    ) -> None:
        self.english = english
        self._known = {"en": english, **(written or {})}
        self.translator, self.translate = translator, translate

    @classmethod
    def fixed(cls, text: str) -> "Messages":
        """The same text whatever the language (already in the caller's language)."""
        return cls(text, translate=False)

    async def get(self, language: str) -> str:
        if not self.translate:
            return self.english
        if language in self._known:
            return self._known[language]
        if self.translator is None:
            return self.english
        try:
            text = await self.translator.translate(self.english, "en", language)
        except ProviderError as exc:
            log.warning("couldn't translate a message into %s: %s", language, exc)
            return self.english  # said in English this time; tried again next call
        self._known[language] = text
        return text
