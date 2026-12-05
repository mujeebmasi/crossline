"""The web server Twilio (and the AI agent's transfer webhook) talks to.

POST /twilio/voice         An incoming call. Bridge mode (agent number and Twilio
                           details set): open the caller's stream and phone the
                           agent. Otherwise: one-phone demo (you hear your own
                           words translated back).
WS   /twilio/stream        A call's audio. Twilio passes the bridge ID and role
                           ("caller" or "agent") as stream parameters.
POST /twilio/call-status   Twilio's final status for a call Crossline placed. If
                           that person didn't answer, the other side hears a
                           short message and is hung up.
POST /bolna/pre-transfer   A transfer summary from the AI agent, used to brief
                           the human agent. Needs the shared secret (?secret= or
                           the X-Crossline-Webhook-Secret header) when one is set.
POST /bridge/start         Crossline phones both people itself (handy for testing
                           from India with a non-Indian Twilio number). Needs the
                           X-Crossline-Token header.
GET  /agent                The browser agent console: the English agent answers
POST /agent/token          here instead of on a phone (agent_number "client:agent").
                           The token endpoint needs the X-Crossline-Token header.

Run locally:  uv run uvicorn crossline.app:app --port 8000
"""

import asyncio
import hmac
import logging
import os
import uuid
from pathlib import Path
from xml.sax.saxutils import quoteattr

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse, Response

from crossline.acknowledge import Acknowledgement
from crossline.bridge import Bridge
from crossline.briefings import BriefingStore, briefing_from_webhook
from crossline.config import Settings
from crossline.interpreter import Interpreter
from crossline.languages import CallLanguage
from crossline.messages import (
    ACK_EN,
    ACK_WRITTEN,
    HOLD_EN,
    HOLD_WRITTEN,
    UNAVAILABLE_EN,
    UNAVAILABLE_WRITTEN,
    Messages,
)
from crossline.pipeline.chained import ChainedPipeline
from crossline.providers import fake, sarvam  # noqa: F401  (register providers)
from crossline.providers.cache import (
    COMMON_AGENT_PHRASES,
    CachedTextToSpeech,
    CachedTranslator,
    PhraseCache,
    split_sentences,
)
from crossline.providers.hedge import HedgedTranslator
from crossline.providers.registry import create
from crossline.providers.sarvam import sarvam_language
from crossline.providers.sarvam_stream import AgentStream, sarvam_realtime
from crossline.telephony import twilio
from crossline.telephony.leg import PIPELINE_RATE, PhoneLeg
from crossline.telephony.twilio_rest import TwilioClient
from crossline.telephony.twilio_signature import valid_twilio_signature
from crossline.telephony.twilio_token import voice_token
from crossline.turn.detector import TurnDetector

AGENT_PAGE = Path(__file__).parent / "static" / "agent.html"

# Load provider keys (e.g. SARVAM_API_KEY) from a local .env file, if there is one.
load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("crossline.app")


def agent_phrases(settings: Settings) -> tuple[list[str], list[str]]:
    """(approved opening sentences, everything to make ahead: openings first)."""
    openings = [
        sentence
        for opening in (settings.agent_openings or "").split("|")
        for sentence in split_sentences(opening)
    ]
    ahead = list(dict.fromkeys(openings + COMMON_AGENT_PHRASES))
    return openings, ahead


def agent_stream(settings: Settings, pipeline: ChainedPipeline) -> AgentStream | None:
    """The agent's speech streamed to Saaras realtime, if turned on (Sarvam only)."""
    key = os.environ.get("SARVAM_API_KEY")
    if not (settings.agent_streaming_stt and settings.stt.startswith("sarvam") and key):
        return None

    async def rest(pcm16: bytes, sample_rate: int) -> str:
        heard = await pipeline.stt.transcribe(pcm16, sample_rate, pipeline.stt_language)
        return heard.text

    return AgentStream(sarvam_realtime(key, sarvam_language(settings.target_language)), rest)


