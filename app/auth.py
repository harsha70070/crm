"""Sign-in: username + password (ADMIN_USERNAME / ADMIN_PASSWORD), or the older ADMIN_TOKEN.

A successful sign-in returns a signed session token (valid 30 days) that the browser keeps and sends like the
old admin token. Changing ADMIN_PASSWORD signs everyone out. Nothing secret is stored in the code or database.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time
from collections import defaultdict, deque

from app.config import settings

SESSION_DAYS = 30
_attempts: dict[str, deque] = defaultdict(deque)


def auth_enabled() -> bool:
    return bool(settings.admin_token or settings.admin_password)


def auth_mode() -> str | None:
    if settings.admin_password:
        return "password"
    return "token" if settings.admin_token else None


def _key() -> bytes:
    material = f"nestweb-session|{settings.admin_username}|{settings.admin_password}|{settings.admin_token}"
    return hashlib.sha256(material.encode()).digest()


def make_session(username: str) -> str:
    exp = int(time.time()) + SESSION_DAYS * 86400
    body = f"{username}|{exp}"
    sig = hmac.new(_key(), body.encode(), hashlib.sha256).hexdigest()[:40]
    return "s." + base64.urlsafe_b64encode(f"{body}|{sig}".encode()).decode().rstrip("=")


def _valid_session(token: str) -> bool:
    try:
        raw = base64.urlsafe_b64decode(token[2:] + "=" * (-len(token[2:]) % 4)).decode()
        username, exp, sig = raw.rsplit("|", 2)
    except Exception:
        return False
    good = hmac.new(_key(), f"{username}|{exp}".encode(), hashlib.sha256).hexdigest()[:40]
    return hmac.compare_digest(sig, good) and int(exp) > time.time()


def token_ok(token: str) -> bool:
    """Is this bearer token allowed in? (no auth configured = open, for local use)"""
    if not auth_enabled():
        return True
    token = (token or "").strip()
    if not token:
        return False
    if settings.admin_token and hmac.compare_digest(token, settings.admin_token):
        return True
    return token.startswith("s.") and bool(settings.admin_password) and _valid_session(token)


def check_login(username: str, password: str, client: str) -> str | None:
    """Session token for correct credentials, else None. At most 10 tries per 15 minutes per address."""
    q = _attempts[client]
    now = time.time()
    while q and now - q[0] > 900:
        q.popleft()
    if len(q) >= 10:
        raise PermissionError("Too many attempts. Try again in 15 minutes.")
    q.append(now)
    if not settings.admin_password:
        return None
    user_ok = hmac.compare_digest((username or "").strip().lower(), settings.admin_username.strip().lower())
    pass_ok = hmac.compare_digest(password or "", settings.admin_password)
    if user_ok and pass_ok:
        q.clear()
        return make_session(settings.admin_username)
    return None
