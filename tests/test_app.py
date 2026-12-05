"""End to end through the web server with fake providers: Twilio's webhook gets
TwiML, and a simulated call's speech comes back translated as Twilio audio."""

import asyncio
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


def test_health(monkeypatch):
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    assert client().get("/health").json() == {
        "status": "ok",
        "bridge_mode": False,
        "version": "dev",
    }


def test_health_says_which_commit_is_running(monkeypatch):
    # Render sets RENDER_GIT_COMMIT: so a test call never hits an old build by accident.
    monkeypatch.setenv("RENDER_GIT_COMMIT", "00c75f2abcdef1234567")
    assert client().get("/health").json()["version"] == "00c75f2"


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
    verify_twilio_signatures=False,  # the tests below sign their own requests
)


def bridge_client(twilio_status=201, **extra):
    placed = []

    def handler(request):
        placed.append(parse_qs(request.content.decode()))
        if twilio_status >= 300:
            return httpx.Response(twilio_status, json={"message": "Number not reachable"})
        return httpx.Response(twilio_status, json={"sid": "CAagent"})

    twilio_client = TwilioClient("AC1", "t", transport=httpx.MockTransport(handler))
    app = create_app(Settings(_env_file=None, **(BRIDGE | extra)), twilio_client=twilio_client)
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


def test_agent_call_asks_twilio_for_its_final_status_and_rings_30_s():
    client, app, placed = bridge_client()
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge_id,) = app.state.bridges
    assert wait_for(lambda: placed)
    assert placed[0]["StatusCallback"] == [
        f"https://example.ngrok.app/twilio/call-status?bridge={bridge_id}&role=agent"
    ]
    assert placed[0]["Timeout"] == ["30"]


def test_the_bridge_knows_the_agents_call_while_it_rings():
    client, app, _ = bridge_client()
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge,) = app.state.bridges.values()
    assert wait_for(lambda: bridge.calls.get("agent") == "CAagent")


def test_agent_no_answer_reaches_the_bridge():
    client, app, _ = bridge_client()
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge_id,) = app.state.bridges
    bridge = app.state.bridges[bridge_id]
    telugu = asyncio.run(bridge.unavailable_message.get("te"))
    assert telugu.startswith("క్షమించండి")  # Telugu written out
    response = client.post(
        f"/twilio/call-status?bridge={bridge_id}&role=agent", data={"CallStatus": "no-answer"}
    )
    assert response.status_code == 200 and response.json() == {"ok": True}
    assert bridge.unanswered == "agent"


def test_status_for_an_unknown_bridge_is_ignored():
    client, _, _ = bridge_client()
    response = client.post(
        "/twilio/call-status?bridge=nope&role=agent", data={"CallStatus": "busy"}
    )
    assert response.status_code == 200 and response.json() == {"ok": True}


def test_a_call_that_cant_be_placed_counts_as_failed():
    client, app, _ = bridge_client(twilio_status=400)
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge,) = app.state.bridges.values()
    assert wait_for(lambda: bridge.unanswered == "agent")


def stream_start(bridge_id, role, sid):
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


def test_closing_message_hangs_up_once_heard_not_after_the_full_wait():
    # Placing the agent's call fails at once, before the caller's stream starts.
    client, app, placed = bridge_client(twilio_status=400)
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge_id,) = app.state.bridges
    assert wait_for(lambda: app.state.bridges[bridge_id].unanswered == "agent")
    with client.websocket_connect("/twilio/stream") as caller:
        caller.send_text(stream_start(bridge_id, "caller", "C"))
        got = []
        while not any(m["event"] == "mark" for m in got):
            got.append(json.loads(caller.receive_text()))
        mark = next(m for m in got if m["event"] == "mark")
        caller.send_text(
            json.dumps({"event": "mark", "streamSid": "C", "mark": mark["mark"]})
        )  # Twilio: the caller has heard it
        hung_up = lambda: any(call.get("Status") == ["completed"] for call in placed)  # noqa: E731
        assert wait_for(hung_up, seconds=3.0)  # not the 10 s safety wait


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


def test_the_demo_and_the_bridge_hear_the_caller_the_same_way():
    from crossline.app import caller_pipeline
    from crossline.providers.sarvam import SarvamSpeechTranslate

    settings = Settings(_env_file=None, caller_stt="sarvam-translate", detect_caller_language=True)
    pipeline = caller_pipeline(settings)
    assert isinstance(pipeline.stt, SarvamSpeechTranslate)  # one step: speech -> English
    assert pipeline.stt_language == "auto"  # Telugu, Hindi or Urdu
    assert (pipeline.source, pipeline.target) == ("te", "en")
    assert caller_pipeline(Settings(_env_file=None)).stt_language == "te"  # default: fixed


