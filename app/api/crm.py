"""Leads, tasks, do-not-call list, audit log."""
from __future__ import annotations

import csv
import io
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.common import require_auth, to_dict
from app.compliance import add_to_dnd, audit, can_call, normalize_phone
from app.db import get_db
from app.models import LEAD_STATUSES, Agent, AuditLog, Call, CampaignLead, DNDEntry, Lead, Task, utcnow

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


class LeadIn(BaseModel):
    name: str = ""
    phone: str
    email: str = ""
    company: str = ""
    city: str = ""
    business_type: str = ""
    preferred_language: str = ""
    source: str = "manual"
    status: str = "new"
    tags: list[str] = []
    notes: str = ""
    owner: str = ""
    consent: bool = False
    consent_source: str = ""
    custom_fields: dict = {}


class LeadPatch(BaseModel):
    name: str | None = None
    phone: str | None = None
    email: str | None = None
    company: str | None = None
    city: str | None = None
    business_type: str | None = None
    preferred_language: str | None = None
    status: str | None = None
    tags: list[str] | None = None
    notes: str | None = None
    owner: str | None = None
    consent: bool | None = None
    consent_source: str | None = None
    score: int | None = None
    custom_fields: dict | None = None


@router.get("/leads")
def list_leads(status: str = "", q: str = "", limit: int = 500, db: Session = Depends(get_db)):
    stmt = select(Lead).order_by(Lead.updated_at.desc()).limit(min(limit, 5000))
    if status:
        stmt = stmt.where(Lead.status == status)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Lead.name.ilike(like), Lead.phone.ilike(like), Lead.company.ilike(like),
                              Lead.city.ilike(like)))
    return [to_dict(l) for l in db.scalars(stmt).all()]


@router.post("/leads")
def create_lead(body: LeadIn, db: Session = Depends(get_db)):
    phone = normalize_phone(body.phone)
    if not phone:
        raise HTTPException(400, "Invalid phone number")
    if db.scalar(select(Lead).where(Lead.phone == phone)):
        raise HTTPException(409, "A lead with this phone already exists")
    lead = Lead(**{**body.model_dump(), "phone": phone})
    if body.consent:
        lead.consent_at = utcnow()
    db.add(lead)
    audit(db, "lead_created", f"lead:{phone}", body.source)
    db.commit()
    return to_dict(lead)


@router.post("/leads/import")
async def import_leads(request: Request, db: Session = Depends(get_db)):
    """CSV with headers: name,phone,email,company,city,business_type,preferred_language,consent,consent_source,source,tags"""
    raw = (await request.body()).decode("utf-8-sig", errors="ignore")
    reader = csv.DictReader(io.StringIO(raw))
    created, skipped = 0, []
    for i, row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        phone = normalize_phone(row.get("phone", ""))
        if not phone:
            skipped.append({"row": i, "reason": "invalid phone"})
            continue
        if db.scalar(select(Lead).where(Lead.phone == phone)):
            skipped.append({"row": i, "reason": "duplicate"})
            continue
        consent = row.get("consent", "").lower() in ("1", "yes", "true", "y")
        db.add(Lead(name=row.get("name", ""), phone=phone, email=row.get("email", ""), company=row.get("company", ""),
                    city=row.get("city", ""), business_type=row.get("business_type", ""),
                    preferred_language=row.get("preferred_language", "")[:2].lower(),
                    source=row.get("source", "csv import"), consent=consent,
                    consent_source=row.get("consent_source", ""), consent_at=utcnow() if consent else None,
                    tags=[t.strip() for t in row.get("tags", "").split(";") if t.strip()]))
        created += 1
    audit(db, "leads_imported", "", f"created={created} skipped={len(skipped)}")
    db.commit()
    return {"created": created, "skipped": skipped}


@router.get("/leads/{lead_id}")
def get_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404)
    calls = db.scalars(select(Call).where(Call.lead_id == lead_id).order_by(Call.id.desc())).all()
    tasks = db.scalars(select(Task).where(Task.lead_id == lead_id).order_by(Task.id.desc())).all()
    return {**to_dict(lead), "calls": [to_dict(c, exclude={"transcript"}) for c in calls],
            "tasks": [to_dict(t) for t in tasks]}


