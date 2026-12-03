"""Sarvam AI providers: Saaras speech-to-text, translation and Bulbul text-to-speech.

API reference: https://docs.sarvam.ai/api-reference
Auth is the `api-subscription-key` header. When the key is injected by a proxy
(as in a cloud environment), leave `api_key` unset and no header is sent.
"""

import base64
import json
import os
from collections.abc import AsyncIterator

import httpx

from crossline.audio.wav import pcm16_to_wav, wav_to_pcm16
from crossline.providers.base import (
    PHONE_RATE,
    ProviderError,
    Speech,
    SpeechToText,
    TextToSpeech,
    Transcript,
    Translator,
)
from crossline.providers.registry import register

BASE_URL = "https://api.sarvam.ai"

# Our short language codes -> Sarvam's BCP-47 codes.
LANGUAGE_CODES = {
    "en": "en-IN",
    "hi": "hi-IN",
    "te": "te-IN",
    "ta": "ta-IN",
    "kn": "kn-IN",
    "ml": "ml-IN",
    "mr": "mr-IN",
    "bn": "bn-IN",
    "gu": "gu-IN",
    "pa": "pa-IN",
    "od": "od-IN",
}


def _short_language(sarvam_code: str | None) -> str | None:
    """ "hi-IN" -> "hi" (None if Sarvam detected nothing or something we don't know)."""
    return next((short for short, full in LANGUAGE_CODES.items() if full == sarvam_code), None)


def sarvam_language(code: str) -> str:
    if code == "auto":
        return "unknown"
    try:
        return LANGUAGE_CODES[code]
    except KeyError:
        raise ValueError(f"Sarvam doesn't support language {code!r}") from None


_shared_client: "_SarvamClient | None" = None


def _client(**settings) -> "_SarvamClient":
    """One shared HTTP connection pool for all Sarvam providers in this process, so
    calls reuse a warm connection instead of paying a new handshake each time.
    Custom settings (tests, other keys or URLs) get their own client."""
    global _shared_client
    if settings:
        return _SarvamClient(**settings)
    if _shared_client is None:
        _shared_client = _SarvamClient()
    return _shared_client


class _SarvamClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = BASE_URL,
        timeout_s: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        key = api_key if api_key is not None else os.environ.get("SARVAM_API_KEY")
        headers = {"api-subscription-key": key} if key else {}
        # Keep idle connections for a minute (httpx's default is 5 s): on a call each
        # person speaks every ~10 s, so a 5 s limit meant a new TLS handshake for
        # almost every request.
        limits = httpx.Limits(max_keepalive_connections=10, keepalive_expiry=60.0)
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers=headers,
            timeout=timeout_s,
            transport=transport,
            limits=limits,
        )

    async def warm(self) -> None:
        """Open (or refresh) a pooled connection with a request Sarvam doesn't bill."""
        try:
            await self._http.head("/", timeout=5.0)
        except httpx.HTTPError:
            pass  # only a head start; the real request will connect on its own

    async def stream_bytes(self, path: str, **kwargs) -> AsyncIterator[bytes]:
        """POST and yield the response body as it arrives (chunked audio)."""
        try:
            async with self._http.stream("POST", path, **kwargs) as response:
                if response.status_code != 200:
                    body = await response.aread()
                    try:
                        message = json.loads(body)["error"]["message"]
                    except (ValueError, KeyError, TypeError):
                        message = body[:200].decode(errors="replace") or "no details"
                    raise ProviderError("sarvam", message, response.status_code)
                kind = response.headers.get("content-type", "")
                if kind and not kind.startswith(("audio/", "application/octet-stream")):
                    # JSON or text instead of audio would play as loud noise.
                    raise ProviderError("sarvam", f"streaming reply is not audio ({kind})")
                async for chunk in response.aiter_bytes():
                    if chunk:
                        yield chunk
        except httpx.HTTPError as exc:
            raise ProviderError("sarvam", f"request to {path} failed: {exc}") from exc

    async def post(self, path: str, **kwargs) -> dict:
        try:
            response = await self._http.post(path, **kwargs)
        except httpx.HTTPError as exc:
            raise ProviderError("sarvam", f"request to {path} failed: {exc}") from exc
        if response.status_code != 200:
            try:
                message = response.json()["error"]["message"]
            except (ValueError, KeyError, TypeError):
                message = response.text[:200] or "no details"
            raise ProviderError("sarvam", message, response.status_code)
        return response.json()

    async def aclose(self) -> None:
        await self._http.aclose()