def test_bolna_summary_and_incoming_calls_are_logged_with_their_details(caplog):
    import logging

    caplog.set_level(logging.INFO, logger="crossline.app")
    c = client()
    c.post("/bolna/pre-transfer", json={"reason": "wants a person", "summary": "Order late."})
    c.post("/twilio/voice", data={"From": "+918000000000", "CallSid": "CA1"})
    messages = " | ".join(r.getMessage() for r in caplog.records)
    assert "bolna pre-transfer" in messages and "wants a person" in messages
    assert "incoming call CA1 from +918000000000" in messages


def test_streaming_voice_setting_reaches_the_demo_call(caplog):
    import logging

    caplog.set_level(logging.INFO, logger="crossline.interpreter")
    with client(stream_tts=True).websocket_connect("/twilio/stream") as ws:
        ws.send_text(start_message())
        for message in media_messages(silence(400) + speech(1000) + silence(800)):
            ws.send_text(message)
        while json.loads(ws.receive_text())["event"] != "mark":
            pass
        ws.send_text('{"event": "stop", "stop": {}}')
    assert any("voice streamed" in r.getMessage() for r in caplog.records)


# --- Browser agent console -------------------------------------------------

CONSOLE = dict(
    agent_number="client:agent",
    twilio_api_key_sid="SK1",
    twilio_api_key_secret="keysecret",
    admin_token="s3cret",
)


def _jwt_body(token: str) -> dict:
    import base64

    segment = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4)))


def test_agent_console_page_loads_the_pinned_twilio_sdk():
    response = client().get("/agent")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "@twilio/voice-sdk@2.19.0/dist/twilio.min.js" in response.text
    assert 'integrity="sha384-' in response.text  # the CDN file can't be swapped
    assert "/agent/token" in response.text


def test_agent_token_needs_the_admin_token():
    client, _, _ = bridge_client(**CONSOLE)
    assert client.post("/agent/token").status_code == 401
    wrong = client.post("/agent/token", headers={"X-Crossline-Token": "nope"})
    assert wrong.status_code == 401


def test_agent_token_lets_the_browser_receive_calls_as_the_agent():
    client, _, _ = bridge_client(**CONSOLE)
    response = client.post("/agent/token", headers={"X-Crossline-Token": "s3cret"})
    assert response.status_code == 200
    body = response.json()
    assert body["identity"] == "agent"
    grants = _jwt_body(body["token"])["grants"]
    assert grants == {"identity": "agent", "voice": {"incoming": {"allow": True}}}
    assert response.headers["cache-control"] == "no-store"


def test_agent_token_is_off_unless_fully_set_up():
    no_key, _, _ = bridge_client(agent_number="client:agent", admin_token="s3cret")
    phone_agent, _, _ = bridge_client(
        twilio_api_key_sid="SK1", twilio_api_key_secret="k", admin_token="s3cret"
    )
    for c in (no_key, phone_agent):  # no API key, or the agent is on a real phone
        assert c.post("/agent/token", headers={"X-Crossline-Token": "s3cret"}).status_code == 404


def test_incoming_call_rings_the_browser_agent():
    client, _, placed = bridge_client(**CONSOLE)
    client.post("/twilio/voice", data={"From": "+911234", "CallSid": "CAcaller"})
    assert wait_for(lambda: placed)
    assert placed[0]["To"] == ["client:agent"]
    assert 'value="agent"' in placed[0]["Twiml"][0]


def test_a_non_ascii_token_header_is_rejected_not_a_server_error():
    client, _, placed = bridge_client(**CONSOLE)
    odd = {"X-Crossline-Token": "é".encode("latin-1")}
    assert client.post("/agent/token", headers=odd).status_code == 401
    started = client.post("/bridge/start", json={"caller_number": "+91"}, headers=odd)
    assert started.status_code == 401 and placed == []


def test_early_start_is_on_by_default_and_can_be_turned_off(caplog):
    import logging

    caplog.set_level(logging.INFO, logger="crossline.interpreter")

    def demo_call(**settings) -> str:
        caplog.clear()
        with client(**settings).websocket_connect("/twilio/stream") as ws:
            ws.send_text(start_message())
            for message in media_messages(silence(400) + speech(1000) + silence(800)):
                ws.send_text(message)
            while json.loads(ws.receive_text())["event"] != "mark":
                pass
            ws.send_text('{"event": "stop", "stop": {}}')
        return " | ".join(r.getMessage() for r in caplog.records if "turn:" in r.getMessage())

    assert "early start" in demo_call()
    assert "early start" not in demo_call(early_start_ms=0)


