"""Does a piece of text end a clause, so it can be translated on its own?"""

import re

# A piece ending on one of these stopped mid-clause, whatever its punctuation
# (Saaras wrote "this is Mujib from." for a piece cut before "QuickKart support").
# Not pronouns: "Sorry about that.", "Thank you.", "I will check it." end clauses.
_DANGLING = set(
    "a an the and or but so because if to of for from with by at in on into about as than "
    "my your our their his her its which who whose when where while "
    "is are was were be been will would can could should shall may might must do does did "
    "not very just also".split()
)


def clause_end(text: str) -> bool:
    """Does this text end a clause, so it can be translated on its own?"""
    text = text.rstrip()
    if not text or text[-1] not in ".?!,;:":
        return False  # no punctuation: they were still in the middle of it
    words = re.findall(r"[\w']+", text.lower())
    return bool(words) and words[-1] not in _DANGLING


# Words a translation must never get wrong, so they're never guessed at: never taken
# from a near-miss in the phrase cache, never translated from unstable streaming
# partials (senior review: "QuickKart" vs "QuickCard" puts the wrong company in the
# caller's ear; partials drift on numbers: "five, six, s").
_NUMBER_WORDS = set(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty "
    "sixty seventy eighty ninety hundred thousand lakh lakhs crore crores million "
    "half quarter double triple first second third fourth fifth".split()
)
_MONEY_WORDS = set("rs inr rupee rupees paise dollar dollars usd euro euros".split())
_DATE_WORDS = set(
    "today tomorrow yesterday tonight morning afternoon evening night noon midnight am pm "
    "o'clock monday tuesday wednesday thursday friday saturday sunday january february "
    "march april may june july august september october november december".split()
)
_CURRENCY = set("₹$€£")


def _words(text: str) -> list[tuple[str, bool]]:
    """(word, starts a sentence) for each word."""
    found, start = [], True
    for match in re.finditer(r"[\w'₹$€£]+|[.?!]", text):
        token = match.group()
        if token in ".?!":
            start = True
            continue
        found.append((token, start))
        start = False
    return found


def _sensitive(word: str, sentence_start: bool) -> bool:
    lower = word.casefold()
    if any(c.isdigit() for c in word) or any(c in _CURRENCY for c in word):
        return True
    if lower in _NUMBER_WORDS or lower in _MONEY_WORDS or lower in _DATE_WORDS:
        return True
    # A capital mid-sentence is a name: a person, a company, a place ("I" isn't).
    return (
        word[:1].isupper()
        and not sentence_start
        and lower not in {"i", "i'm", "i'll", "i've", "i'd"}
    )


def has_sensitive(text: str) -> bool:
    """Does the text hold a number, money, a date or a name?"""
    return any(_sensitive(word, start) for word, start in _words(text))


def differs_in_sensitive(a: str, b: str) -> bool:
    """Do two near-identical texts differ in a number, money, a date or a name?"""
    from difflib import SequenceMatcher

    words_a, words_b = _words(a), _words(b)
    matcher = SequenceMatcher(
        None, [w.casefold() for w, _ in words_a], [w.casefold() for w, _ in words_b]
    )
    for tag, a0, a1, b0, b1 in matcher.get_opcodes():
        if tag == "equal":
            continue
        changed = words_a[a0:a1] + words_b[b0:b1]
        if any(_sensitive(word, start) for word, start in changed):
            return True
    return False
