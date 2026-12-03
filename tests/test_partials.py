"""Clauses read from streaming partial text, translated before the speaker finishes.

Sequences are from a real Saaras realtime session on call 14's audio ("Thank you.
I can see order 567."): partials grow, flip back ("Thank you." -> "Thank"), reset
to "", drift on numbers ("five, six, s") and sometimes cover only the tail ("I
can"). A sentence is committed only when it is finished (a following word proves
the speaker moved on) and two updates in a row agree on it.
"""

from crossline.pipeline.partials import PartialClauses


def feed(partials: list[str]) -> tuple[PartialClauses, list[str]]:
    clauses, said = PartialClauses(), []
    for text in partials:
        said += clauses.update(text)
    return clauses, said


REAL = [  # in order, as Saaras sent them
    "",
    "Thank",
    "Thank you",
    "Thank you.",
    "Thank you.",
    "Thank",
    "Thank you",
    "Thank you.",
    "Thank you.",
    "Thank you. I",
    "Thank you. I can",
    "Thank you. I can see",
    "Thank you. I can see",
    "Thank you. I",
    "Thank you. I can see order five, six,",
    "Thank you. I can see order five, six, s",
]


def test_a_finished_sentence_is_committed_once_two_updates_agree_and_more_follows():
    clauses, said = feed(REAL)
    assert said == ["Thank you."]


def test_a_sentence_with_nothing_after_it_yet_is_not_committed():
    _, said = feed(["Thank you.", "Thank you.", "Thank you."])
    assert said == []  # the speaker may still be saying "Thank you for waiting"


def test_one_update_is_not_enough():
    _, said = feed(["Thank you. I"])
    assert said == []


def test_numbers_split_by_commas_are_never_committed_early():
    _, said = feed(["Your order number is five, six,", "Your order number is five, six, seven"])
    assert said == []


def test_half_a_clause_is_never_committed_even_with_a_full_stop():
    _, said = feed(["This is Mujib from. Cart", "This is Mujib from. Cart support"])
    assert said == []


def test_a_partial_covering_only_the_tail_is_ignored():
    _, said = feed(["Thank you. I can", "Thank you. I can see", "I can", "I can see order"])
    assert said == ["Thank you."]


def test_two_sentences_are_committed_one_after_the_other():
    _, said = feed(
        [
            "Sorry about that. Can",
            "Sorry about that. Can you",
            "Sorry about that. Can you tell me your order number? I",
            "Sorry about that. Can you tell me your order number? I will",
        ]
    )
    assert said == ["Sorry about that.", "Can you tell me your order number?"]


def test_the_final_text_loses_what_was_already_said():
    clauses, _ = feed(REAL)
    assert clauses.remainder("Thank you. I can see order 567.") == "I can see order 567."


def test_the_final_text_is_trimmed_even_when_it_spells_the_said_part_differently():
    clauses, _ = feed(["Okay. Hello", "Okay. Hello, this"])
    assert clauses.remainder("Okay, hello, this is Mujeeb from QuickKart support.") == (
        "hello, this is Mujeeb from QuickKart support."
    )


def test_with_nothing_said_early_the_final_text_is_kept_whole():
    assert PartialClauses().remainder("How much did you pay?") == "How much did you pay?"


# Senior review: partial-text clauses go early only without a digit, date, name or
# currency; anything with one waits for the final transcript, where drift can't reach.
import pytest  # noqa: E402


@pytest.mark.parametrize(
    "sentence",
    [
        "Your order 567 is ready.",
        "It will arrive by six.",
        "You paid ₹250.",
        "It comes tomorrow.",
        "This is Mujib from QuickKart.",
    ],
)
def test_a_sentence_with_a_number_money_date_or_name_waits_for_the_final_text(sentence):
    _, said = feed([f"{sentence} Is", f"{sentence} Is that"])
    assert said == []


def test_nothing_after_such_a_sentence_jumps_ahead_of_it():
    _, said = feed(
        [
            "Your order 567 is ready. Thank you. Is",
            "Your order 567 is ready. Thank you. Is that",
        ]
    )
    assert said == []  # "Thank you." must not be heard before the order number


def test_the_final_text_is_kept_whole_when_nothing_went_early():
    clauses, _ = feed(["It will arrive by six. Is", "It will arrive by six. Is that"])
    assert clauses.remainder("It will arrive by six. Is that okay?") == (
        "It will arrive by six. Is that okay?"
    )
