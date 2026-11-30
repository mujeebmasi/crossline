"""Shared test setup."""

import os

import pytest

# Settings and provider keys that a developer's .env may set. The app loads
# .env when it is imported, so remove them for every test: tests use the fake
# providers and never call paid APIs.
LOCAL_ENV_PREFIXES = ("CROSSLINE_", "SARVAM_")


@pytest.fixture(autouse=True)
def no_local_env(monkeypatch):
    for name in list(os.environ):
        if name.startswith(LOCAL_ENV_PREFIXES):
            monkeypatch.delenv(name)
