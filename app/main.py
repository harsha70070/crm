"""NestWeb CRM - AI voice calling agent + CRM.

Run:  uvicorn app.main:app --reload     then open http://localhost:8000
"""
from __future__ import annotations

import asyncio
import json
import logging
from html import escape
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.api import agents, calls, campaigns, crm, exports
from app.config import settings
from app.db import init_db
from app.dialer import get_dialer, recover_stale_calls
from app.events import bus

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("nestweb")
STATIC = Path(__file__).resolve().parent.parent / "static"


STARTUP_ERROR: str = ""


def _redact(text: str) -> str:
    import re

    return re.sub(r"(\w+://[^:/@\s]+:)[^@\s]+@", r"\1****@", text)[:600]


@asynccontextmanager
async def lifespan(app: FastAPI):
    global STARTUP_ERROR
    try:
        init_db()
    except Exception as e:  # keep serving so the problem is visible instead of a dead server
        STARTUP_ERROR = _redact(f"Database connection failed: {e.__class__.__name__}: {e}")
        log.error("%s (check DATABASE_URL)", STARTUP_ERROR)
        yield
        return
    recover_stale_calls()
    if settings.seed_demo_data:
        from app.seed import seed_if_empty

        if seed_if_empty():
            log.info("Seeded demo data")
    from app.seed import ensure_starter_agents

    from app.voice.isolation import start_background_load

    start_background_load()  # voice isolation model downloads in the background (if licensed)
    if settings.sarvam_api_key:
        from app.voice.tts.sarvam_tts import check_native_voices

        asyncio.create_task(check_native_voices())  # swaps out any native voice Sarvam refuses
    if ensure_starter_agents():
        log.info("Created the starter real estate agent")
    if not (settings.admin_token or settings.admin_password) and not settings.public_base_url.startswith("http://localhost"):
        log.warning("ADMIN_TOKEN is empty: anyone who can reach this server can open the dashboard. Set ADMIN_TOKEN in .env.")
    if settings.seed_demo_data and settings.telephony_provider != "demo":
        log.warning("SEED_DEMO_DATA=1 with a real phone provider: set SEED_DEMO_DATA=0 for production.")
    dialer = get_dialer()
    dialer.start()
    log.info("Providers: STT=%s TTS=%s LLM=%s telephony=%s",
             settings.resolved_stt_provider, settings.resolved_tts_provider,
             settings.resolved_llm_provider, settings.telephony_provider)
    yield
    await dialer.stop()


app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def startup_error_page(request, call_next):
    if STARTUP_ERROR and request.url.path not in ("/ping", "/api/health"):
        return HTMLResponse(
            "<!doctype html><meta name=viewport content='width=device-width'><title>NestWeb CRM: setup problem</title>"
            "<body style='font-family:system-ui;padding:32px;max-width:640px;margin:auto;line-height:1.5'>"
            "<h1>NestWeb CRM can't reach its database</h1><p>The server is running, but the database link "
            "(<code>DATABASE_URL</code>) didn't work, so nothing can be saved yet.</p>"
            f"<pre style='white-space:pre-wrap;background:#f4f5f8;padding:12px;border-radius:8px'>{escape(STARTUP_ERROR)}</pre>"
            "<p>Fix: copy the connection string again from Neon (Connect, pooling off) and paste it as the secret "
            "<code>DATABASE_URL</code> in Cloudflare. It must start with <code>postgresql://</code> with no quotes, "
            "spaces or <code>psql</code> in front. Then reload this page.</p>", status_code=503)
    return await call_next(request)
for r in (crm.router, agents.router, campaigns.router, calls.router, exports.router, calls.public_router):
    app.include_router(r)


def _ws_authorized(token: str) -> bool:
    from app.auth import token_ok

    return token_ok(token)


@app.post("/api/login")
async def login(request: Request):
    """Username + password -> a 30-day session token the dashboard keeps."""
    from app.auth import check_login

    body = await request.json()
    client = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")
    try:
        token = check_login(str(body.get("username", "")), str(body.get("password", "")), client)
    except PermissionError as e:
        return JSONResponse({"ok": False, "error": str(e)}, status_code=429)
    if not token:
        return JSONResponse({"ok": False, "error": "Wrong username or password."}, status_code=401)
    return {"ok": True, "token": token}


# ---------------------------------------------------------------- WebSockets
@app.websocket("/ws/live")
async def ws_live(ws: WebSocket, token: str = Query(default="")):
    """Live dashboard feed: transcripts, language switches, call start/end, latency."""
    if not _ws_authorized(token):
        await ws.close(code=4401)
        return
    await ws.accept()
    q = bus.subscribe()
    try:
        while True:
            event = await q.get()
            await ws.send_text(json.dumps(event, ensure_ascii=False, default=str))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        bus.unsubscribe(q)