def build_pipeline(
    settings: Settings,
    source: str,
    target: str,
    stt: str | None = None,
    stt_language: str | None = None,
    cache: PhraseCache | None = None,  # reuse translations and voices of repeated phrases
):
    stt_name = stt or settings.stt
    # Name hints only for providers that take them (Sarvam's).
    hints = (
        {"keyterms": settings.keyterms}
        if settings.keyterms and stt_name.startswith("sarvam")
        else {}
    )
    tts_options = {"pace": settings.tts_pace} if settings.tts.startswith("sarvam") else {}
    translator = create("translator", settings.translator)
    if settings.translate_hedge_ms > 0:
        translator = HedgedTranslator(translator, after_s=settings.translate_hedge_ms / 1000)
    tts = create("tts", settings.tts, **tts_options)
    if cache is not None:
        openings, _ = agent_phrases(settings)
        translator = CachedTranslator(translator, cache, anchors=openings)
        tts = CachedTextToSpeech(tts, cache)
    return ChainedPipeline(
        create("stt", stt_name, **hints),
        translator,
        tts,
        source=source,
        target=target,
        stt_language=stt_language,
    )


def turn_detector(settings: Settings, role: str | None = None) -> TurnDetector:
    """A phone line's turn detector, from settings. Only the agent's leg is cut into
    clauses: English splits cleanly, and the agent talks longest (senior review)."""
    phrases = role == "agent" and settings.agent_phrase_pause_ms > 0
    return TurnDetector(
        sample_rate=PIPELINE_RATE,
        pause_ms=settings.end_of_turn_ms,
        early_ms=settings.early_start_ms or None,
        interrupt_ms=settings.interrupt_ms,
        phrase_pause_ms=settings.agent_phrase_pause_ms if phrases else None,
        phrase_min_ms=settings.agent_phrase_min_ms,
        first_phrase_pause_ms=settings.agent_first_phrase_pause_ms or None,
        first_phrase_min_ms=settings.agent_first_phrase_min_ms or None,
        quiet_turn_db=settings.agent_quiet_turn_db or None if role == "agent" else None,
    )


def caller_pipeline(settings: Settings) -> ChainedPipeline:
    """Caller -> agent: the fast speech-to-English path (caller_stt) if set, listening
    for any language when detect_caller_language is on. The demo uses it too."""
    return build_pipeline(
        settings,
        settings.source_language,
        settings.target_language,
        stt=settings.caller_stt,
        stt_language="auto" if settings.detect_caller_language else None,
    )


