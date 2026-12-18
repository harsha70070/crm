"""Exotel (India) - outbound calls + Voicebot applet bidirectional WebSocket stream.

Setup (see docs/TELEPHONY.md):
1. In Exotel App Bazaar create a flow:  Voicebot applet (URL = wss://YOUR_HOST/ws/exotel)
   -> Passthru applet (URL = https://YOUR_HOST/telephony/exotel/passthru)
   -> on 302: Connect applet (your sales team number)   on 200: Hangup.
2. Put the flow's App ID in EXOTEL_APP_ID and your ExoPhone in EXOTEL_CALLER_ID.

Media: base64 audio frames over JSON. Default classic format is raw/slin 16-bit 8 kHz
mono PCM; newer accounts can choose mu-law. Set EXOTEL_MEDIA_FORMAT to match.
"""
from __future__ import annotations

import base64
import json
import logging

import httpx
from fastapi import WebSocket, WebSocketDisconnect
from sqlalchemy import select

from app.config import settings
from app.db import db_session
from app.models import Call, Lead
from app.telephony.base import load_call_context, set_call_status
from app.voice.audio import pcm16_to_ulaw, ulaw_to_pcm16
from app.voice.session import CallSession, Transport

log = logging.getLogger("nestweb.exotel")

TRANSFER_REQUESTS: set[str] = set()  # provider call ids that asked for a human


class ExotelProvider:
    name = "exotel"

    async def place_call(self, call: Call, lead: Lead) -> str:
        if not all([settings.exotel_sid, settings.exotel_api_key, settings.exotel_api_token,
                    settings.exotel_caller_id, settings.exotel_app_id]):
            raise RuntimeError("Exotel is not configured (EXOTEL_SID / API_KEY / API_TOKEN / CALLER_ID / APP_ID)")
        url = f"https://{settings.exotel_subdomain}/v1/Accounts/{settings.exotel_sid}/Calls/connect.json"
        flow_url = f"http://my.exotel.com/{settings.exotel_sid}/exoml/start_voice/{settings.exotel_app_id}"
        data = {
            "From": lead.phone,
            "CallerId": settings.exotel_caller_id,
            "Url": flow_url,
            "CallType": "trans",
            "TimeLimit": str(settings.max_call_seconds + 30),
            "TimeOut": "30",
            "StatusCallback": f"{settings.public_base_url}/telephony/exotel/status",
            "CustomField": str(call.id),
        }
        async with httpx.AsyncClient(timeout=15) as c:
            r = await c.post(url, data=data, auth=(settings.exotel_api_key, settings.exotel_api_token))
        if r.status_code >= 400:
            raise RuntimeError(f"Exotel error {r.status_code}: {r.text[:300]}")
        return r.json()["Call"]["Sid"]


class ExotelTransport(Transport):
    mode = "audio"
    sample_rate = 8000
    supports_transfer = True

    def __init__(self, ws: WebSocket, stream_sid: str, call_sid: str, media_format: str):
        self.ws = ws
        self.stream_sid = stream_sid
        self.call_sid = call_sid
        self.mulaw = media_format == "mulaw"
        self._residual = b""
        self.closed = False

    async def send_audio(self, pcm16: bytes) -> None:
        if self.closed:
            return
        data = self._residual + pcm16
        cut = len(data) - (len(data) % 320)  # Exotel expects chunks in multiples of 320 bytes
        self._residual = data[cut:]
        for i in range(0, cut, 3200):
            frame = data[i : i + 3200]
            payload = pcm16_to_ulaw(frame) if self.mulaw else frame
            await self.ws.send_text(json.dumps({"event": "media", "stream_sid": self.stream_sid,
                                                "media": {"payload": base64.b64encode(payload).decode()}}))

    async def clear_audio(self) -> None:
        self._residual = b""
        if not self.closed:
            await self.ws.send_text(json.dumps({"event": "clear", "stream_sid": self.stream_sid}))

    async def hangup(self) -> None:
        if not self.closed:
            self.closed = True
            await self.ws.close()  # flow continues to the Passthru applet

    async def transfer(self, number: str) -> bool:
        TRANSFER_REQUESTS.add(self.call_sid)  # Passthru will answer 302 -> Connect applet
        await self.hangup()
        return True


def _find_call_id(call_sid: str, custom: str | None) -> int | None:
    with db_session() as db:
        if custom and custom.isdigit():
            return int(custom)
        call = db.scalar(select(Call).where(Call.provider_call_id == call_sid))
        return call.id if call else None


async def handle_exotel_ws(ws: WebSocket) -> None:
    await ws.accept()
    session: CallSession | None = None
    transport: ExotelTransport | None = None
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            event = msg.get("event")
            if event == "start":
                start = msg.get("start", {}) or {}
                stream_sid = msg.get("stream_sid") or start.get("stream_sid", "")
                call_sid = start.get("call_sid") or msg.get("call_sid", "")
                custom = (start.get("custom_parameters") or {}).get("CustomField") if isinstance(
                    start.get("custom_parameters"), dict) else None
                call_id = _find_call_id(call_sid, custom)
                if call_id is None:
                    log.warning("Exotel stream for unknown call %s", call_sid)
                    await ws.close()
                    return
                _call, agent, lead, variables = load_call_context(call_id)
                transport = ExotelTransport(ws, stream_sid, call_sid, settings.exotel_media_format)
                session = CallSession(call_id=call_id, agent=agent, lead=lead, transport=transport,
                                      campaign_vars=variables)
                await session.start()
            elif event == "media" and session:
                raw = base64.b64decode(msg["media"]["payload"])
                session.on_audio(ulaw_to_pcm16(raw) if transport and transport.mulaw else raw)
            elif event == "stop":
                break
    except WebSocketDisconnect:
        pass
    finally:
        if transport:
            transport.closed = True
        if session and not session.ended:
            await session.end("caller_hung_up")


async def exotel_status_callback(form: dict) -> None:
    """Exotel StatusCallback: marks unanswered calls."""
    sid = form.get("CallSid", "")
    status = (form.get("Status") or "").lower()
    if status in ("no-answer", "busy", "failed", "canceled"):
        with db_session() as db:
            call = db.scalar(select(Call).where(Call.provider_call_id == sid))
            if call and call.status in ("queued", "ringing"):
                call_id = call.id
            else:
                return
        set_call_status(call_id, "no_answer" if status != "failed" else "failed")
        from app.analysis import finalize_call

        await finalize_call(call_id, [], {}, "no_answer", status, [], [], [])


def exotel_passthru_should_transfer(call_sid: str) -> bool:
    if call_sid in TRANSFER_REQUESTS:
        TRANSFER_REQUESTS.discard(call_sid)
        return True
    return False

