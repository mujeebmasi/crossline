"""Each call follows the caller's language: it starts from the script of Bolna's
summary and switches when the caller clearly speaks another Indian language."""

from crossline.languages import INDIAN, CallLanguage, script_language


def test_the_ten_indian_languages():
    assert set(INDIAN) == {"hi", "bn", "ta", "te", "kn", "ml", "mr", "gu", "pa", "od"}


def test_script_language_reads_the_first_indian_letter():
    assert script_language("Order ఆలస్యం") == "te"
    assert script_language("ஆர்டர் தாமதம்") == "ta"
    assert script_language("Order is late") is None


def test_starts_from_the_language_of_bolnas_summary():
    assert CallLanguage("te", hint="வாடிக்கையாளர் ஆர்டர் தாமதம் பற்றி புகார்").current == "ta"


def test_starts_from_the_default_without_an_indian_summary():
    assert CallLanguage("te", hint="Customer's order is late.").current == "te"
    assert CallLanguage("te", hint=None).current == "te"
    assert CallLanguage("te", hint="").current == "te"


def test_switches_when_the_caller_clearly_speaks_another_indian_language():
    lang = CallLanguage("te")
    assert lang.heard("hi", 1200) is True
    assert lang.current == "hi"
    assert lang.heard("hi", 1500) is False  # already Hindi


def test_short_words_english_and_unknown_never_switch():
    lang = CallLanguage("te")
    assert lang.heard("hi", 600) is False  # "haan", too short to be sure
    assert lang.heard("en", 3000) is False  # "okay, thank you"
    assert lang.heard(None, 3000) is False
    assert lang.heard("ur", 3000) is False  # heard, but no voice to reply in
    assert lang.current == "te"


def test_a_fixed_language_never_switches():
    lang = CallLanguage("te", hint="ஆர்டர்", follow=False)
    assert lang.current == "te"
    assert lang.heard("hi", 5000) is False
    assert lang.current == "te"
