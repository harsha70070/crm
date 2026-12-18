"""Browser channels: a text simulator (works offline) and a real voice call from the browser mic.

/ws/simulator     JSON in/out. Client sends {"type":"user","text":"..."}.
/ws/browser-call  Client sends binary PCM16 16 kHz mono; server sends binary PCM16 16 kHz
                  audio plus JSON events (transcript, clear, language_switch, ...).
"""
from __future__ import annotations

import asyncio
import json

from fastapi import WebSocket, WebSocketDisconnect

from app.config import settings
from app.telephony.base import create_call, load_call_context
from app.voice.session import CallSession, Transport


class SimulatorTransport(Transport):
    mode = "text"

    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.closed = False

    async def send_event(self, event: dict) -> None:
        if not self.closed:
            await self.ws.send_text(json.dumps(event, ensure_ascii=False, default=str))

    async def hangup(self) -> None:
        if not self.closed:
            await self.send_event({"type": "hangup"})


class BrowserAudioTransport(Transport):
    mode = "audio"
    sample_rate = 16000

    def __init__(self, ws: WebSocket):
        self.ws = ws
        self.closed = False

    async def send_audio(self, pcm16: bytes) -> None:
        if not self.closed:
            await self.ws.send_bytes(pcm16)

    async def clear_audio(self) -> None:
        await self.send_event({"type": "clear"})

    async def send_event(self, event: dict) -> None:
        if not self.closed:
            await self.ws.send_text(json.dumps(event, ensure_ascii=False, default=str))

    async def hangup(self) -> None:
        if not self.closed:
            await self.send_event({"type": "hangup"})


async def _finish(ws: WebSocket, transport, session: CallSession) -> None:
    """Close a browser channel. If the agent ended the call, let the goodbye play and the
    hangup/call_ended events reach the page first, then close the socket cleanly."""
    if session.ended:
        try:
            await asyncio.wait_for(session.finished.wait(), timeout=20)
        except asyncio.TimeoutError:
            pass
    transport.closed = True
    if not session.ended:
        await session.end("tester_hung_up")
    try:
        await ws.close()
    except Exception:
        pass


def _agent_exists(agent_id: int) -> bool:
    from app.db import db_session
    from app.models import Agent

    with db_session() as db:
        return db.get(Agent, agent_id) is not None


async def handle_simulator(ws: WebSocket, agent_id: int, lead_id: int | None) -> None:
    await ws.accept()
    if not _agent_exists(agent_id):
        await ws.send_text(json.dumps({"type": "error", "message": "That AI agent doesn't exist any more. Pick another agent."}))
        await ws.close()
        return
    call_id = create_call(lead_id, agent_id, None, channel="simulator", provider="simulator", direction="test")
    _call, agent, lead, variables = load_call_context(call_id)
    transport = SimulatorTransport(ws)
    session = CallSession(call_id=call_id, agent=agent, lead=lead, transport=transport, campaign_vars=variables)
    await session.start()
    try:
        while not session.ended:
            msg = json.loads(await ws.receive_text())
            if msg.get("type") == "user":
                await session.user_said(msg.get("text", ""), msg.get("lang"))
            elif msg.get("type") == "hangup":
                break
    except WebSocketDisconnect:
        pass
    finally:
        await _finish(ws, transport, session)


async def handle_browser_call(ws: WebSocket, agent_id: int, lead_id: int | None) -> None:
    await ws.accept()
    if not settings.voice_ready:
        await ws.send_text(json.dumps({"type": "error", "message": "Voice test needs SARVAM_API_KEY (or Azure Speech). "
                                                                   "Use the text simulator meanwhile."}))
        await ws.close()
        return
    if not _agent_exists(agent_id):
        await ws.send_text(json.dumps({"type": "error", "message": "That AI agent doesn't exist any more. Pick another agent."}))
        await ws.close()
        return
    call_id = create_call(lead_id, agent_id, None, channel="web", provider="browser", direction="test")
    await _run_voice(ws, call_id, BrowserAudioTransport(ws))


async def _run_voice(ws: WebSocket, call_id: int, transport: "BrowserAudioTransport") -> None:
    _call, agent, lead, variables = load_call_context(call_id)
    session = CallSession(call_id=call_id, agent=agent, lead=lead, transport=transport, campaign_vars=variables)
    await session.start()
    try:
        while not session.ended:
            msg = await ws.receive()
            if msg.get("bytes"):
                session.on_audio(msg["bytes"])
            elif msg.get("text"):
                data = json.loads(msg["text"])
                if data.get("type") == "hangup":
                    break
            elif msg.get("type") == "websocket.disconnect":
                break
    except WebSocketDisconnect:
        pass
    finally:
        await _finish(ws, transport, session)


# ---------------------------------------------------------------- public "talk to our AI" link
PUBLIC_EVENTS = {"call_started", "transcript", "partial", "clear", "language_switch", "hangup", "call_ended", "error"}
_public_active: set[int] = set()


class PublicAudioTransport(BrowserAudioTransport):
    """Same audio as the voice test, but the visitor only sees the conversation, not CRM tool events."""

    async def send_event(self, event: dict) -> None:
        if event.get("type") in PUBLIC_EVENTS:
            event = {k: v for k, v in event.items() if k in ("type", "role", "text", "lang", "language", "reason", "message")}
            await super().send_event(event)


def _public_lead(name: str, phone: str, callback_ok: bool) -> int:
    from sqlalchemy import select

    from app.db import db_session
    from app.models import Lead, utcnow

    with db_session() as db:
        lead = db.scalar(select(Lead).where(Lead.phone == phone))
        if lead is None:
            lead = Lead(name=name, phone=phone, source="web call link", status="new")
            db.add(lead)
        elif name and not lead.name:
            lead.name = name
        if callback_ok and not lead.consent:
            lead.consent, lead.consent_source, lead.consent_at = True, "web call link: agreed to be called back", utcnow()
        db.flush()
        return lead.id


def _public_calls_today() -> int:
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from sqlalchemy import func, select

    from app.db import db_session
    from app.models import Call

    try:
        tz = ZoneInfo(settings.timezone)
    except Exception:
        tz = timezone.utc
    start = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).replace(tzinfo=None)
    with db_session() as db:
        return db.scalar(select(func.count(Call.id)).where(Call.direction == "web", Call.started_at >= start)) or 0


async def handle_public_call(ws: WebSocket, agent_id: int, name: str, phone: str, callback_ok: bool) -> None:
    from app.compliance import normalize_phone

    await ws.accept()

    async def refuse(message: str) -> None:
        await ws.send_text(json.dumps({"type": "error", "message": message}))
        await ws.close()

    if not settings.voice_ready:
        return await refuse("Voice calls aren't switched on yet. Please try again later.")
    if not _agent_exists(agent_id):
        return await refuse("This link is no longer active.")
    number = normalize_phone(phone)
    if not number:
        return await refuse("Please enter a valid phone number.")
    if len(_public_active) >= settings.public_call_max_concurrent:
        return await refuse("All our lines are busy. Please try again in a minute.")
    if _public_calls_today() >= settings.public_call_daily_limit:
        return await refuse("We've reached today's limit for web calls. Please try again tomorrow.")
    lead_id = _public_lead((name or "").strip()[:120], number, callback_ok)
    call_id = create_call(lead_id, agent_id, None, channel="web", provider="browser", direction="web")
    _public_active.add(call_id)
    try:
        await _run_voice(ws, call_id, PublicAudioTransport(ws))
    finally:
        _public_active.discard(call_id)