@register("stt", "sarvam")
class SarvamSpeechToText(SpeechToText):
    """Saaras speech-to-text. With mode="translate", Saaras returns English text
    directly, so the pipeline can skip its separate translation step."""

    mode = "transcribe"

    def __init__(self, model: str = "saaras:v4", keyterms: list[str] | None = None, **client):
        self.model, self.keyterms = model, keyterms or []
        self._client = _client(**client)

    async def warm(self) -> None:
        await self._client.warm()

    async def transcribe(self, pcm16: bytes, sample_rate: int, language: str) -> Transcript:
        data = {
            "model": self.model,
            "mode": self.mode,
            "language_code": sarvam_language(language),
        }
        if self.keyterms:
            # One form field holding a JSON array (Sarvam rejects repeated fields); up to 50.
            data["keyterms"] = json.dumps(self.keyterms[:50], ensure_ascii=False)
        files = {"file": ("audio.wav", pcm16_to_wav(pcm16, sample_rate), "audio/wav")}
        body = await self._client.post("/speech-to-text", data=data, files=files)
        if self.mode == "translate":
            output_language = "en"
        elif language == "auto":  # Sarvam detected it: report what was actually said
            output_language = _short_language(body.get("language_code")) or "auto"
        else:
            output_language = language
        return Transcript(
            text=body.get("transcript") or "",
            language=output_language,
            detected=_short_language(body.get("language_code")),
        )


@register("stt", "sarvam-translate")
class SarvamSpeechTranslate(SarvamSpeechToText):
    """Saaras in translate mode: Indian-language speech in, English text out."""

    mode = "translate"


@register("translator", "sarvam")
class SarvamTranslator(Translator):
    def __init__(self, model: str = "mayura:v1", mode: str = "modern-colloquial", **client):
        self.model, self.mode = model, mode
        self._client = _client(**client)

    async def warm(self) -> None:
        await self._client.warm()

    async def translate(self, text, source, target, context=None) -> str:
        # Sarvam's translate API takes one text; context is not used here.
        body = await self._client.post(
            "/translate",
            json={
                "input": text,
                "source_language_code": sarvam_language(source),
                "target_language_code": sarvam_language(target),
                "model": self.model,
                "mode": self.mode,
            },
        )
        return body["translated_text"]


@register("translator", "sarvam-translate")
class SarvamTranslateModel(SarvamTranslator):
    """Sarvam's newer translator (sarvam-translate:v1, formal style only). On call
    14's lines it was more accurate than Mayura's colloquial style ("six in the
    evening", "of course" kept; little English mixed in) and as fast (~0.65 s)."""

    def __init__(self, model: str = "sarvam-translate:v1", mode: str = "formal", **client):
        super().__init__(model=model, mode=mode, **client)


@register("tts", "sarvam")
class SarvamTextToSpeech(TextToSpeech):
    def __init__(
        self,
        model: str = "bulbul:v3",
        speaker: str | None = None,
        sample_rate: int = 16000,
        pace: float = 1.0,
        **client,
    ):
        self.model, self.speaker, self.sample_rate, self.pace = model, speaker, sample_rate, pace
        self._client = _client(**client)

    voices: dict[str, str] = {}  # language -> speaker, used when no speaker is given

    async def warm(self) -> None:
        await self._client.warm()

    def _payload(self, text: str, language: str, sample_rate: int) -> dict:
        payload = {
            "text": text,
            "language_code": sarvam_language(language),
            "model": self.model,
            "speech_sample_rate": sample_rate,
            "pace": self.pace,
        }
        speaker = self.speaker or self.voices.get(language)
        if speaker:
            payload["speaker"] = speaker
        return payload

    async def stream(self, text: str, language: str) -> AsyncIterator[bytes]:
        """Sarvam's streaming endpoint, asked for phone audio (8 kHz mu-law) so each
        piece can go straight to the call without conversion."""
        payload = self._payload(text, language, PHONE_RATE) | {"output_audio_codec": "mulaw"}
        async for chunk in self._client.stream_bytes("/text-to-speech/stream", json=payload):
            yield chunk

    async def synthesize(self, text: str, language: str) -> Speech:
        payload = self._payload(text, language, self.sample_rate)
        body = await self._client.post("/text-to-speech", json=payload)
        wav = b"".join(base64.b64decode(chunk) for chunk in body["audios"])
        pcm16, rate = wav_to_pcm16(wav)
        return Speech(pcm16=pcm16, sample_rate=rate)


@register("tts", "sarvam-flash")
class SarvamFlashTextToSpeech(SarvamTextToSpeech):
    """Bulbul v4 Flash: faster first audio and a third cheaper than v3 (Sarvam's
    figures). Its voices have their own names; v3 names like "shubh" don't work."""

    # One voice per caller language, from Sarvam's v4 Flash list (conversation or
    # customer-care styles where there is one). English: Sarvam's default voice.
    voices = {
        "te": "kavitha_te_conversation",
        "hi": "ritu_hi_customer",
        "ta": "aravind_ta_ads",
        "kn": "chaitra_kn_narration",
        "mr": "ishita_mr_conversational",
        "gu": "bhavik_gu_conversation",
        "bn": "arnab_bn_conversation",
        "pa": "anand_pa_customer",
    }
    # v4 Flash has no voices for these yet: they are spoken by Bulbul v3.
    v3_languages = {"ml", "od"}

    def __init__(self, model: str = "bulbul:v4-flash", **settings):
        super().__init__(model=model, **settings)

    def _payload(self, text: str, language: str, sample_rate: int) -> dict:
        payload = super()._payload(text, language, sample_rate)
        if language in self.v3_languages:
            payload["model"] = "bulbul:v3"
            payload.pop("speaker", None)
        return payload