@router.patch("/leads/{lead_id}")
def update_lead(lead_id: int, body: LeadPatch, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(404)
    data = body.model_dump(exclude_none=True)
    if "status" in data and data["status"] not in LEAD_STATUSES:
        raise HTTPException(400, "invalid status")
    if "phone" in data:
        data["phone"] = normalize_phone(data["phone"])
    if data.get("consent") and not lead.consent:
        lead.consent_at = utcnow()
    for k, v in data.items():
        setattr(lead, k, v)
    if data.get("status") == "dnd":
        add_to_dnd(db, lead.phone, "marked DND in CRM")
    db.commit()
    return to_dict(lead)


@router.delete("/leads/{lead_id}")
def delete_lead(lead_id: int, db: Session = Depends(get_db)):
    lead = db.get(Lead, lead_id)
    if lead:
        # keep call history (unlinked), drop the lead from campaigns and its open tasks
        for cl in db.scalars(select(CampaignLead).where(CampaignLead.lead_id == lead_id)).all():
            db.delete(cl)
        for t in db.scalars(select(Task).where(Task.lead_id == lead_id)).all():
            db.delete(t)
        for c in db.scalars(select(Call).where(Call.lead_id == lead_id)).all():
            c.lead_id = None
        audit(db, "lead_deleted", f"lead:{lead.phone}")
        db.delete(lead)
        db.commit()
    return {"ok": True}


class CallNowIn(BaseModel):
    agent_id: int


@router.post("/leads/{lead_id}/call")
async def call_lead_now(lead_id: int, body: CallNowIn, db: Session = Depends(get_db)):
    from app.dialer import get_dialer

    lead = db.get(Lead, lead_id)
    if not lead or not db.get(Agent, body.agent_id):
        raise HTTPException(404)
    check = can_call(db, lead, None)
    if not check.ok:
        raise HTTPException(400, f"Cannot call: {check.reason}")
    audit(db, "manual_call", f"lead:{lead.id}")
    db.commit()
    call_id = await get_dialer().dial(lead_id, body.agent_id, None)
    return {"call_id": call_id}


# ---------------- tasks
class TaskIn(BaseModel):
    title: str
    lead_id: int | None = None
    type: str = "follow_up"
    due_at: datetime | None = None
    assignee: str = ""


@router.get("/tasks")
def list_tasks(done: bool | None = None, db: Session = Depends(get_db)):
    stmt = select(Task).order_by(Task.done, Task.due_at)
    if done is not None:
        stmt = stmt.where(Task.done == done)
    rows = db.scalars(stmt.limit(500)).all()
    lead_names = {l.id: l.name or l.phone for l in db.scalars(select(Lead).where(
        Lead.id.in_([t.lead_id for t in rows if t.lead_id]))).all()}
    return [{**to_dict(t), "lead_name": lead_names.get(t.lead_id, "")} for t in rows]


@router.post("/tasks")
def create_task(body: TaskIn, db: Session = Depends(get_db)):
    t = Task(**body.model_dump())
    db.add(t)
    db.commit()
    return to_dict(t)


@router.patch("/tasks/{task_id}")
def toggle_task(task_id: int, done: bool = True, db: Session = Depends(get_db)):
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(404)
    t.done = done
    db.commit()
    return to_dict(t)


# ---------------- DND / compliance
class DNDIn(BaseModel):
    phone: str
    reason: str = "manual"


@router.get("/dnd")
def list_dnd(db: Session = Depends(get_db)):
    return [to_dict(d) for d in db.scalars(select(DNDEntry).order_by(DNDEntry.id.desc())).all()]


@router.post("/dnd")
def add_dnd(body: DNDIn, db: Session = Depends(get_db)):
    add_to_dnd(db, body.phone, body.reason)
    db.commit()
    return {"ok": True}


@router.delete("/dnd/{entry_id}")
def remove_dnd(entry_id: int, db: Session = Depends(get_db)):
    e = db.get(DNDEntry, entry_id)
    if e:
        audit(db, "dnd_removed", f"phone:{e.phone}")
        db.delete(e)
        db.commit()
    return {"ok": True}


@router.get("/audit")
def audit_log(limit: int = 200, db: Session = Depends(get_db)):
    return [to_dict(a) for a in db.scalars(select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)).all()]


@router.get("/pipeline")
def pipeline(db: Session = Depends(get_db)):
    counts = dict(db.execute(select(Lead.status, func.count(Lead.id)).group_by(Lead.status)).all())
    return [{"status": s, "count": counts.get(s, 0)} for s in LEAD_STATUSES]
