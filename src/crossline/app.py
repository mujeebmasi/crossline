"""The web server Twilio (and the AI agent's transfer webhook) talks to.

POST /twilio/voice         An incoming call. Bridge mode (agent number and Twilio
                           details set): open the caller's stream and phone the
                           agent. Otherwise: one-phone demo (you hear your own
                           words translated back).
WS   /twilio/stream        A call's audio. Twilio passes the bridge ID and role
                           ("caller" or "agent") as stream parameters.
POST /bolna/pre-transfer   A transfer summary from the AI agent, used to brief
                           the human agent.

Run locally:  uv run uvicorn crossline.app:app --port 8000
"""

import asyncio
import logging
import uuid
from xml.sax.saxutils import quoteattr

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from crossline.bridge import Bridge
from crossline.briefings import BriefingStore, briefing_from_webhook
from crossline.config import Settings
from crossline.interpreter import Interpreter
from crossline.pipeline.chained import ChainedPipeline
from crossline.providers import fake, sarvam  # noqa: F401  (register providers)
from crossline.providers.registry import create
from crossline.telephony import twilio
from crossline.telephony.leg import PhoneLeg
from crossline.telephony.twilio_rest import TwilioClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("crossline.app")


def build_pipeline(settings: Settings, source: str, target: str, stt: str | None = None):
    return ChainedPipeline(
        create("stt", stt or settings.stt),
        create("translator", settings.translator),
        create("tts", settings.tts),
        source=source,
        target=target,
    )


def stream_twiml(url: str, parameters: dict[str, str] | None = None) -> str:
    params = "".join(
        f"<Parameter name={quoteattr(k)} value={quoteattr(v)}/>"
        for k, v in (parameters or {}).items()
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f"<Response><Connect><Stream url={quoteattr(url)}>{params}</Stream></Connect></Response>"
    )


def create_app(settings: Settings | None = None, twilio_client: TwilioClient | None = None):
    settings = settings or Settings()
    if twilio_client is None and settings.bridge_mode:
        twilio_client = TwilioClient(settings.twilio_account_sid, settings.twilio_auth_token)
    app = FastAPI(title="Crossline")
    app.state.bridges = {}
    app.state.briefings = BriefingStore(settings.briefing_max_age_s)
    background: set[asyncio.Task] = set()

    def stream_url(request: Request) -> str:
        if settings.public_url:
            base = settings.public_url.rstrip("/")
            base = base.replace("https://", "wss://").replace("http://", "ws://")
        else:
            host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
            base = f"wss://{host}"
        return base + "/twilio/stream"

    async def call_agent(bridge_id: str, url: str) -> None:
        try:
            sid = await twilio_client.create_call(
                to=settings.agent_number,
                from_=settings.twilio_number,
                twiml=stream_twiml(url, {"bridge": bridge_id, "role": "agent"}),
            )
            log.info("bridge %s: calling agent (call %s)", bridge_id, sid)
        except Exception as exc:  # noqa: BLE001  (logged; the caller is still on hold)
            log.warning("bridge %s: couldn't call the agent: %s", bridge_id, exc)

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "bridge_mode": settings.bridge_mode}

    @app.post("/bolna/pre-transfer")
    async def pre_transfer(request: Request) -> dict:
        text, caller_number = briefing_from_webhook(await request.json())
        if text:
            app.state.briefings.put(text, caller_number)
        return {"stored": bool(text)}

    @app.post("/twilio/voice")
    async def twilio_voice(request: Request) -> Response:
        url = stream_url(request)
        if not settings.bridge_mode:
            return Response(stream_twiml(url), media_type="application/xml")
        form = await request.form()
        bridge_id = uuid.uuid4().hex[:12]
        caller_language, agent_language = settings.source_language, settings.target_language
        app.state.bridges[bridge_id] = Bridge(
            bridge_id,
            caller_to_agent=build_pipeline(
                settings, caller_language, agent_language, settings.caller_stt
            ),
            agent_to_caller=build_pipeline(settings, agent_language, caller_language),
            briefing=app.state.briefings.take(form.get("From")),
            hold_message=settings.hold_message,
            hang_up=twilio_client.hang_up,
        )
        task = asyncio.create_task(call_agent(bridge_id, url))
        background.add(task)
        task.add_done_callback(background.discard)
        twiml = stream_twiml(url, {"bridge": bridge_id, "role": "caller"})
        return Response(twiml, media_type="application/xml")

    @app.websocket("/twilio/stream")
    async def twilio_stream(websocket: WebSocket) -> None:
        await websocket.accept()
        state: dict = {"bridge": None, "role": None, "interpreter": None}

        async def on_start(start: twilio.Start) -> None:
            bridge = app.state.bridges.get(start.custom_parameters.get("bridge"))
            if bridge is not None:
                state["bridge"], state["role"] = bridge, start.custom_parameters.get("role")
                await bridge.attach(state["role"], leg)
            else:
                pipeline = build_pipeline(
                    settings, settings.source_language, settings.target_language
                )
                state["interpreter"] = Interpreter(pipeline, output=leg)
                leg.set_turn_handler(state["interpreter"].on_turn)

        leg = PhoneLeg(websocket.send_text, on_start=on_start)
        try:
            while not leg.ended.is_set():
                await leg.handle(await websocket.receive_text())
            if state["interpreter"]:
                await state["interpreter"].drain()
        except WebSocketDisconnect:
            pass
        finally:
            leg.ended.set()
            bridge: Bridge | None = state["bridge"]
            if bridge is not None:
                await bridge.leg_ended(state["role"])
                if all(x is None or x.ended.is_set() for x in (bridge.caller, bridge.agent)):
                    app.state.bridges.pop(bridge.id, None)
            if state["interpreter"]:
                await state["interpreter"].close()
            log.info("call %s (%s) ended", leg.call_sid, state["role"] or "demo")

    return app


app = create_app()
