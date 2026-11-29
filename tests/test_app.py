"""End to end through the web server with fake providers: Twilio's webhook gets
TwiML, and a simulated call's speech comes back translated as Twilio audio."""

import json
import time
from urllib.parse import parse_qs

import httpx
from fastapi.testclient import TestClient
from phone_audio import media_messages, silence, speech, start_message

from crossline.app import create_app
from crossline.config import Settings
from crossline.telephony.twilio_rest import TwilioClient


def client(**settings) -> TestClient:
    return TestClient(create_app(Settings(_env_file=None, **settings)))


def test_health():
    assert client().get("/health").json() == {"status": "ok", "bridge_mode": False}


def test_voice_webhook_returns_twiml_with_the_stream_url():
    response = client(public_url="https://example.ngrok.app").post("/twilio/voice")
    assert response.headers["content-type"].startswith("application/xml")
    assert '<Stream url="wss://example.ngrok.app/twilio/stream">' in response.text
    assert "<Parameter" not in response.text  # one-phone demo: no bridge


def test_voice_webhook_uses_the_request_host_without_a_public_url():
    response = client().post("/twilio/voice", headers={"host": "abc.example.com"})
    assert 'url="wss://abc.example.com/twilio/stream"' in response.text


def test_a_simulated_call_gets_translated_audio_back():
    with client().websocket_connect("/twilio/stream") as ws:
        ws.send_text('{"event": "connected", "protocol": "Call"}')
        ws.send_text(start_message())
        for message in media_messages(silence(400) + speech(1000) + silence(800)):
            ws.send_text(message)
        ws.send_text('{"event": "stop", "stop": {}}')
        received = []
        while True:
            message = json.loads(ws.receive_text())
            received.append(message)
            if message["event"] == "mark":
                break
    media = [m for m in received if m["event"] == "media"]
    assert media, "expected translated audio"
    assert all(m["streamSid"] == "MZtest" for m in media)


# ---- bridge mode -----------------------------------------------------------

BRIDGE = dict(
    agent_number="+919800000001",
    twilio_account_sid="AC1",
    twilio_auth_token="t",
    twilio_number="+15550001111",
    public_url="https://example.ngrok.app",
)


def bridge_client(**extra):
    placed = []

    def handler(request):
        placed.append(parse_qs(request.content.decode()))
        return httpx.Response(201, json={"sid": "CAagent"})

    twilio_client = TwilioClient("AC1", "t", transport=httpx.MockTransport(handler))
    app = create_app(Settings(_env_file=None, **BRIDGE, **extra), twilio_client=twilio_client)
    return TestClient(app), app, placed


def wait_for(condition, seconds=2.0):
    end = time.time() + seconds
    while time.time() < end and not condition():
        time.sleep(0.02)
    return condition()


def test_incoming_call_opens_caller_stream_and_phones_the_agent():
    client, app, placed = bridge_client()
    response = client.post("/twilio/voice", data={"From": "+911234", "CallSid": "CAcaller"})
    assert '<Parameter name="role" value="caller"/>' in response.text
    (bridge_id,) = app.state.bridges
    assert f'<Parameter name="bridge" value="{bridge_id}"/>' in response.text
    assert wait_for(lambda: placed)
    call = placed[0]
    assert call["To"] == ["+919800000001"] and call["From"] == ["+15550001111"]
    assert f'value="{bridge_id}"' in call["Twiml"][0] and 'value="agent"' in call["Twiml"][0]


def test_transfer_summary_becomes_the_agents_briefing():
    client, app, _ = bridge_client()
    stored = client.post(
        "/bolna/pre-transfer", json={"reason": "late order", "summary": "Ordered 10 days ago."}
    )
    assert stored.json() == {"stored": True}
    client.post("/twilio/voice", data={"From": "+15559999999"})
    (bridge,) = app.state.bridges.values()
    assert bridge.briefing == "Reason: late order. Ordered 10 days ago."


def test_caller_and_agent_streams_are_translated_both_ways():
    client, app, _ = bridge_client()
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge_id,) = app.state.bridges

    def start(role, sid):
        return json.dumps(
            {
                "event": "start",
                "start": {
                    "streamSid": sid,
                    "callSid": "CA" + sid,
                    "customParameters": {"bridge": bridge_id, "role": role},
                },
            }
        )

    with (
        client.websocket_connect("/twilio/stream") as caller,
        client.websocket_connect("/twilio/stream") as agent,
    ):
        caller.send_text(start("caller", "C"))
        agent.send_text(start("agent", "A"))
        assert wait_for(lambda: app.state.bridges[bridge_id].connected)
        for message in media_messages(silence(400) + speech(1000) + silence(800)):
            caller.send_text(message)
        got = []
        while not any(m["event"] == "mark" for m in got):
            got.append(json.loads(agent.receive_text()))
        assert any(m["event"] == "media" and m["streamSid"] == "A" for m in got)


def test_bridge_start_phones_both_people_with_the_right_token():
    client, app, placed = bridge_client(admin_token="s3cret")
    response = client.post(
        "/bridge/start",
        json={"caller_number": "+919811111111", "briefing": "Test call."},
        headers={"X-Crossline-Token": "s3cret"},
    )
    bridge_id = response.json()["bridge_id"]
    assert app.state.bridges[bridge_id].briefing == "Test call."
    assert wait_for(lambda: len(placed) == 2)
    roles = {call["To"][0]: call["Twiml"][0] for call in placed}
    assert 'value="caller"' in roles["+919811111111"]
    assert 'value="agent"' in roles["+919800000001"]


def test_bridge_start_rejects_a_wrong_token_and_is_off_without_one():
    client, _, placed = bridge_client(admin_token="s3cret")
    wrong = client.post(
        "/bridge/start", json={"caller_number": "+91"}, headers={"X-Crossline-Token": "x"}
    )
    assert wrong.status_code == 401
    off, _, _ = bridge_client()
    assert off.post("/bridge/start", json={"caller_number": "+91"}).status_code == 404
    assert placed == []
