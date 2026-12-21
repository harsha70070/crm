"""Post-call processing: AI analysis -> CRM updates -> tasks -> webhooks."""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

import httpx

from app.config import settings
from app.db import db_session
from app.events import bus
from app.models import Agent, Call, Lead, Task, utcnow
from app.voice.llm.base import create_llm
from app.voice.prompts import ANALYSIS_SYSTEM, build_analysis_prompt

log = logging.getLogger("nestweb.analysis")

# Rough all-in cost per connected minute (telephony + STT + TTS + LLM). Tune with your real rates.
COST_PER_MIN_INR = float(__import__("os").environ.get("COST_PER_MIN_INR", "2.5"))

OUTCOME_TO_STATUS = {
    "qualified": "qualified", "interested": "interested", "transferred": "interested", "callback": "callback",
    "not_interested": "not_interested", "dnd_request": "dnd", "wrong_number": "lost",
    "voicemail": "contacted", "no_answer": "contacted", "failed": "contacted",
}
STATUS_RANK = {"new": 0, "contacted": 1, "callback": 2, "interested": 3, "qualified": 4, "won": 5}
OUTCOME_BASE_SCORE = {"qualified": 85, "transferred": 80, "interested": 65, "callback": 45, "not_interested": 8,
                      "voicemail": 0, "no_answer": 0, "wrong_number": 0, "dnd_request": 0, "failed": 0}


def heuristic_analysis(outcome: str, collected: dict, transcript: list[dict]) -> dict:
    score = OUTCOME_BASE_SCORE.get(outcome, 20)
    interest = collected.get("interest_level")
    score += {"high": 10, "medium": 4, "low": -5}.get(interest or "", 0)
    score += 3 * sum(1 for k in ("budget", "timeline", "need", "city", "business_type", "configuration", "preferred_location", "home_loan") if collected.get(k))
    score = max(0, min(100, score))
    labels = [("business_type", "Business"), ("configuration", "Looking for"), ("purpose", "Purpose"),
              ("preferred_location", "Area"), ("city", "City"), ("need", "Need"), ("budget", "Budget"),
              ("timeline", "Timeline"), ("home_loan", "Home loan"), ("site_visit", "Site visit")]
    facts = "; ".join(f"{lbl}: {str(collected[k]).strip(' .।')}" for k, lbl in labels if collected.get(k))
    outcome_txt = {
        "qualified": "Qualified and booked a site visit." if collected.get("site_visit") else "Qualified and booked a demo.", "callback": "Asked for a callback.",
        "not_interested": "Not interested at this time.", "dnd_request": "Asked not to be called again.",
        "voicemail": "Reached voicemail / carrier message.", "transferred": "Asked to speak with a person; transferred.",
        "interested": "Showed interest.", "no_answer": "No answer.",
    }.get(outcome, "Call completed.")
    sentiment = "positive" if score >= 60 else "negative" if outcome in ("not_interested", "dnd_request") else "neutral"
    next_step = {
        "qualified": "Confirm the site visit on WhatsApp and assign a sales manager." if collected.get("site_visit") else "Prepare and run the booked demo.", "callback": "Call back at the scheduled time.",
        "transferred": "Follow up on the live conversation.", "interested": "Send details on WhatsApp and follow up.",
        "voicemail": "Retry later.", "no_answer": "Retry later.",
    }.get(outcome, "No action.")
    return {"summary": (outcome_txt + (" " + facts + "." if facts else "")).strip(), "outcome": outcome,
            "sentiment": sentiment, "lead_score": score, "next_step": next_step, "extracted": {}}


async def analyse(agent: Agent, transcript: list[dict], collected: dict, outcome_hint: str) -> dict:
    base = heuristic_analysis(outcome_hint, collected, transcript)
    llm = create_llm()
    if llm.name == "mock" or len([t for t in transcript if t["role"] == "user"]) == 0:
        return base
    try:
        result = await asyncio.wait_for(
            llm.complete_json(ANALYSIS_SYSTEM, build_analysis_prompt(agent, transcript, collected)), timeout=25)
    except Exception as e:  # never lose a call because analysis failed
        log.warning("analysis failed, using heuristics: %s", e)
        return base
    merged = {**base, **{k: v for k, v in result.items() if v not in (None, "", {})}}
    try:
        merged["lead_score"] = int(merged.get("lead_score", base["lead_score"]))
    except (TypeError, ValueError):
        merged["lead_score"] = base["lead_score"]
    return merged


