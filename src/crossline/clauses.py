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