def _same_secret(given: str, expected: str) -> bool:
    """Timing-safe compare that also copes with non-ASCII header values."""
    return hmac.compare_digest(given.encode(), expected.encode())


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
    # Agents' stock phrases, translated and voiced once per server (all calls share it).
    phrases = PhraseCache() if settings.phrase_cache else None

    async def prepare_replies(pipeline: ChainedPipeline) -> None:
        await phrases.prepare(pipeline, agent_phrases(settings)[1])

    if twilio_client is None and settings.bridge_mode:
        twilio_client = TwilioClient(settings.twilio_account_sid, settings.twilio_auth_token)
    app = FastAPI(title="Crossline")
    app.state.bridges = {}
    app.state.briefings = BriefingStore(settings.briefing_max_age_s)
    background: set[asyncio.Task] = set()

    # Fixed messages, shared by every call so each translation is made only once.
    translator = create("translator", settings.translator)

    def messages(text: str | None, default: str, written: dict[str, str]) -> Messages | None:
        if not text:
            return None
        return Messages(text, written if text == default else None, translator)

    hold = messages(settings.hold_message, HOLD_EN, HOLD_WRITTEN)
    unavailable = messages(settings.unavailable_message, UNAVAILABLE_EN, UNAVAILABLE_WRITTEN)
    # One for the server: each language's clip is made once, for every call.
    ack = messages(settings.ack_message, ACK_EN, ACK_WRITTEN)
    app.state.acknowledge = Acknowledgement(ack) if ack else None

    def public_base(request: Request) -> str:
        """Where Twilio reaches this server, e.g. https://abc.ngrok-free.app."""
        if settings.public_url:
            return settings.public_url.rstrip("/")
        host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
        return f"https://{host}"

    async def from_twilio(request: Request) -> bool:
        """True if Twilio signed this webhook (or there's no auth token to check with)."""
        if not (settings.verify_twilio_signatures and settings.twilio_auth_token):
            return True
        url = public_base(request) + request.url.path
        if request.url.query:
            url += "?" + request.url.query
        form = {key: str(value) for key, value in (await request.form()).items()}
        signature = request.headers.get("x-twilio-signature")
        if valid_twilio_signature(settings.twilio_auth_token, url, form, signature):
            return True
        log.warning("refused an unsigned or wrongly signed request to %s", request.url.path)
        return False

    def stream_url(base: str) -> str:
        return base.replace("https://", "wss://").replace("http://", "ws://") + "/twilio/stream"

    def new_bridge(briefing: str | None) -> Bridge:
        bridge_id = uuid.uuid4().hex[:12]
        # Bolna writes its summary in the caller's language: start the call in it.
        language = CallLanguage(
            settings.source_language, hint=briefing, follow=settings.detect_caller_language
        )
        bridge = Bridge(
            bridge_id,
            caller_to_agent=caller_pipeline(settings),
            agent_to_caller=build_pipeline(
                settings, settings.target_language, language.current, cache=phrases
            ),
            briefing=briefing,
            hold_message=hold,
            hang_up=twilio_client.end_call,  # works whether the call rings or was answered
            unavailable_message=unavailable,
            language=language,
            caller_unreachable_message=settings.caller_unreachable_message,
            stream_voice=settings.stream_tts,
            clause_guard=settings.agent_phrase_pause_ms > 0,
            caller_rejoin_ms=settings.caller_rejoin_ms or None,
            acknowledge=app.state.acknowledge,
            prepare=prepare_replies if phrases else None,
        )
        app.state.bridges[bridge_id] = bridge
        return bridge

    async def place_call(
        bridge: Bridge, role: str, number: str, base: str, record: bool = False
    ) -> None:
        try:
            sid = await twilio_client.create_call(
                to=number,
                from_=settings.twilio_number,
                twiml=stream_twiml(stream_url(base), {"bridge": bridge.id, "role": role}),
                status_callback=f"{base}/twilio/call-status?bridge={bridge.id}&role={role}",
                timeout_s=settings.ring_timeout_s,
                record=record or settings.record_calls,
            )
        except Exception as exc:  # noqa: BLE001  (logged; the other side is told)
            log.warning("bridge %s: couldn't call the %s: %s", bridge.id, role, exc)
            await bridge.leg_unavailable(role, "failed")
            return
        log.info("bridge %s: calling the %s (call %s)", bridge.id, role, sid)
        await bridge.call_placed(role, sid)

    def in_background(coroutine) -> None:
        task = asyncio.create_task(coroutine)
        background.add(task)
        task.add_done_callback(background.discard)

    @app.get("/health")
    async def health() -> dict:
        # The running commit (Render sets RENDER_GIT_COMMIT), so a test call can
        # check it reaches the build it means to test.
        version = os.environ.get("RENDER_GIT_COMMIT", "")[:7] or "dev"
        return {"status": "ok", "bridge_mode": settings.bridge_mode, "version": version}

    if settings.bridge_mode and not settings.bolna_webhook_secret:
        log.warning(
            "CROSSLINE_BOLNA_WEBHOOK_SECRET is not set: anyone who finds "
            "/bolna/pre-transfer can attach a summary to a call"
        )

    @app.post("/bolna/pre-transfer")
    async def pre_transfer(request: Request) -> dict:
        if settings.bolna_webhook_secret:
            given = request.headers.get("x-crossline-webhook-secret") or request.query_params.get(
                "secret", ""
            )
            if not _same_secret(given, settings.bolna_webhook_secret):
                log.warning("bolna pre-transfer refused: missing or wrong secret")
                raise HTTPException(403, "missing or wrong webhook secret")
        body = await request.json()
        text, caller_number = briefing_from_webhook(body)
        log.info(
            "bolna pre-transfer: caller=%s briefing=%r (fields: %s)",
            caller_number,
            text,
            ", ".join(sorted(body)) if isinstance(body, dict) else type(body).__name__,
        )
        if text:
            app.state.briefings.put(text, caller_number)
        return {"stored": bool(text)}

    @app.post("/twilio/call-status")
    async def twilio_call_status(request: Request):
        if not await from_twilio(request):
            return Response("Forbidden", status_code=403)
        bridge = app.state.bridges.get(request.query_params.get("bridge"))
        role = request.query_params.get("role")
        if bridge is not None and role in ("agent", "caller"):
            form = await request.form()
            await bridge.leg_unavailable(role, str(form.get("CallStatus", "")))
        return {"ok": True}

    @app.post("/twilio/voice")
    async def twilio_voice(request: Request) -> Response:
        if not await from_twilio(request):
            return Response("Forbidden", status_code=403)
        base = public_base(request)
        form = await request.form()
        log.info(
            "incoming call %s from %s to %s",
            form.get("CallSid"),
            form.get("From"),
            form.get("To"),
        )
        if not settings.bridge_mode:
            return Response(stream_twiml(stream_url(base)), media_type="application/xml")
        bridge = new_bridge(app.state.briefings.take(form.get("From")))
        in_background(place_call(bridge, "agent", settings.agent_number, base))
        twiml = stream_twiml(stream_url(base), {"bridge": bridge.id, "role": "caller"})
        return Response(twiml, media_type="application/xml")

    @app.get("/agent")
    async def agent_console() -> HTMLResponse:
        return HTMLResponse(AGENT_PAGE.read_text(encoding="utf-8"))

    @app.post("/agent/token")
    async def agent_token(request: Request) -> JSONResponse:
        if not settings.agent_console_enabled:
            raise HTTPException(404, "the agent console is not set up")
        token = request.headers.get("x-crossline-token", "")
        if not _same_secret(token, settings.admin_token):
            raise HTTPException(401, "missing or wrong X-Crossline-Token")
        identity = settings.agent_client_identity
        jwt = voice_token(
            settings.twilio_account_sid,
            settings.twilio_api_key_sid,
            settings.twilio_api_key_secret,
            identity=identity,
        )
        return JSONResponse(
            {"token": jwt, "identity": identity}, headers={"Cache-Control": "no-store"}
        )

    @app.post("/bridge/start")
    async def bridge_start(request: Request) -> dict:
        token = request.headers.get("x-crossline-token", "")
        if not settings.admin_token or not settings.bridge_mode:
            raise HTTPException(404, "bridge start is not enabled")
        if not _same_secret(token, settings.admin_token):
            raise HTTPException(401, "missing or wrong X-Crossline-Token")
        body = await request.json()
        caller_number = body.get("caller_number")
        if not caller_number:
            raise HTTPException(422, "caller_number is required")
        base = public_base(request)
        record = body.get("record") is True  # one test call recorded, to measure it
        if body.get("demo") is True:
            # One phone, no agent: the caller hears their own words in English.
            # For measuring a direction alone; capped at 2 minutes.
            sid = await twilio_client.create_call(
                to=caller_number,
                from_=settings.twilio_number,
                twiml=stream_twiml(stream_url(base)),
                timeout_s=settings.ring_timeout_s,
                record=record,
                time_limit_s=120,
            )
            return {"demo": True, "call_sid": sid}
        agent_number = body.get("agent_number") or settings.agent_number
        bridge = new_bridge(body.get("briefing"))
        in_background(place_call(bridge, "caller", caller_number, base, record))
        in_background(place_call(bridge, "agent", agent_number, base, record))
        return {"bridge_id": bridge.id}

    @app.websocket("/twilio/stream")
    async def twilio_stream(websocket: WebSocket) -> None:
        await websocket.accept()
        state: dict = {"bridge": None, "role": None, "interpreter": None, "stream": None}

        async def on_start(start: twilio.Start) -> None:
            bridge = app.state.bridges.get(start.custom_parameters.get("bridge"))
            if bridge is not None:
                state["bridge"], state["role"] = bridge, start.custom_parameters.get("role")
                leg.use_detector(turn_detector(settings, role=state["role"]))
                leg.half_duplex = state["role"] == "caller" and settings.caller_half_duplex
                if state["role"] == "agent":
                    stream = agent_stream(settings, bridge.agent_to_caller)
                    if stream is not None:
                        await stream.start()  # ~0.1 s, while the agent picks up
                        leg.audio_tap, bridge.agent_stream = stream.tap, stream
                        state["stream"] = stream
                await bridge.attach(state["role"], leg)
            else:
                # Same path as a real caller, so demo numbers match the bridge.
                state["interpreter"] = Interpreter(
                    caller_pipeline(settings),
                    output=leg,
                    name="demo",
                    stream_voice=settings.stream_tts,
                    rejoin_ms=settings.caller_rejoin_ms or None,
                )
                leg.set_turn_handler(state["interpreter"].on_turn)
                state["interpreter"].warm_now()

        detector = turn_detector(settings)
        leg = PhoneLeg(websocket.send_text, on_start=on_start, detector=detector)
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
            if state["stream"] is not None:
                await state["stream"].close()
            log.info(
                "call %s (%s) ended | echo blocked %.1f s, interruptions %d, noises ignored %d",
                leg.call_sid,
                state["role"] or "demo",
                leg.echo_blocked_ms / 1000,
                leg.barge_ins,
                leg.noise_ignored,
            )

    return app


app = create_app()
