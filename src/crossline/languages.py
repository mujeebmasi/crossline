"""Which language each call speaks to the caller in.

Crossline follows the caller: a call starts in the language of Bolna's summary
(Bolna writes it in the caller's language) and switches when the caller clearly
speaks another Indian language. The agent always hears English.
"""

import logging

log = logging.getLogger("crossline.languages")

# Sarvam's Indian languages (our short codes): speech, translation and a voice.
INDIAN = ("hi", "bn", "ta", "te", "kn", "ml", "mr", "gu", "pa", "od")

# A turn shorter than this ("haan", "ok") is too short to trust its language.
MIN_SWITCH_SPEECH_MS = 1000

# Unicode blocks of Indian scripts -> the language most callers write in them.
_SCRIPTS = [
    (0x0900, 0x097F, "hi"),  # Devanagari (Hindi, Marathi)
    (0x0980, 0x09FF, "bn"),
    (0x0A00, 0x0A7F, "pa"),
    (0x0A80, 0x0AFF, "gu"),
    (0x0B00, 0x0B7F, "od"),
    (0x0B80, 0x0BFF, "ta"),
    (0x0C00, 0x0C7F, "te"),
    (0x0C80, 0x0CFF, "kn"),
    (0x0D00, 0x0D7F, "ml"),
]


def script_language(text: str) -> str | None:
    """The language of the first Indian-script letter in `text`, or None (e.g. English)."""
    for char in text:
        code = ord(char)
        for start, end, language in _SCRIPTS:
            if start <= code <= end:
                return language
    return None


class CallLanguage:
    """The language a call speaks to the caller in.

    `follow=False` keeps `default` for the whole call (the old, fixed behaviour).
    """

    def __init__(self, default: str, hint: str | None = None, follow: bool = True) -> None:
        self.follow = follow
        start = script_language(hint) if follow and hint else None
        self.current = start if start in INDIAN else default

    def heard(self, language: str | None, speech_ms: float) -> bool:
        """The caller spoke a turn in `language`. Returns True if the call switched."""
        if not self.follow or language not in INDIAN or language == self.current:
            return False
        if speech_ms < MIN_SWITCH_SPEECH_MS:
            return False
        log.info("caller language %s -> %s", self.current, language)
        self.current = language
        return True
