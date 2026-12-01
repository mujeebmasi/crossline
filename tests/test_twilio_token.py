"""The access token that lets the browser agent console receive calls."""

import base64
import hashlib
import hmac
import json

from crossline.telephony.twilio_token import voice_token


def _part(segment: str) -> dict:
    return json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))


def test_token_is_a_signed_twilio_jwt_that_can_only_receive_calls():
    token = voice_token("AC1", "SK1", "secret", identity="agent", ttl_s=600, now=1_000)
    header, payload, signature = token.split(".")
    assert _part(header) == {"alg": "HS256", "typ": "JWT", "cty": "twilio-fpa;v=1"}
    body = _part(payload)
    assert body["iss"] == "SK1" and body["sub"] == "AC1"
    assert body["exp"] == 1_600 and body["jti"].startswith("SK1-")
    assert body["grants"] == {"identity": "agent", "voice": {"incoming": {"allow": True}}}
    expected = hmac.new(b"secret", f"{header}.{payload}".encode(), hashlib.sha256).digest()
    assert base64.urlsafe_b64decode(signature + "=" * (-len(signature) % 4)) == expected


def test_each_token_has_its_own_id():
    first = _part(voice_token("AC1", "SK1", "s", identity="a").split(".")[1])
    second = _part(voice_token("AC1", "SK1", "s", identity="a").split(".")[1])
    assert first["jti"] != second["jti"]
