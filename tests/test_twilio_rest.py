"""Placing and ending calls sends the documented Twilio REST requests."""

from urllib.parse import parse_qs

import httpx
import pytest

from crossline.telephony.twilio_rest import TwilioClient, TwilioError


def mock(status=201, body=None):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(status, json=body or {"sid": "CA123"})

    return httpx.MockTransport(handler), seen


async def test_create_call_posts_to_from_and_twiml_with_basic_auth():
    transport, seen = mock()
    client = TwilioClient("AC1", "token", transport=transport)
    sid = await client.create_call("+919800000000", "+15550000000", "<Response/>")
    assert sid == "CA123"
    request = seen[0]
    assert request.url.path == "/2010-04-01/Accounts/AC1/Calls.json"
    assert request.headers["authorization"].startswith("Basic ")
    form = parse_qs(request.content.decode())
    assert form == {"To": ["+919800000000"], "From": ["+15550000000"], "Twiml": ["<Response/>"]}


async def test_create_call_can_ask_for_the_final_status_and_a_ring_timeout():
    transport, seen = mock()
    client = TwilioClient("AC1", "t", transport=transport)
    await client.create_call(
        "+91",
        "+1",
        "<Response/>",
        status_callback="https://x/twilio/call-status?bridge=b&role=agent",
        timeout_s=30,
    )
    form = parse_qs(seen[0].content.decode())
    assert form["StatusCallback"] == ["https://x/twilio/call-status?bridge=b&role=agent"]
    assert form["StatusCallbackMethod"] == ["POST"]
    assert form["Timeout"] == ["30"]


async def test_hang_up_sets_status_completed():
    transport, seen = mock(200)
    await TwilioClient("AC1", "t", transport=transport).hang_up("CA9")
    assert seen[0].url.path.endswith("/Calls/CA9.json")
    assert parse_qs(seen[0].content.decode()) == {"Status": ["completed"]}


async def test_end_call_hangs_up_then_cancels_so_any_state_ends():
    # On call 10 Twilio answered "canceled" with 200 for an answered call and
    # left it open: "canceled" only stops ringing calls. So both are sent.
    transport, seen = mock(200)
    await TwilioClient("AC1", "t", transport=transport).end_call("CA9")
    assert [parse_qs(r.content.decode()) for r in seen] == [
        {"Status": ["completed"]},
        {"Status": ["canceled"]},
    ]


async def test_end_call_shrugs_off_twilio_refusing_one_of_them():
    seen = []

    def handler(request):
        seen.append(parse_qs(request.content.decode()))
        return httpx.Response(400, json={"message": "Call is not in a state to be updated"})

    client = TwilioClient("AC1", "t", transport=httpx.MockTransport(handler))
    await client.end_call("CA9")  # no exception
    assert seen == [{"Status": ["completed"]}, {"Status": ["canceled"]}]


async def test_errors_carry_twilios_message():
    transport, _ = mock(400, {"message": "The 'To' number is not verified"})
    with pytest.raises(TwilioError, match="not verified"):
        await TwilioClient("AC1", "t", transport=transport).create_call("+1", "+2", "<Response/>")
