"""Twilio Media Streams messages are read and written in Twilio's format."""

import base64
import json

from crossline.telephony import twilio


def test_start_reads_stream_and_call_ids():
    msg = json.dumps(
        {
            "event": "start",
            "streamSid": "MZ1",
            "start": {"streamSid": "MZ1", "callSid": "CA1", "customParameters": {"lang": "te"}},
        }
    )
    assert twilio.parse(msg) == twilio.Start("MZ1", "CA1", {"lang": "te"})


def test_media_decodes_base64_audio():
    audio = bytes(range(160))
    msg = json.dumps(
        {
            "event": "media",
            "media": {
                "track": "inbound",
                "timestamp": "40",
                "payload": base64.b64encode(audio).decode(),
            },
        }
    )
    assert twilio.parse(msg) == twilio.Media(audio, 40)


def test_outbound_track_media_is_ignored():
    msg = json.dumps({"event": "media", "media": {"track": "outbound", "payload": ""}})
    assert twilio.parse(msg) is None


def test_mark_dtmf_stop_and_connected():
    assert twilio.parse('{"event": "mark", "mark": {"name": "turn-1"}}') == twilio.Mark("turn-1")
    assert twilio.parse('{"event": "dtmf", "dtmf": {"digit": "1"}}') == twilio.Dtmf("1")
    assert twilio.parse('{"event": "stop", "stop": {}}') == twilio.Stop()
    assert twilio.parse('{"event": "connected", "protocol": "Call"}') is None


def test_outgoing_messages():
    media = json.loads(twilio.media_message("MZ1", b"\xff" * 160))
    assert media["event"] == "media" and media["streamSid"] == "MZ1"
    assert base64.b64decode(media["media"]["payload"]) == b"\xff" * 160
    assert json.loads(twilio.mark_message("MZ1", "t1")) == {
        "event": "mark",
        "streamSid": "MZ1",
        "mark": {"name": "t1"},
    }
    assert json.loads(twilio.clear_message("MZ1")) == {"event": "clear", "streamSid": "MZ1"}
