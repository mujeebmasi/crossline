"""Sarvam providers send the documented requests and read the documented responses.

All calls go to a simulated Sarvam (httpx.MockTransport): no network, no cost.
"""

import base64
import json

import httpx
import pytest

from crossline.audio.wav import pcm16_to_wav
from crossline.providers import sarvam as sarvam_module
from crossline.providers.base import ProviderError
from crossline.providers.registry import create
from crossline.providers.sarvam import (
    SarvamSpeechToText,
    SarvamSpeechTranslate,
    SarvamTextToSpeech,
    SarvamTranslator,
    sarvam_language,
)


def _mock(handler):
    seen = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return httpx.MockTransport(wrapped), seen


async def test_stt_posts_wav_with_model_and_language():
    transport, seen = _mock(
        lambda r: httpx.Response(200, json={"transcript": "naa order raaledu", "request_id": "1"})
    )
    stt = SarvamSpeechToText(api_key="k", transport=transport, keyterms=["Zepto"])
    result = await stt.transcribe(b"\x01\x00" * 1600, 16000, "te")
    assert result.text == "naa order raaledu"
    request = seen[0]
    assert request.url.path == "/speech-to-text"
    assert request.headers["api-subscription-key"] == "k"
    body = request.content
    for expected in (b'name="model"', b"saaras:v4", b"te-IN", b"Zepto", b"RIFF", b"WAVE"):
        assert expected in body


async def test_translate_sends_sarvam_language_codes():
    transport, seen = _mock(
        lambda r: httpx.Response(200, json={"translated_text": "My order hasn't come"})
    )
    out = await SarvamTranslator(api_key="k", transport=transport).translate(
        "naa order raaledu", "te", "en"
    )
    assert out == "My order hasn't come"
    sent = json.loads(seen[0].content)
    assert sent["source_language_code"] == "te-IN" and sent["target_language_code"] == "en-IN"
    assert sent["model"] == "mayura:v1"


async def test_tts_decodes_base64_wav_audio():
    pcm = b"\x10\x00" * 800
    audio = base64.b64encode(pcm16_to_wav(pcm, 16000)).decode()
    transport, seen = _mock(lambda r: httpx.Response(200, json={"audios": [audio]}))
    speech = await SarvamTextToSpeech(api_key="k", transport=transport).synthesize("Hi", "en")
    assert speech.pcm16 == pcm and speech.sample_rate == 16000
    sent = json.loads(seen[0].content)
    assert sent["speech_sample_rate"] == 16000 and sent["language_code"] == "en-IN"


async def test_bulbul_v4_flash_uses_its_own_telugu_voice():
    pcm = b"\x10\x00" * 800
    audio = base64.b64encode(pcm16_to_wav(pcm, 16000)).decode()
    transport, seen = _mock(lambda r: httpx.Response(200, json={"audios": [audio]}))
    tts = create("tts", "sarvam-flash", api_key="k", transport=transport)
    await tts.synthesize("మీ ఆర్డర్ నంబర్ ఏమిటి?", "te")
    await tts.synthesize("What is your order number?", "en")
    telugu, english = (json.loads(r.content) for r in seen)
    assert telugu["model"] == "bulbul:v4-flash"
    assert telugu["speaker"] == "kavitha_te_conversation"  # v3 names don't work on v4 Flash
    assert "speaker" not in english  # Sarvam's default v4 voice speaks English


async def test_no_key_means_no_auth_header(monkeypatch):
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    transport, seen = _mock(lambda r: httpx.Response(200, json={"translated_text": "x"}))
    await SarvamTranslator(transport=transport).translate("a", "en", "hi")
    assert "api-subscription-key" not in seen[0].headers  # a proxy can inject it


async def test_errors_carry_sarvams_message_and_status():
    transport, _ = _mock(
        lambda r: httpx.Response(402, json={"error": {"message": "No credits available."}})
    )
    with pytest.raises(ProviderError, match="No credits available") as info:
        await SarvamTranslator(api_key="k", transport=transport).translate("a", "en", "te")
    assert info.value.status == 402


def test_language_codes():
    assert sarvam_language("te") == "te-IN" and sarvam_language("auto") == "unknown"
    with pytest.raises(ValueError):
        sarvam_language("xx")


async def test_translate_mode_returns_english_and_sends_mode():
    transport, seen = _mock(lambda r: httpx.Response(200, json={"transcript": "Order not here"}))
    stt = SarvamSpeechTranslate(api_key="k", transport=transport)
    result = await stt.transcribe(b"\x01\x00" * 1600, 16000, "te")
    assert result.text == "Order not here" and result.language == "en"
    assert b'name="mode"' in seen[0].content and b"translate" in seen[0].content


async def test_default_providers_share_one_warm_client(monkeypatch):
    monkeypatch.setattr(sarvam_module, "_shared_client", None)
    a, b = SarvamTranslator(), SarvamTextToSpeech()
    assert a._client is b._client
    assert SarvamTranslator(api_key="other")._client is not a._client


async def test_auto_language_lets_sarvam_detect_it_and_reports_what_it_heard():
    transport, seen = _mock(
        lambda r: httpx.Response(
            200, json={"transcript": "खाना खाया क्या", "language_code": "hi-IN"}
        )
    )
    stt = SarvamSpeechToText(api_key="k", transport=transport)
    transcript = await stt.transcribe(b"\x01\x00" * 1600, 16000, "auto")
    assert b'name="language_code"\r\n\r\nunknown' in seen[0].content  # Sarvam's auto-detect
    assert transcript.language == "hi"