def test_the_transfer_webhook_needs_the_shared_secret_when_one_is_set():
    client, app, _ = bridge_client(bolna_webhook_secret="s3cret")
    summary = {"reason": "late order", "summary": "Ordered 10 days ago."}
    assert client.post("/bolna/pre-transfer", json=summary).status_code == 403
    assert client.post("/bolna/pre-transfer?secret=wrong", json=summary).status_code == 403
    assert client.post("/bolna/pre-transfer?secret=s3crét", json=summary).status_code == 403
    client.post("/twilio/voice", data={"From": "+15559999999"})
    (bridge,) = app.state.bridges.values()
    assert not bridge.briefing  # a refused summary never reaches the agent


def test_the_transfer_webhook_takes_the_secret_in_the_address_or_a_header():
    client, _, _ = bridge_client(bolna_webhook_secret="s3cret")
    summary = {"reason": "late order", "summary": "Ordered 10 days ago."}
    in_address = client.post("/bolna/pre-transfer?secret=s3cret", json=summary)
    in_header = client.post(
        "/bolna/pre-transfer", json=summary, headers={"X-Crossline-Webhook-Secret": "s3cret"}
    )
    assert in_address.json() == in_header.json() == {"stored": True}


def test_a_call_starts_in_the_language_of_bolnas_summary():
    client, app, _ = bridge_client(detect_caller_language=True)
    client.post(
        "/bolna/pre-transfer",
        json={"summary": "வாடிக்கையாளரின் ஆர்டர் தாமதமாகிறது.", "user_number": "+919811111111"},
    )
    client.post("/twilio/voice", data={"From": "+919811111111"})
    (bridge,) = app.state.bridges.values()
    assert bridge.language.current == "ta" and bridge.language.follow
    assert bridge.agent_to_caller.target == "ta"


def test_with_detection_off_every_call_stays_in_the_source_language():
    client, app, _ = bridge_client()
    client.post("/bolna/pre-transfer", json={"summary": "வாடிக்கையாளர்", "user_number": "+9198"})
    client.post("/twilio/voice", data={"From": "+9198"})
    (bridge,) = app.state.bridges.values()
    assert bridge.language.current == "te" and not bridge.language.follow


# --- Twilio request signatures ----------------------------------------------


def signed(path: str, form: dict, token: str = "t") -> dict:
    from crossline.telephony.twilio_signature import twilio_signature

    return {"X-Twilio-Signature": twilio_signature(token, "https://example.ngrok.app" + path, form)}


def test_an_unsigned_incoming_call_is_refused_and_no_one_is_phoned():
    client, app, placed = bridge_client(verify_twilio_signatures=True)
    response = client.post("/twilio/voice", data={"From": "+911234"})
    assert response.status_code == 403
    assert app.state.bridges == {} and placed == []


def test_a_wrongly_signed_call_is_refused():
    client, app, placed = bridge_client(verify_twilio_signatures=True)
    form = {"From": "+911234"}
    response = client.post("/twilio/voice", data=form, headers=signed("/twilio/voice", form, "x"))
    assert response.status_code == 403 and placed == []


def test_a_call_signed_by_twilio_goes_through():
    client, app, placed = bridge_client(verify_twilio_signatures=True)
    form = {"From": "+911234", "CallSid": "CA1"}
    response = client.post("/twilio/voice", data=form, headers=signed("/twilio/voice", form))
    assert (
        response.status_code == 200 and '<Parameter name="role" value="caller"/>' in response.text
    )
    assert wait_for(lambda: placed)


def test_call_status_must_be_signed_too_with_its_query_string():
    client, app, _ = bridge_client(verify_twilio_signatures=True)
    form = {"From": "+911234"}
    client.post("/twilio/voice", data=form, headers=signed("/twilio/voice", form))
    (bridge_id,) = app.state.bridges
    path = f"/twilio/call-status?bridge={bridge_id}&role=agent"
    status = {"CallStatus": "no-answer"}
    assert client.post(path, data=status).status_code == 403
    assert client.post(path, data=status, headers=signed(path, status)).status_code == 200
    assert app.state.bridges[bridge_id].unanswered == "agent"


