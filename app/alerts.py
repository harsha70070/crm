"""Booking alerts: tell the owner's phone the moment a caller books a site visit, demo or callback.

Channels (set any of them as Cloudflare secrets/variables; all are optional):
  ALERT_NTFY_TOPIC      free push notifications with the ntfy app (no account). Pick a long random topic name,
                        e.g. nestweb-alerts-7f3k9q2x, and subscribe to the same name in the ntfy app.
  ALERT_NTFY_SERVER     defaults to https://ntfy.sh
  ALERT_TELEGRAM_BOT_TOKEN + ALERT_TELEGRAM_CHAT_ID   a Telegram bot message instead / as well.
"""
from __future__ import annotations

import logging
import os

import httpx

log = logging.getLogger("nestweb.alerts")

BOOKING_TYPES = {"site_visit": "Site visit booked", "demo": "Demo booked", "meeting": "Meeting booked",
                 "callback": "Callback requested"}


def channels() -> list[str]:
    out = []
    if os.getenv("ALERT_NTFY_TOPIC", "").strip():
        out.append("ntfy")
    if os.getenv("ALERT_TELEGRAM_BOT_TOKEN", "").strip() and os.getenv("ALERT_TELEGRAM_CHAT_ID", "").strip():
        out.append("telegram")
    return out


async def notify(title: str, message: str, url: str = "", priority: str = "high") -> list[str]:
    """Send to every configured channel. Returns the channels that accepted it. Never raises."""
    sent: list[str] = []
    async with httpx.AsyncClient(timeout=8) as c:
        topic = os.getenv("ALERT_NTFY_TOPIC", "").strip()
        if topic:
            server = os.getenv("ALERT_NTFY_SERVER", "https://ntfy.sh").rstrip("/")
            try:
                # JSON publishing keeps non-ASCII (Telugu, Tamil names...) intact.
                body = {"topic": topic, "title": title, "message": message, "priority": 4 if priority == "high" else 3,
                        "tags": ["house"]}
                if url:
                    body["click"] = url
                    body["actions"] = [{"action": "view", "label": "Open in CRM", "url": url}]
                r = await c.post(server, json=body)
                r.raise_for_status()
                sent.append("ntfy")
            except Exception as e:
                log.warning("ntfy alert failed: %s", e)
        token, chat = os.getenv("ALERT_TELEGRAM_BOT_TOKEN", "").strip(), os.getenv("ALERT_TELEGRAM_CHAT_ID", "").strip()
        if token and chat:
            try:
                text = f"{title}\n{message}" + (f"\n{url}" if url else "")
                r = await c.post(f"https://api.telegram.org/bot{token}/sendMessage",
                                 json={"chat_id": chat, "text": text, "disable_web_page_preview": True})
                r.raise_for_status()
                sent.append("telegram")
            except Exception as e:
                log.warning("telegram alert failed: %s", e.__class__.__name__)  # never log the token
    return sent


def booking_message(kind: str, lead_name: str, phone: str, when_text: str, call: dict, base_url: str) -> tuple[str, str, str]:
    ex = call.get("extracted") or {}
    bits = [b for b in (ex.get("project") if ex.get("project") not in (None, "", "None fits") else "",
                        ex.get("configuration"), ex.get("budget") and f"budget {ex['budget']}",
                        ex.get("preferred_location") or ex.get("city")) if b]
    title = f"{BOOKING_TYPES.get(kind, 'New booking')}: {lead_name or phone}"
    lines = [f"{when_text}" if when_text else "", ", ".join(bits), f"Phone: {phone}" if phone else "",
             (call.get("summary") or "")[:220]]
    url = f"{base_url.rstrip('/')}/#call-{call['id']}" if base_url else ""
    return title, "\n".join(l for l in lines if l), url