async def test_streaming_voice_asks_for_phone_audio_and_passes_it_through():
    transport, seen = _mock(lambda r: httpx.Response(200, content=b"\x7f" * 1600))
    tts = SarvamTextToSpeech(api_key="k", transport=transport)
    pieces = [p async for p in tts.stream("మీ ఆర్డర్ వస్తుంది", "te")]
    assert b"".join(pieces) == b"\x7f" * 1600  # forwarded as is, no conversion
    request = seen[0]
    assert request.url.path == "/text-to-speech/stream"
    sent = json.loads(request.content)
    assert sent["output_audio_codec"] == "mulaw" and sent["speech_sample_rate"] == 8000
    assert sent["language_code"] == "te-IN" and sent["model"] == "bulbul:v3"


async def test_streaming_voice_errors_carry_sarvams_message():
    transport, _ = _mock(lambda r: httpx.Response(429, json={"error": {"message": "rate limited"}}))
    tts = SarvamTextToSpeech(api_key="k", transport=transport)
    with pytest.raises(ProviderError, match="rate limited"):
        [p async for p in tts.stream("hi", "en")]


async def test_streaming_voice_rejects_a_reply_that_is_not_audio():
    transport, _ = _mock(lambda r: httpx.Response(200, json={"detail": "queued"}))
    tts = SarvamTextToSpeech(api_key="k", transport=transport)
    with pytest.raises(ProviderError, match="not audio"):
        [p async for p in tts.stream("hi", "en")]


async def test_translate_mode_reports_the_language_it_heard():
    transport, _ = _mock(
        lambda r: httpx.Response(200, json={"transcript": "My order", "language_code": "ta-IN"})
    )
    stt = SarvamSpeechTranslate(api_key="k", transport=transport)
    result = await stt.transcribe(b"\x01\x00" * 1600, 16000, "auto")
    assert (result.text, result.language, result.detected) == ("My order", "en", "ta")


async def test_transcribe_mode_reports_the_language_it_heard_or_none():
    transport, _ = _mock(lambda r: httpx.Response(200, json={"transcript": "hello"}))
    result = await SarvamSpeechToText(api_key="k", transport=transport).transcribe(
        b"\x01\x00" * 1600, 16000, "en"
    )
    assert result.detected is None


async def test_each_caller_language_has_its_own_v4_flash_voice():
    transport, seen = _mock(lambda r: httpx.Response(200, content=b"\x7f" * 160))
    tts = create("tts", "sarvam-flash", api_key="k", transport=transport)
    for language in ("hi", "ta", "kn", "mr", "gu", "bn", "pa", "te"):
        _ = [p async for p in tts.stream("x", language)]
    speakers = [json.loads(r.content)["speaker"] for r in seen]
    assert all(
        s.split("_")[1] == lang
        for s, lang in zip(speakers, ("hi", "ta", "kn", "mr", "gu", "bn", "pa", "te"), strict=True)
    )
    assert {json.loads(r.content)["model"] for r in seen} == {"bulbul:v4-flash"}


async def test_malayalam_and_odia_fall_back_to_bulbul_v3():
    transport, seen = _mock(lambda r: httpx.Response(200, content=b"\x7f" * 160))
    tts = create("tts", "sarvam-flash", api_key="k", transport=transport)
    for language in ("ml", "od"):
        _ = [p async for p in tts.stream("x", language)]
    for request, code in zip(seen, ("ml-IN", "od-IN"), strict=True):
        sent = json.loads(request.content)
        assert sent["model"] == "bulbul:v3" and "speaker" not in sent
        assert sent["language_code"] == code


async def test_warm_opens_a_connection_with_a_free_request_and_never_fails():
    transport, seen = _mock(lambda r: httpx.Response(404, json={"error": "not found"}))
    await SarvamTranslator(api_key="k", transport=transport).warm()
    assert [(r.method, r.url.path) for r in seen] == [("HEAD", "/")]

    def boom(request):
        raise httpx.ConnectError("offline")

    await SarvamTranslator(api_key="k", transport=httpx.MockTransport(boom)).warm()  # no exception


def test_idle_connections_are_kept_for_a_minute_not_five_seconds():
    client = sarvam_module._SarvamClient(api_key="k")
    assert client._http._transport._pool._keepalive_expiry == 60.0


async def test_keyterms_go_as_one_json_array_field_as_sarvam_requires():
    # Real call 11: sending them as repeated form fields got HTTP 400
    # "'keyterms' must be a valid JSON array of strings" on every request.
    transport, seen = _mock(lambda r: httpx.Response(200, json={"transcript": "x"}))
    stt = SarvamSpeechTranslate(api_key="k", transport=transport, keyterms=["QuickKart", "Bolna"])
    await stt.transcribe(b"\x01\x00" * 1600, 16000, "auto")
    body = seen[0].content
    assert body.count(b'name="keyterms"') == 1
    assert b'name="keyterms"\r\n\r\n["QuickKart", "Bolna"]\r\n' in body


async def test_sarvam_translate_model_is_available_as_a_translator():
    # Call 14's English lines: sarvam-translate:v1 kept "six in the evening" and
    # "of course" where Mayura's colloquial style mixed in English or dropped them.
    from crossline.providers.registry import create

    transport, seen = _mock(lambda r: httpx.Response(200, json={"translated_text": "సరే"}))
    translator = create("translator", "sarvam-translate", api_key="k", transport=transport)
    assert await translator.translate("Okay", "en", "te") == "సరే"
    sent = json.loads(seen[0].content)
    assert sent["model"] == "sarvam-translate:v1" and sent["mode"] == "formal"
