"""Shareable "talk to our AI" links: anyone with the link can have a voice conversation with an agent
from their own phone or laptop browser, with no phone line and no access to the CRM.

A link looks like /talk/3-k9Qx...: the agent id plus a signature made with a server secret, so links can't
be guessed for other agents. Change SHARE_SECRET (or delete the .share_secret file) to revoke every link.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from pathlib import Path

from app.config import settings

_SECRET_FILE = Path(__file__).resolve().parent.parent / ".share_secret"
_cached: bytes | None = None


def _secret() -> bytes:
    global _cached
    if settings.share_secret:
        return settings.share_secret.encode()
    if settings.admin_token:  # stable across restarts on hosts with a temporary disk (Cloudflare, Render...)
        return hashlib.sha256(b"nestweb-share:" + settings.admin_token.encode()).hexdigest().encode()
    if settings.admin_password:  # (changing the password then changes share links: set SHARE_SECRET to avoid that)
        return hashlib.sha256(b"nestweb-share:" + settings.admin_password.encode()).hexdigest().encode()
    if _cached is None:
        try:
            _cached = _SECRET_FILE.read_bytes().strip()
        except OSError:
            _cached = b""
        if not _cached:
            _cached = secrets.token_urlsafe(32).encode()
            try:
                _SECRET_FILE.write_bytes(_cached)
            except OSError:  # read-only disk: links last until restart
                pass
    return _cached


def link_token(agent_id: int) -> str:
    mac = hmac.new(_secret(), f"talk:{agent_id}".encode(), hashlib.sha256).digest()
    return f"{agent_id}-{base64.urlsafe_b64encode(mac[:12]).decode().rstrip('=')}"


def agent_from_token(token: str) -> int | None:
    try:
        agent_part, _ = token.split("-", 1)
        agent_id = int(agent_part)
    except (ValueError, AttributeError):
        return None
    return agent_id if hmac.compare_digest(link_token(agent_id), token) else None
