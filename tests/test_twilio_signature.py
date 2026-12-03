"""Twilio signs every webhook with the account's auth token; only signed
requests may start calls."""

from crossline.telephony.twilio_signature import twilio_signature, valid_twilio_signature

URL = "https://mycompany.com/myapp.php?foo=1&bar=2"
PARAMS = {
    "CallSid": "CA1234567890ABCDE",
    "Caller": "+14158675309",
    "Digits": "1234",
    "From": "+14158675309",
    "To": "+18005551212",
}


def test_matches_twilios_documented_example():
    assert twilio_signature("12345", URL, PARAMS) == "RSOYDt4T1cUTdK1PDd93/VVr8B8="


def test_a_signed_request_is_valid():
    sig = twilio_signature("token", URL, PARAMS)
    assert valid_twilio_signature("token", URL, PARAMS, sig)


def test_tampered_params_url_or_token_are_rejected():
    sig = twilio_signature("token", URL, PARAMS)
    assert not valid_twilio_signature("token", URL, PARAMS | {"From": "+10000000000"}, sig)
    assert not valid_twilio_signature("token", URL + "&x=1", PARAMS, sig)
    assert not valid_twilio_signature("other", URL, PARAMS, sig)


def test_a_missing_or_garbled_signature_is_rejected():
    assert not valid_twilio_signature("token", URL, PARAMS, None)
    assert not valid_twilio_signature("token", URL, PARAMS, "")
    assert not valid_twilio_signature("token", URL, PARAMS, "ಠ_ಠ")
