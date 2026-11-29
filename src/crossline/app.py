"""The web server Twilio talks to.

POST /twilio/voice   Twilio asks what to do with an incoming call; we answer with
                     TwiML that opens a bidirectional audio stream to /twilio/stream.
WS   /twilio/stream  The call's audio. One-phone demo: each finished turn is
                     translated and played back to the same caller.

Run locally:  uv run uvicorn crossline.app:app --port 8000
"""

import logging
from xml.sax.saxutils import quoteattr

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

from crossline.config import Settings
from crossline.interpreter import Interpreter
from crossline.pipeline.chained import ChainedPipeline
from crossline.providers import fake, sarvam  # noqa: F401  (register providers)
from crossline.providers.registry import create
from crossline.telephony.leg import PhoneLeg

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("crossline.app")


def build_pipeline(settings: Settings) -> ChainedPipeline:
    return ChainedPipeline(
        create("stt", settings.stt),
        create("translator", settings.translator),
        create("tts", settings.tts),
        source=settings.source_language,
        target=settings.target_language,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    app = FastAPI(title="Crossline")

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok"}

    @app.post("/twilio/voice")
    async def twilio_voice(request: Request) -> Response:
        if settings.public_url:
            base = settings.public_url.rstrip("/")
            base = base.replace("https://", "wss://").replace("http://", "ws://")
        else:
            host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
            base = f"wss://{host}"
        twiml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            f"<Response><Connect><Stream url={quoteattr(base + '/twilio/stream')}/>"
            "</Connect></Response>"
        )
        return Response(content=twiml, media_type="application/xml")

    @app.websocket("/twilio/stream")
    async def twilio_stream(websocket: WebSocket) -> None:
        await websocket.accept()
        interpreter: Interpreter | None = None

        async def on_turn(turn) -> None:
            await interpreter.on_turn(turn)

        leg = PhoneLeg(websocket.send_text, on_turn=on_turn)
        interpreter = Interpreter(build_pipeline(settings), output=leg)
        try:
            while not leg.ended.is_set():
                await leg.handle(await websocket.receive_text())
            await interpreter.drain()
        except WebSocketDisconnect:
            pass
        finally:
            await interpreter.close()
            log.info(
                "call %s ended: %d turns translated, %d errors, %d barge-ins, %d noises ignored",
                leg.call_sid,
                len(interpreter.records),
                len(interpreter.errors),
                leg.barge_ins,
                leg.noise_ignored,
            )

    return app


app = create_app()
