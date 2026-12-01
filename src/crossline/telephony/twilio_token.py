"""Twilio access tokens for the browser agent console.

The console (GET /agent) uses Twilio's Voice JavaScript SDK, which needs a short-
lived access token: a JWT signed with a Twilio API key's secret. This one only
lets the browser *receive* calls as `identity` ("client:<identity>" in Twilio);
it can't place calls. Docs: https://www.twilio.com/docs/iam/access-tokens
"""

import base64
import hashlib
import hmac
import json
import secrets
import time


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _segment(value: dict) -> str:
    return _b64(json.dumps(value, separators=(",", ":")).encode())


def voice_token(
    account_sid: str,
    api_key_sid: str,
    api_key_secret: str,
    identity: str,
    ttl_s: int = 3600,
    now: float | None = None,
) -> str:
    issued = int(time.time() if now is None else now)
    header = {"alg": "HS256", "typ": "JWT", "cty": "twilio-fpa;v=1"}
    payload = {
        "jti": f"{api_key_sid}-{issued}-{secrets.token_hex(4)}",
        "iss": api_key_sid,
        "sub": account_sid,
        "exp": issued + ttl_s,
        "grants": {"identity": identity, "voice": {"incoming": {"allow": True}}},
    }
    signing_input = f"{_segment(header)}.{_segment(payload)}"
    signature = hmac.new(api_key_secret.encode(), signing_input.encode(), hashlib.sha256)
    return f"{signing_input}.{_b64(signature.digest())}"