async def finalize_call(call_id: int, transcript: list[dict], collected: dict, outcome_hint: str,
                        end_reason: str, latencies: list[int], languages: list[str],
                        scheduled: list[dict]) -> None:
    with db_session() as db:
        call = db.get(Call, call_id)
        if not call:
            return
        agent = db.get(Agent, call.agent_id) if call.agent_id else None
        lead = db.get(Lead, call.lead_id) if call.lead_id else None

    analysis = await analyse(agent, transcript, collected, outcome_hint) if agent else \
        heuristic_analysis(outcome_hint, collected, transcript)

    with db_session() as db:
        call = db.get(Call, call_id)
        call.ended_at = utcnow()
        start = call.answered_at or call.started_at
        call.duration_s = max(0, int((call.ended_at - start).total_seconds())) if start else 0
        call.transcript = transcript
        call.summary = analysis.get("summary", "")
        call.outcome = analysis.get("outcome") or outcome_hint
        call.sentiment = analysis.get("sentiment", "")
        call.score = int(analysis.get("lead_score") or 0)
        call.extracted = {**collected, **(analysis.get("extracted") or {}), "next_step": analysis.get("next_step", "")}
        call.end_reason = end_reason
        call.languages_used = languages
        call.final_language = languages[-1] if languages else ""
        if latencies:
            s = sorted(latencies)
            call.latency_avg_ms = int(sum(s) / len(s))
            call.latency_p95_ms = int(s[min(len(s) - 1, int(len(s) * 0.95))])
        if call.status not in ("failed", "no_answer"):
            call.status = "completed"
        call.cost_estimate_inr = round(call.duration_s / 60 * COST_PER_MIN_INR, 2)

        if call.lead_id:
            lead = db.get(Lead, call.lead_id)
            _apply_to_lead(lead, call, collected)
            for s in scheduled:
                when = s.get("when")
                db.add(Task(lead_id=lead.id, call_id=call.id, type=s.get("type", "callback"),
                            title={"demo": "Demo with ", "site_visit": "Site visit: "}.get(s.get("type"), "Call back ") + (lead.name or lead.phone)
                                  + (f" ({s.get('when_text')})" if s.get("when_text") else ""),
                            due_at=_to_utc_naive(when) if when else utcnow() + timedelta(days=1)))
            if call.outcome in ("interested", "transferred") and not scheduled:
                db.add(Task(lead_id=lead.id, call_id=call.id, type="follow_up",
                            title=f"Follow up with {lead.name or lead.phone}", due_at=utcnow() + timedelta(hours=4)))
        payload = _call_payload(call)
        booking_alerts = []
        if call.lead_id and scheduled:
            from app.alerts import booking_message
            lead = db.get(Lead, call.lead_id)
            for s in scheduled:
                booking_alerts.append(booking_message(
                    s.get("type", "callback"), lead.name or "", lead.phone or "", s.get("when_text") or _fmt_when(s.get("when")),
                    payload, settings.public_base_url))

    bus.publish({"type": "call_completed", "call": payload})
    if booking_alerts:
        from app.alerts import notify
        for title, message, url in booking_alerts:
            asyncio.create_task(notify(title, message, url))
    if settings.outbound_webhook_url:
        asyncio.create_task(_send_webhook(payload))


def _apply_to_lead(lead: Lead, call: Call, collected: dict) -> None:
    for field in ("name", "company", "city", "business_type", "email"):
        if collected.get(field) and not getattr(lead, field):
            setattr(lead, field, collected[field])
    custom = dict(lead.custom_fields or {})
    for k in ("need", "budget", "timeline", "interest_level"):
        if collected.get(k):
            custom[k] = collected[k]
    for k, v in (call.extracted or {}).items():
        if k not in ("name", "company", "city", "business_type", "email", "next_step") and v not in (None, ""):
            custom.setdefault(k, v)
    lead.custom_fields = custom
    lead.score = call.score
    lead.last_summary = call.summary
    lead.last_called_at = utcnow()
    if call.final_language:
        lead.preferred_language = call.final_language
    new_status = OUTCOME_TO_STATUS.get(call.outcome)
    if new_status and lead.status != "won":
        if new_status in ("not_interested", "dnd", "lost"):
            lead.status = new_status
        elif STATUS_RANK.get(new_status, 0) >= STATUS_RANK.get(lead.status, 0):
            lead.status = new_status


def _to_utc_naive(local_dt: datetime) -> datetime:
    from zoneinfo import ZoneInfo

    if isinstance(local_dt, str):
        local_dt = datetime.fromisoformat(local_dt)
    return local_dt.replace(tzinfo=ZoneInfo(settings.timezone)).astimezone(ZoneInfo("UTC")).replace(tzinfo=None)


def _fmt_when(when) -> str:
    if not when:
        return ""
    try:
        dt = when if isinstance(when, datetime) else datetime.fromisoformat(str(when))
        return dt.strftime("%a %d %b, %I:%M %p").replace(" 0", " ")
    except Exception:
        return str(when)


def _call_payload(call: Call) -> dict:
    return {
        "id": call.id, "lead_id": call.lead_id, "campaign_id": call.campaign_id, "status": call.status,
        "outcome": call.outcome, "score": call.score, "summary": call.summary, "sentiment": call.sentiment,
        "duration_s": call.duration_s, "languages_used": call.languages_used, "extracted": call.extracted,
        "latency_avg_ms": call.latency_avg_ms,
    }


async def _send_webhook(payload: dict) -> None:
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            await c.post(settings.outbound_webhook_url, json={"event": "call.completed", "data": payload})
    except Exception as e:  # pragma: no cover
        log.warning("webhook failed: %s", e)
