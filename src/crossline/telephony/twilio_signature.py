"""Checking that a webhook really came from Twilio.

Twilio signs each request: HMAC-SHA1, keyed with the account's auth token, over
the full URL it called followed by every POST parameter (name then value),
sorted by name, base64-encoded in the X-Twilio-Signature header. Without this
check, anyone who finds the public URL could fake an incoming call, and
Crossline would phone the agent (a real, paid call).
"""

import base64
import hashlib
import hmac
from collections.abc import Mapping


def twilio_signature(auth_token: str, url: str, params: Mapping[str, str]) -> str:
    payload = url + "".join(f"{name}{params[name]}" for name in sorted(params))
    digest = hmac.new(auth_token.encode(), payload.encode(), hashlib.sha1).digest()
    return base64.b64encode(digest).decode()


def valid_twilio_signature(
    auth_token: str, url: str, params: Mapping[str, str], signature: str | None
) -> bool:
    if not signature:
        return False
    expected = twilio_signature(auth_token, url, params)
    return hmac.compare_digest(expected.encode(), signature.encode())
