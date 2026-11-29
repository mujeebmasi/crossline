"""End to end through the web server with fake providers: Twilio's webhook gets
TwiML, and a simulated call's speech comes back translated as Twilio audio."""

import json

from fastapi.testclient import TestClient
from phone_audio import media_messages, silence, speech, start_message

from crossline.app import create_app
from crossline.config import Settings


def client(**settings) -> TestClient:
    return TestClient(create_app(Settings(_env_file=None, **settings)))


def test_health():
    assert client().get("/health").json() == {"status": "ok"}


def test_voice_webhook_returns_twiml_with_the_stream_url():
    response = client(public_url="https://example.ngrok.app").post("/twilio/voice")
    assert response.headers["content-type"].startswith("application/xml")
    assert '<Stream url="wss://example.ngrok.app/twilio/stream"/>' in response.text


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