def test_without_an_auth_token_there_is_nothing_to_check_against():
    assert client().post("/twilio/voice", data={"From": "+91"}).status_code == 200


def test_name_hints_reach_sarvam_speech_to_text():
    from crossline.app import build_pipeline, caller_pipeline

    settings = Settings(
        _env_file=None,
        stt="sarvam",
        caller_stt="sarvam-translate",
        stt_keyterms="QuickKart, Bolna ,",
    )
    assert caller_pipeline(settings).stt.keyterms == ["QuickKart", "Bolna"]
    assert build_pipeline(settings, "en", "te").stt.keyterms == ["QuickKart", "Bolna"]


def test_name_hints_are_left_out_for_providers_without_them():
    from crossline.app import caller_pipeline

    settings = Settings(_env_file=None, stt_keyterms="QuickKart")  # fake speech-to-text
    assert caller_pipeline(settings) is not None


def test_translations_are_hedged_unless_turned_off():
    from crossline.app import build_pipeline
    from crossline.providers.hedge import HedgedTranslator

    on = build_pipeline(Settings(_env_file=None), "en", "te").translator
    assert isinstance(on, HedgedTranslator) and on.after_s == 1.0
    off = build_pipeline(Settings(_env_file=None, translate_hedge_ms=0), "en", "te").translator
    assert not isinstance(off, HedgedTranslator)


def test_the_voice_speaks_a_little_faster_by_default_and_can_be_set():
    from crossline.app import build_pipeline

    assert build_pipeline(Settings(_env_file=None, tts="sarvam-flash"), "en", "te").tts.pace == 1.15
    slow = Settings(_env_file=None, tts="sarvam-flash", tts_pace=1.0)
    assert build_pipeline(slow, "en", "te").tts.pace == 1.0
    assert build_pipeline(Settings(_env_file=None), "en", "te") is not None  # fake voice: no pace


def test_the_end_of_turn_wait_is_a_setting_and_stays_half_a_second():
    from crossline.app import turn_detector

    assert turn_detector(Settings(_env_file=None)).pause_ms == 500
    assert turn_detector(Settings(_env_file=None, end_of_turn_ms=400)).pause_ms == 400


def test_calls_are_recorded_on_two_channels_only_when_asked():
    client, app, placed = bridge_client()
    client.post("/twilio/voice", data={"From": "+911234"})
    assert wait_for(lambda: placed) and "Record" not in placed[0]
    client, app, placed = bridge_client(record_calls=True)
    client.post("/twilio/voice", data={"From": "+911234"})
    assert wait_for(lambda: placed)
    assert placed[0]["Record"] == ["true"] and placed[0]["RecordingChannels"] == ["dual"]


def test_a_test_call_can_ask_to_be_recorded_without_changing_the_settings():
    client, _, placed = bridge_client(admin_token="s3cret")
    client.post(
        "/bridge/start",
        json={"caller_number": "+919811111111", "record": True},
        headers={"X-Crossline-Token": "s3cret"},
    )
    assert wait_for(lambda: len(placed) == 2)
    assert all(call["Record"] == ["true"] for call in placed)


def test_a_one_phone_test_call_hears_its_own_translation_and_is_capped():
    client, app, placed = bridge_client(admin_token="s3cret")
    response = client.post(
        "/bridge/start",
        json={"caller_number": "+919811111111", "demo": True, "record": True},
        headers={"X-Crossline-Token": "s3cret"},
    )
    assert response.json() == {"demo": True, "call_sid": "CAagent"}
    assert wait_for(lambda: placed)
    time.sleep(0.1)
    assert len(placed) == 1 and app.state.bridges == {}  # nobody else is phoned
    call = placed[0]
    assert call["To"] == ["+919811111111"] and "<Parameter" not in call["Twiml"][0]
    assert call["Record"] == ["true"] and call["TimeLimit"] == ["120"]


def test_the_deployed_server_sends_no_keyterms():
    # Real calls 12 and 14: on background noise Saaras answered with a keyterm
    # ("Crossline.", "Quick." from QuickKart) and it was spoken to the other person.
    import re
    from pathlib import Path

    blueprint = (Path(__file__).parents[1] / "render.yaml").read_text(encoding="utf-8")
    value = re.search(r"CROSSLINE_STT_KEYTERMS\s*\n\s*value:\s*(\S*)", blueprint).group(1)
    assert Settings(_env_file=None, stt_keyterms=value.strip('"')).keyterms == []


