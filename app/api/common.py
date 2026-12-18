"""Shared API helpers: auth + serialisation."""
from __future__ import annotations

from datetime import datetime

from fastapi import Header, HTTPException, Query

from app.config import settings


def require_auth(authorization: str = Header(default=""), token: str = Query(default="")) -> None:
    """Simple bearer-token auth. Set ADMIN_TOKEN in production; empty disables auth (local only)."""
    if not settings.admin_token:
        return
    supplied = authorization.removeprefix("Bearer ").strip() or token
    if supplied != settings.admin_token:
        raise HTTPException(status_code=401, detail="Unauthorized")


def to_dict(obj, exclude: set[str] | None = None) -> dict:
    out = {}
    for col in obj.__table__.columns:
        if exclude and col.name in exclude:
            continue
        v = getattr(obj, col.name)
        if isinstance(v, datetime):
            v = v.isoformat() + "Z"
        out[col.name] = v
    return out
