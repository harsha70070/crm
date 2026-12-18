"""Compliance guard-rails checked before every outbound call.

Built around India's TRAI TCCCPR rules as amended (2025-2026). This is engineering
support, NOT legal advice: confirm your obligations with a telecom lawyer and your
telecom provider (TSP) before going live.

What the code enforces:
- Internal do-not-call list (opt-outs captured on calls are added automatically).
- Explicit consent required per campaign (default ON).
- Calling window + allowed weekdays per campaign (local time).
- Max attempts per lead.
- AI disclosure: every opening line must identify the caller as an AI assistant.
What YOU must do outside the code (see docs/COMPLIANCE.md):
- Register as a principal entity / use a TSP-allotted commercial number series, and
  pre-declare automated (A2P) calling to your TSP.
- Scrub against the national DND / preference registry via your TSP or DLT platform.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Campaign, DNDEntry, Lead
from app.voice.tools import now_local

AI_DISCLOSURE_WORDS = re.compile(r"\bAI\b|artificial|virtual assistant|एआई|ఏఐ|ಎಐ", re.I)


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) == 10:
        digits = "91" + digits
    if digits.startswith("0") and len(digits) == 11:
        digits = "91" + digits[1:]
    return "+" + digits if 11 <= len(digits) <= 15 else ""  # E.164: country code + number


@dataclass
class Check:
    ok: bool
    reason: str = ""


def in_calling_window(campaign: Campaign, at: datetime | None = None) -> Check:
    at = at or now_local()
    if campaign.days and at.weekday() not in campaign.days:
        return Check(False, "outside allowed days")
    hhmm = at.strftime("%H:%M")
    if not (campaign.window_start <= hhmm < campaign.window_end):
        return Check(False, f"outside calling window {campaign.window_start}-{campaign.window_end}")
    return Check(True)


def is_on_dnd(db: Session, phone: str) -> bool:
    return db.scalar(select(DNDEntry).where(DNDEntry.phone == normalize_phone(phone))) is not None


def can_call(db: Session, lead: Lead, campaign: Campaign | None, attempts: int = 0) -> Check:
    if not lead.phone:
        return Check(False, "no phone number")
    if lead.dnd or is_on_dnd(db, lead.phone):
        return Check(False, "on do-not-call list")
    if campaign is not None:
        if campaign.require_consent and not lead.consent:
            return Check(False, "no recorded consent")
        if attempts >= campaign.max_attempts:
            return Check(False, "max attempts reached")
    return Check(True)


def add_to_dnd(db: Session, phone: str, reason: str = "opted out on call") -> None:
    p = normalize_phone(phone)
    if not p:
        return
    if not db.scalar(select(DNDEntry).where(DNDEntry.phone == p)):
        db.add(DNDEntry(phone=p, reason=reason))
    lead = db.scalar(select(Lead).where(Lead.phone == p))
    if lead:
        lead.dnd = True
        lead.status = "dnd"
    audit(db, "dnd_added", f"phone:{p}", reason)


def opening_discloses_ai(text: str) -> bool:
    return bool(AI_DISCLOSURE_WORDS.search(text or ""))


def audit(db: Session, action: str, entity: str = "", detail: str = "", actor: str = "system") -> None:
    db.add(AuditLog(action=action, entity=entity, detail=detail[:2000], actor=actor))


PII_PATTERNS = [
    (re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), "[ID-REDACTED]"),          # Aadhaar-like 12 digits
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[CARD-REDACTED]"),            # card-like
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[EMAIL]"),
    (re.compile(r"(?<!\d)(?:\+?91[ -]?)?[6-9]\d{9}(?!\d)"), "[PHONE]"),
]


def redact(text: str) -> str:
    for rx, repl in PII_PATTERNS:
        text = rx.sub(repl, text)
    return text
