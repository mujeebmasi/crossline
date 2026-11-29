"""Providers are chosen by name; mistakes fail loudly with a helpful message."""

import pytest

from crossline.providers import fake  # noqa: F401  (registers the fake providers)
from crossline.providers.base import SpeechToText
from crossline.providers.registry import available, create, register


def test_create_by_name():
    stt = create("stt", "fake", text="hello")
    assert isinstance(stt, SpeechToText) and stt.name == "fake" and stt.text == "hello"


def test_unknown_name_lists_known_providers():
    with pytest.raises(ValueError, match="known: fake"):
        create("stt", "nope")


def test_unknown_kind_is_rejected():
    with pytest.raises(ValueError):
        register("speech", "x")


def test_class_must_match_the_kind():
    with pytest.raises(TypeError):
        register("stt", "wrong")(object)


def test_duplicate_names_are_rejected():
    with pytest.raises(ValueError, match="already registered"):
        register("stt", "fake")(type(create("stt", "fake")))


def test_available_lists_registered_names():
    assert "fake" in available("translator")