def test_the_agents_leg_can_be_cut_into_clauses_and_the_callers_never_is():
    from crossline.app import turn_detector

    on = Settings(_env_file=None, agent_phrase_pause_ms=180)
    assert turn_detector(on, role="agent").phrase_pause_ms == 180
    assert turn_detector(on, role="caller").phrase_pause_ms is None
    assert turn_detector(on).phrase_pause_ms is None  # the one-phone demo: a caller
    assert turn_detector(Settings(_env_file=None), role="agent").phrase_pause_ms is None


def test_the_bridge_guards_clauses_on_the_agents_replies_when_phrases_are_on():
    client, app, _ = bridge_client(agent_phrase_pause_ms=180)
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge,) = app.state.bridges.values()
    assert bridge.clause_guard is True
    client, app, _ = bridge_client()
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge,) = app.state.bridges.values()
    assert bridge.clause_guard is False


def test_the_agents_first_piece_has_its_own_settings():
    from crossline.app import turn_detector

    on = Settings(
        _env_file=None,
        agent_phrase_pause_ms=180,
        agent_first_phrase_pause_ms=150,
        agent_first_phrase_min_ms=400,
    )
    detector = turn_detector(on, role="agent")
    assert (detector.first_phrase_pause_ms, detector.first_phrase_min_ms) == (150, 400)


def test_only_the_agents_leg_ignores_sounds_far_quieter_than_their_voice():
    from crossline.app import turn_detector

    on = Settings(_env_file=None, agent_quiet_turn_db=15)
    assert turn_detector(on, role="agent").quiet_turn_db == 15
    assert turn_detector(on, role="caller").quiet_turn_db is None


def test_the_agents_replies_use_the_shared_phrase_cache_when_on():
    from crossline.providers.cache import CachedTextToSpeech, CachedTranslator

    client, app, _ = bridge_client(phrase_cache=True)
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge,) = app.state.bridges.values()
    assert isinstance(bridge.agent_to_caller.translator, CachedTranslator)
    assert isinstance(bridge.agent_to_caller.tts, CachedTextToSpeech)
    assert bridge.prepare is not None
    client, app, _ = bridge_client()
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge,) = app.state.bridges.values()
    assert not isinstance(bridge.agent_to_caller.translator, CachedTranslator)
    assert bridge.prepare is None


def test_approved_openings_are_prepared_sentence_by_sentence_and_matched_loosely():
    from crossline.app import agent_phrases

    settings = Settings(
        _env_file=None,
        agent_openings="Hello, this is Mujeeb from QuickKart support. How can I help you?",
    )
    openings, common = agent_phrases(settings)
    assert openings == ["Hello, this is Mujeeb from QuickKart support.", "How can I help you?"]
    assert openings[0] in common and common.index(openings[0]) == 0  # made first
    client, app, _ = bridge_client(phrase_cache=True, agent_openings=settings.agent_openings)
    client.post("/twilio/voice", data={"From": "+911234"})
    (bridge,) = app.state.bridges.values()
    assert bridge.agent_to_caller.translator.anchors == openings


def test_streaming_speech_to_text_is_made_for_the_agent_only_when_on(monkeypatch):
    from crossline.app import agent_stream

    monkeypatch.setenv("SARVAM_API_KEY", "k")
    pipeline = object()
    assert agent_stream(Settings(_env_file=None), pipeline) is None
    on = Settings(_env_file=None, agent_streaming_stt=True, stt="sarvam")
    assert agent_stream(on, pipeline) is not None
    assert agent_stream(on.model_copy(update={"stt": "fake"}), pipeline) is None


def test_talking_over_a_reply_needs_a_second_of_speech_by_default():
    # Call 16: a short "okay" over a translation cut it off and dropped the rest.
    from crossline.app import turn_detector

    assert turn_detector(Settings(_env_file=None)).interrupt_ms == 1000
    assert turn_detector(Settings(_env_file=None, interrupt_ms=300)).interrupt_ms == 300


def test_a_later_piece_is_held_350_ms_to_be_joined_by_default():
    # Call 16: a pause mid-sentence split it, and each half was mistranslated.
    # Senior review: hold only later pieces of a turn, and only 350 ms.
    assert Settings(_env_file=None).caller_rejoin_ms == 350


def test_the_caller_hears_one_moment_by_default_and_it_can_be_turned_off():
    from crossline.app import create_app

    on = create_app(Settings(_env_file=None))
    assert on.state.acknowledge is not None
    assert create_app(Settings(_env_file=None, ack_message="")).state.acknowledge is None
