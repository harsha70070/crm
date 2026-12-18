"""Outbound campaigns (batch calling)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import require_auth, to_dict
from app.compliance import audit, in_calling_window
from app.db import get_db
from app.models import Agent, Call, Campaign, CampaignLead, Lead, utcnow

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


class CampaignIn(BaseModel):
    name: str
    agent_id: int
    window_start: str = "10:00"
    window_end: str = "19:00"
    days: list[int] = [0, 1, 2, 3, 4, 5]
    max_concurrent: int = 3
    max_attempts: int = 3
    retry_minutes: int = 120
    require_consent: bool = True
    variables: dict = {}
    lead_ids: list[int] = []
    lead_status_filter: list[str] = []  # alternatively add all leads with these statuses


def _stats(db: Session, camp: Campaign) -> dict:
    states = dict(db.execute(select(CampaignLead.state, func.count(CampaignLead.id))
                             .where(CampaignLead.campaign_id == camp.id).group_by(CampaignLead.state)).all())
    calls = db.scalars(select(Call).where(Call.campaign_id == camp.id)).all()
    connected = [c for c in calls if c.answered_at]
    outcomes: dict[str, int] = {}
    for c in calls:
        if c.outcome:
            outcomes[c.outcome] = outcomes.get(c.outcome, 0) + 1
    total = sum(states.values())
    return {
        "leads_total": total, "states": states,
        "funnel": {
            "dialed": len(calls),
            "connected": len(connected),
            "conversations": len([c for c in connected if c.duration_s >= 20 and c.outcome not in ("voicemail",)]),
            "interested": sum(outcomes.get(k, 0) for k in ("interested", "qualified", "callback", "transferred")),
            "qualified": outcomes.get("qualified", 0) + outcomes.get("transferred", 0),
        },
        "outcomes": outcomes,
        "active_calls": len([c for c in calls if c.status in ("queued", "ringing", "in_progress")]),
        "minutes": round(sum(c.duration_s for c in calls) / 60, 1),
        "cost_inr": round(sum(c.cost_estimate_inr for c in calls), 2),
        "window_open": in_calling_window(camp).ok,
    }


def _attach_leads(db: Session, camp: Campaign, lead_ids: list[int], statuses: list[str]) -> int:
    ids = set(lead_ids)
    if statuses:
        ids |= set(db.scalars(select(Lead.id).where(Lead.status.in_(statuses))).all())
    existing = set(db.scalars(select(CampaignLead.lead_id).where(CampaignLead.campaign_id == camp.id)).all())
    added = 0
    for lid in ids - existing:
        db.add(CampaignLead(campaign_id=camp.id, lead_id=lid))
        added += 1
    return added


@router.get("/campaigns")
def list_campaigns(db: Session = Depends(get_db)):
    out = []
    for c in db.scalars(select(Campaign).order_by(Campaign.id.desc())).all():
        agent = db.get(Agent, c.agent_id)
        out.append({**to_dict(c), "agent_name": agent.name if agent else "", "stats": _stats(db, c)})
    return out


@router.post("/campaigns")
def create_campaign(body: CampaignIn, db: Session = Depends(get_db)):
    if not db.get(Agent, body.agent_id):
        raise HTTPException(400, "agent not found")
    data = body.model_dump(exclude={"lead_ids", "lead_status_filter"})
    camp = Campaign(**data)
    db.add(camp)
    db.flush()
    _attach_leads(db, camp, body.lead_ids, body.lead_status_filter)
    audit(db, "campaign_created", f"campaign:{camp.id}", camp.name)
    db.commit()
    return {**to_dict(camp), "stats": _stats(db, camp)}


@router.get("/campaigns/{cid}")
def get_campaign(cid: int, db: Session = Depends(get_db)):
    camp = db.get(Campaign, cid)
    if not camp:
        raise HTTPException(404)
    rows = db.execute(select(CampaignLead, Lead).join(Lead, Lead.id == CampaignLead.lead_id)
                      .where(CampaignLead.campaign_id == cid).order_by(CampaignLead.id)).all()
    leads = [{**to_dict(cl), "lead": {"id": l.id, "name": l.name, "phone": l.phone, "status": l.status,
                                      "score": l.score, "consent": l.consent}} for cl, l in rows]
    return {**to_dict(camp), "stats": _stats(db, camp), "leads": leads}


class AddLeadsIn(BaseModel):
    lead_ids: list[int] = []
    lead_status_filter: list[str] = []


@router.post("/campaigns/{cid}/leads")
def add_leads(cid: int, body: AddLeadsIn, db: Session = Depends(get_db)):
    camp = db.get(Campaign, cid)
    if not camp:
        raise HTTPException(404)
    added = _attach_leads(db, camp, body.lead_ids, body.lead_status_filter)
    db.commit()
    return {"added": added}


@router.post("/campaigns/{cid}/{action}")
def campaign_action(cid: int, action: str, db: Session = Depends(get_db)):
    camp = db.get(Campaign, cid)
    if not camp:
        raise HTTPException(404)
    if action == "start":
        camp.status = "running"
        camp.started_at = camp.started_at or utcnow()
    elif action == "pause":
        camp.status = "paused"
    elif action == "reset":  # re-queue skipped/done leads (e.g. after fixing consent)
        for cl in db.scalars(select(CampaignLead).where(CampaignLead.campaign_id == cid,
                                                        CampaignLead.state == "skipped")).all():
            cl.state, cl.skip_reason = "pending", ""
        camp.status = "paused" if camp.status == "completed" else camp.status
    else:
        raise HTTPException(400, "unknown action")
    audit(db, f"campaign_{action}", f"campaign:{cid}")
    db.commit()
    return {**to_dict(camp), "stats": _stats(db, camp)}


@router.delete("/campaigns/{cid}")
def delete_campaign(cid: int, db: Session = Depends(get_db)):
    camp = db.get(Campaign, cid)
    if camp:
        for cl in db.scalars(select(CampaignLead).where(CampaignLead.campaign_id == cid)).all():
            db.delete(cl)
        for c in db.scalars(select(Call).where(Call.campaign_id == cid)).all():
            c.campaign_id = None  # keep call history
        db.delete(camp)
        db.commit()
    return {"ok": True}
