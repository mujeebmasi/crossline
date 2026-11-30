"""Tests must never pick up a developer's real .env: that would call paid APIs
(Sarvam, Twilio) instead of the fake providers."""

import crossline.app  # noqa: F401  (importing the app loads .env, if there is one)
from crossline.config import Settings


def test_tests_never_see_the_local_env():
    settings = Settings(_env_file=None)
    assert settings.stt == "fake" and settings.tts == "fake"
    assert settings.public_url is None and settings.twilio_account_sid is None
