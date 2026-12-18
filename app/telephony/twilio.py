"""Twilio - outbound calls + Media Streams (bidirectional, mu-law 8 kHz).

Useful for testing from outside India or for international numbers. For Indian
customers, prefer an Indian provider such as Exotel (local numbers, TRAI compliance).
"""
from __future__ import annotations

import base64
import json
import logging
from xml.sax.saxutils import escape

import httpx
from fastapi import WebSocket, WebSocketDisconnect

from app.config import settings
from app.models import Call, Lead
from app.telephony.base import load_call_context
from app.voice.audio import pcm16_to_ulaw, ulaw_to_pcm16
from app.voice.session import CallSession, Transport

log = logging.getLogger("nestweb.twilio")
API = "https://api.twilio.com/2010-04-01/Accounts/{sid}"


class TwilioProvider:
    name = "twilio"

    async def place_call(self, call: Call, lead: Lead) -> str:
        if not all([settings.twilio_account_sid, settings.twilio_auth_token, settings.twilio_from_number]):
            raise RuntimeError("Twilio is not configured")
        twiml = (f'<Response><Connect><Stream url="{escape(settings.ws_base_url)}/ws/twilio">'
                 f'<Parameter name="call_id" value="{call.id}"/></Stream></Connect></Response>')
        data = {"To": lead.phone, "From": settings.twilio_from_number, "Twiml": twiml,
                "StatusCallback": f"{settings.public_base_url}/telephony/twilio/status",
                "TimeLimit": str(settings.max_call_seconds + 30), "MachineDetection": "Enable"}
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(API.format(sid=settings.twilio_account_sid) + "/Calls.json", data=data,
                             auth=(settings.twilio_account_sid, settings.twilio_auth_token))
        if r.status_code >= 400:
            raise RuntimeError(f"Twilio error {r.status_code}: {r.text[:300]}")
        return r.json()["sid"]


async def _update_call(call_sid: str, **data) -> None:
    async with httpx.AsyncClient(timeout=10) as c:
        await c.post(API.format(sid=settings.twilio_account_sid) + f"/Calls/{call_sid}.json", data=data,
                     auth=(settings.twilio_account_sid, settings.twilio_auth_token))


class TwilioTransport(Transport):
    mode = "audio"
    sample_rate = 8000
    supports_transfer = True

    def __init__(self, ws: WebSocket, stream_sid: str, call_sid: str):
        self.ws, self.stream_sid, self.call_sid = ws, stream_sid, call_sid
        self.closed = False
        self.transferred = False

    async def send_audio(self, pcm16: bytes) -> None:
        if self.closed:
            return
        payload = base64.b64encode(pcm16_to_ulaw(pcm16)).decode()
        await self.ws.send_text(json.dumps({"event": "media", "streamSid": self.stream_sid,
                                            "media": {"payload": payload}}))

    async def clear_audio(self) -> None:
        if not self.closed:
            await self.ws.send_text(json.dumps({"event": "clear", "streamSid": self.stream_sid}))

    async def hangup(self) -> None:
        if self.closed or self.transferred:
            return
        self.closed = True
        try:
            await _update_call(self.call_sid, Status="completed")
        except Exception as e:  # pragma: no cover
            log.warning("twilio hangup failed: %s", e)

    async def transfer(self, number: str) -> bool:
        if not number:
            return False
        self.transferred = True
        await _update_call(self.call_sid, Twiml=f"<Response><Dial>{escape(number)}</Dial></Response>")
        return True


async def handle_twilio_ws(ws: WebSocket) -> None:
    await ws.accept()
    session: CallSession | None = None
    transport: TwilioTransport | None = None
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            ev = msg.get("event")
            if ev == "start":
                start = msg["start"]
                call_id = int(start.get("customParameters", {}).get("call_id", 0))
                _call, agent, lead, variables = load_call_context(call_id)
                transport = TwilioTransport(ws, start["streamSid"], start["callSid"])
                session = CallSession(call_id=call_id, agent=agent, lead=lead, transport=transport,
                                      campaign_vars=variables)
                await session.start()
            elif ev == "media" and session:
                session.on_audio(ulaw_to_pcm16(base64.b64decode(msg["media"]["payload"])))
            elif ev == "stop":
                break
    except WebSocketDisconnect:
        pass
    finally:
        if transport:
            transport.closed = True
        if session and not session.ended:
            await session.end("caller_hung_up")
