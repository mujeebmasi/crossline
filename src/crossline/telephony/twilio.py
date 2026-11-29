"""Twilio Media Streams protocol (bidirectional stream via <Connect><Stream>).

Twilio sends JSON text messages over the WebSocket:
  connected -> start -> media (20 ms of 8 kHz mu-law, base64) ... -> stop
plus "mark" when audio we sent has finished playing, and "dtmf" for keypad presses.
We send back "media" (audio to play), "mark" (ask to be told when it has played)
and "clear" (drop audio not yet played, used when the caller interrupts).
"""

import base64
import json
from dataclasses import dataclass, field

FRAME_BYTES = 160  # 20 ms of 8 kHz mu-law
SAMPLE_RATE = 8000


@dataclass(frozen=True)
class Start:
    stream_sid: str
    call_sid: str
    custom_parameters: dict = field(default_factory=dict)


@dataclass(frozen=True)
class Media:
    mulaw: bytes
    timestamp_ms: int


@dataclass(frozen=True)
class Mark:
    name: str


@dataclass(frozen=True)
class Dtmf:
    digit: str


@dataclass(frozen=True)
class Stop:
    pass


TwilioEvent = Start | Media | Mark | Dtmf | Stop


def parse(message: str) -> TwilioEvent | None:
    """Turn one WebSocket text message into an event; None for messages we ignore."""
    data = json.loads(message)
    event = data.get("event")
    if event == "start":
        start = data["start"]
        return Start(
            stream_sid=start.get("streamSid") or data.get("streamSid", ""),
            call_sid=start.get("callSid", ""),
            custom_parameters=start.get("customParameters") or {},
        )
    if event == "media":
        media = data["media"]
        if media.get("track", "inbound") != "inbound":
            return None
        return Media(
            mulaw=base64.b64decode(media["payload"]),
            timestamp_ms=int(media.get("timestamp", 0)),
        )
    if event == "mark":
        return Mark(name=data["mark"]["name"])
    if event == "dtmf":
        return Dtmf(digit=data["dtmf"]["digit"])
    if event == "stop":
        return Stop()
    return None  # "connected" and anything unknown


def media_message(stream_sid: str, mulaw: bytes) -> str:
    payload = base64.b64encode(mulaw).decode("ascii")
    return json.dumps({"event": "media", "streamSid": stream_sid, "media": {"payload": payload}})


def mark_message(stream_sid: str, name: str) -> str:
    return json.dumps({"event": "mark", "streamSid": stream_sid, "mark": {"name": name}})


def clear_message(stream_sid: str) -> str:
    return json.dumps({"event": "clear", "streamSid": stream_sid})
