"""CSV feeds for spreadsheets and BI tools.

Point Google Sheets (=IMPORTDATA), Excel (Data > From Web) or Power BI (Web source) at these URLs.
With ADMIN_TOKEN set, add ?token=YOUR_TOKEN to the URL. Files start with a UTF-8 BOM so Excel shows
Hindi, Telugu and Kannada correctly.
"""
from __future__ import annotations

import csv
import io
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.calls import RESULT_BUCKETS, results
from app.api.common import require_auth
from app.config import settings
from app.db import get_db
from app.models import Call, Campaign, Lead

router = APIRouter(prefix="/api/export", dependencies=[Depends(require_auth)])

LANG_NAME = {"en": "English", "hi": "Hindi", "te": "Telugu", "kn": "Kannada", "ta": "Tamil"}
BUCKET_NAME = {"callback": "Call back", "interested": "Interested", "maybe": "Maybe",
               "not_interested": "Not interested", "unreached": "Not reached yet"}


def _tz():
    try:
        return ZoneInfo(settings.timezone)
    except Exception:  # pragma: no cover
        return ZoneInfo("UTC")


def _local(dt) -> str:
    if not dt:
        return ""
    from datetime import datetime, timezone
    if isinstance(dt, str):
        dt = datetime.fromisoformat(dt)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_tz()).strftime("%Y-%m-%d %H:%M")


def _csv(name: str, header: list[str], rows: list[list]) -> Response:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    w.writerows(rows)
    return Response("﻿" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _langs(ls) -> str:
    return " > ".join(LANG_NAME.get(x, x) for x in (ls or []))


@router.get("/results.csv")
def results_csv(bucket: str = "", days: int = 30, db: Session = Depends(get_db)):
    """One row per person from their latest call. ?bucket=callback for just the call-back list."""
    r = results(days=days, db=db)
    header = ["Group", "Name", "Phone", "Language", "Outcome", "Scheduled for", "AI conclusion", "Next step",
              "Lead score", "City", "Company", "Last call", "Call length (s)", "Attempts", "Call ID", "Lead ID"]
    rows = []
    for b in RESULT_BUCKETS:
        if bucket and b != bucket:
            continue
        for it in r["buckets"][b]["items"]:
            rows.append([BUCKET_NAME[b], it["name"], it["phone"], LANG_NAME.get(it["language"], it["language"]),
                         it["outcome"].replace("_", " "), _local((it["task"] or {}).get("due_at")), it["summary"],
                         it["next_step"], it["score"], it["city"], it["company"], _local(it["when"]),
                         it["duration_s"], it["attempts"], it["call_id"], it["lead_id"]])
    return _csv(f"call-results{'-' + bucket if bucket else ''}.csv", header, rows)


@router.get("/calls.csv")
def calls_csv(db: Session = Depends(get_db)):
    calls = db.scalars(select(Call).order_by(Call.id.desc())).all()
    leads = {l.id: l for l in db.scalars(select(Lead)).all()}
    camps = {c.id: c.name for c in db.scalars(select(Campaign)).all()}
    header = ["Call ID", "Started", "Lead", "Phone", "Campaign", "Direction", "Channel", "Status", "Outcome",
              "Languages", "Length (s)", "Lead score", "Sentiment", "AI conclusion", "Next step", "Business", "City",
              "Need", "Budget", "Timeline", "Interest", "Ended because", "Est. cost (INR)"]
    rows = []
    for c in calls:
        lead = leads.get(c.lead_id)
        ex = c.extracted or {}
        rows.append([c.id, _local(c.started_at), (lead.name or lead.phone) if lead else "", lead.phone if lead else "",
                     camps.get(c.campaign_id, ""), c.direction, c.channel, c.status, c.outcome.replace("_", " "),
                     _langs(c.languages_used), c.duration_s, c.score, c.sentiment, c.summary, ex.get("next_step", ""),
                     ex.get("business_type", ""), ex.get("city", ""), ex.get("need", ""), ex.get("budget", ""),
                     ex.get("timeline", ""), ex.get("interest_level", ""), c.end_reason.replace("_", " "),
                     c.cost_estimate_inr])
    return _csv("calls.csv", header, rows)


@router.get("/leads.csv")
def leads_csv(db: Session = Depends(get_db)):
    leads = db.scalars(select(Lead).order_by(Lead.id)).all()
    header = ["Lead ID", "Name", "Phone", "Email", "Company", "City", "Business type", "Preferred language",
              "Status", "Score", "Tags", "Consent", "Consent source", "Do not call", "Attempts", "Last called",
              "Last summary", "Source", "Notes", "Created"]
    rows = [[l.id, l.name, l.phone, l.email, l.company, l.city, l.business_type,
             LANG_NAME.get(l.preferred_language, l.preferred_language), l.status, l.score, ";".join(l.tags or []),
             "yes" if l.consent else "no", l.consent_source, "yes" if l.dnd else "no", l.attempts,
             _local(l.last_called_at), l.last_summary, l.source, l.notes, _local(l.created_at)] for l in leads]
    return _csv("leads.csv", header, rows)