@app.websocket("/ws/simulator")
async def ws_simulator(ws: WebSocket, agent_id: int, lead_id: int | None = None, token: str = Query(default="")):
    if not _ws_authorized(token):
        await ws.close(code=4401)
        return
    from app.telephony.web import handle_simulator

    await handle_simulator(ws, agent_id, lead_id)


@app.websocket("/ws/browser-call")
async def ws_browser_call(ws: WebSocket, agent_id: int, lead_id: int | None = None, token: str = Query(default="")):
    if not _ws_authorized(token):
        await ws.close(code=4401)
        return
    from app.telephony.web import handle_browser_call

    await handle_browser_call(ws, agent_id, lead_id)


@app.websocket("/ws/public-call")
async def ws_public_call(ws: WebSocket, t: str, name: str = "", phone: str = "", callback: int = 0):
    """Voice call from a shared "talk to our AI" link. Authorised by the signed link, not the admin token."""
    from app.share import agent_from_token
    from app.telephony.web import handle_public_call

    agent_id = agent_from_token(t)
    if agent_id is None:
        await ws.close(code=4403)
        return
    await handle_public_call(ws, agent_id, name, phone, bool(callback))


@app.websocket("/ws/exotel")
async def ws_exotel(ws: WebSocket):
    from app.telephony.exotel import handle_exotel_ws

    await handle_exotel_ws(ws)


@app.websocket("/ws/twilio")
async def ws_twilio(ws: WebSocket):
    from app.telephony.twilio import handle_twilio_ws

    await handle_twilio_ws(ws)


# ---------------------------------------------------------------- telco webhooks
@app.post("/telephony/exotel/status")
async def exotel_status(request: Request):
    from app.telephony.exotel import exotel_status_callback

    form = dict(await request.form())
    asyncio.create_task(exotel_status_callback(form))
    return {"ok": True}


@app.api_route("/telephony/exotel/passthru", methods=["GET", "POST"])
async def exotel_passthru(request: Request):
    """Exotel Passthru after the Voicebot applet: 302 -> Connect (human transfer), 200 -> Hangup."""
    from app.telephony.exotel import exotel_passthru_should_transfer

    params = dict(request.query_params)
    if request.method == "POST":
        params.update(dict(await request.form()))
    if exotel_passthru_should_transfer(params.get("CallSid", "")):
        return Response(status_code=302)
    return Response(status_code=200)


@app.post("/telephony/twilio/status")
async def twilio_status(request: Request):
    form = dict(await request.form())
    status = form.get("CallStatus", "")
    if status in ("no-answer", "busy", "failed", "canceled"):
        from sqlalchemy import select

        from app.analysis import finalize_call
        from app.db import db_session
        from app.models import Call

        with db_session() as db:
            call = db.scalar(select(Call).where(Call.provider_call_id == form.get("CallSid", "")))
            if not call or call.status not in ("queued", "ringing"):
                return {"ok": True}
            call.status = "no_answer" if status != "failed" else "failed"
            call_id = call.id
        asyncio.create_task(finalize_call(call_id, [], {}, "no_answer", status, [], [], []))
    return {"ok": True}


# ---------------------------------------------------------------- frontend (installable web app)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/talk/{token}")
def talk_page(token: str):
    from app.share import agent_from_token

    if agent_from_token(token) is None:
        return HTMLResponse("<!doctype html><meta name=viewport content='width=device-width'><title>Link not active</title>"
                            "<body style='font-family:system-ui;padding:40px;max-width:480px;margin:auto'>"
                            "<h1>This link isn't active</h1><p>Ask the company that shared it for a new link.</p>", status_code=404)
    return FileResponse(STATIC / "talk.html", headers={"Cache-Control": "no-cache", "Referrer-Policy": "no-referrer"})


@app.get("/api/public/talk/{token}")
def talk_info(token: str):
    from app.db import db_session
    from app.models import Agent
    from app.share import agent_from_token

    agent_id = agent_from_token(token)
    with db_session() as db:
        agent = db.get(Agent, agent_id) if agent_id else None
        if not agent:
            return JSONResponse({"detail": "This link isn't active"}, status_code=404)
        return {"persona": agent.persona_name, "company": agent.company_name, "languages": agent.languages or ["en"],
                "voice_ready": settings.voice_ready}


@app.get("/ping")
def ping():
    """Readiness check used by the Cloudflare container wrapper."""
    return Response("ok", media_type="text/plain")


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/favicon.ico")
def favicon():
    return FileResponse(STATIC / "icons" / "favicon-32.png", media_type="image/png")


@app.exception_handler(RuntimeError)
async def runtime_error(_req: Request, exc: RuntimeError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})
