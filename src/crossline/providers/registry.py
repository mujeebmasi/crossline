"""Look providers up by kind and name, so settings can choose them."""

from typing import Any

from crossline.providers.base import SpeechToText, TextToSpeech, Translator

_KINDS: dict[str, type] = {"stt": SpeechToText, "translator": Translator, "tts": TextToSpeech}
_REGISTRY: dict[str, dict[str, type]] = {kind: {} for kind in _KINDS}


def register(kind: str, name: str):
    """Class decorator: @register("stt", "sarvam")."""
    if kind not in _KINDS:
        raise ValueError(f"unknown provider kind {kind!r}")

    def decorator(cls: type) -> type:
        if not issubclass(cls, _KINDS[kind]):
            raise TypeError(f"{cls.__name__} is not a {_KINDS[kind].__name__}")
        if name in _REGISTRY[kind]:
            raise ValueError(f"{kind} provider {name!r} is already registered")
        cls.name = name
        _REGISTRY[kind][name] = cls
        return cls

    return decorator


def create(kind: str, name: str, **settings: Any):
    try:
        cls = _REGISTRY[kind][name]
    except KeyError:
        known = ", ".join(sorted(_REGISTRY.get(kind, {}))) or "none"
        raise ValueError(f"no {kind} provider {name!r} (known: {known})") from None
    return cls(**settings)


def available(kind: str) -> list[str]:
    return sorted(_REGISTRY[kind])
