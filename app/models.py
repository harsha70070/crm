"""CRM data model."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# Pipeline stages a lead moves through. Order matters for the Kanban board.
LEAD_STATUSES = [
    "new", "contacted", "callback", "interested", "qualified", "won", "not_interested", "lost", "dnd",
]

CALL_OUTCOMES = [
    "interested", "qualified", "callback", "not_interested", "voicemail", "no_answer",
    "wrong_number", "dnd_request", "transferred", "failed",
]


class Agent(Base):
    """An AI calling agent: persona, script, languages, voices and what to extract."""

    __tablename__ = "agents"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    persona_name: Mapped[str] = mapped_column(String(60), default="Priya")
    company_name: Mapped[str] = mapped_column(String(120), default="Your Company")
    voice_gender: Mapped[str] = mapped_column(String(10), default="female")
    goal: Mapped[str] = mapped_column(Text, default="")
    business_context: Mapped[str] = mapped_column(Text, default="")  # product facts, pricing, FAQs
    opening_lines: Mapped[dict] = mapped_column(JSON, default=dict)  # lang -> first sentence (must disclose AI)
    qualification_questions: Mapped[list] = mapped_column(JSON, default=list)
    stages: Mapped[list] = mapped_column(JSON, default=list)  # ordered conversation stages
    languages: Mapped[list] = mapped_column(JSON, default=lambda: ["en", "hi", "te", "kn", "ta"])
    default_language: Mapped[str] = mapped_column(String(5), default="en")
    voices: Mapped[dict] = mapped_column(JSON, default=dict)  # lang -> voice name override
    analysis_fields: Mapped[list] = mapped_column(JSON, default=list)  # post-call extraction schema
    transfer_number: Mapped[str] = mapped_column(String(32), default="")
    voicemail_message: Mapped[str] = mapped_column(Text, default="")
    speaking_rate: Mapped[str] = mapped_column(String(8), default="+0%")
    max_call_seconds: Mapped[int] = mapped_column(Integer, default=420)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    phone: Mapped[str] = mapped_column(String(32), index=True)
    email: Mapped[str] = mapped_column(String(160), default="")
    company: Mapped[str] = mapped_column(String(160), default="")
    city: Mapped[str] = mapped_column(String(80), default="")
    business_type: Mapped[str] = mapped_column(String(120), default="")
    preferred_language: Mapped[str] = mapped_column(String(5), default="")
    source: Mapped[str] = mapped_column(String(80), default="manual")
    status: Mapped[str] = mapped_column(String(24), default="new", index=True)
    score: Mapped[int] = mapped_column(Integer, default=0)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    custom_fields: Mapped[dict] = mapped_column(JSON, default=dict)
    consent: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_source: Mapped[str] = mapped_column(String(160), default="")
    consent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dnd: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    owner: Mapped[str] = mapped_column(String(80), default="")
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_called_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_summary: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    agent_id: Mapped[int] = mapped_column(ForeignKey("agents.id"))
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft|running|paused|completed
    window_start: Mapped[str] = mapped_column(String(5), default="10:00")  # local time HH:MM
    window_end: Mapped[str] = mapped_column(String(5), default="19:00")
    days: Mapped[list] = mapped_column(JSON, default=lambda: [0, 1, 2, 3, 4, 5])  # Mon=0
    max_concurrent: Mapped[int] = mapped_column(Integer, default=3)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    retry_minutes: Mapped[int] = mapped_column(Integer, default=120)
    require_consent: Mapped[bool] = mapped_column(Boolean, default=True)
    variables: Mapped[dict] = mapped_column(JSON, default=dict)  # dynamic vars injected into prompt
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CampaignLead(Base):
    __tablename__ = "campaign_leads"
    __table_args__ = (UniqueConstraint("campaign_id", "lead_id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    campaign_id: Mapped[int] = mapped_column(ForeignKey("campaigns.id"), index=True)
    lead_id: Mapped[int] = mapped_column(ForeignKey("leads.id"), index=True)
    state: Mapped[str] = mapped_column(String(16), default="pending")  # pending|calling|retry|done|skipped
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_outcome: Mapped[str] = mapped_column(String(24), default="")
    skip_reason: Mapped[str] = mapped_column(String(80), default="")


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"), nullable=True, index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id"), nullable=True, index=True)
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("agents.id"), nullable=True)
    direction: Mapped[str] = mapped_column(String(10), default="outbound")
    channel: Mapped[str] = mapped_column(String(16), default="phone")  # phone|web|simulator|demo
    provider: Mapped[str] = mapped_column(String(16), default="demo")
    provider_call_id: Mapped[str] = mapped_column(String(80), default="", index=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    duration_s: Mapped[int] = mapped_column(Integer, default=0)
    languages_used: Mapped[list] = mapped_column(JSON, default=list)
    final_language: Mapped[str] = mapped_column(String(5), default="")
    transcript: Mapped[list] = mapped_column(JSON, default=list)
    summary: Mapped[str] = mapped_column(Text, default="")
    outcome: Mapped[str] = mapped_column(String(24), default="")
    sentiment: Mapped[str] = mapped_column(String(12), default="")
    score: Mapped[int] = mapped_column(Integer, default=0)
    extracted: Mapped[dict] = mapped_column(JSON, default=dict)
    latency_avg_ms: Mapped[int] = mapped_column(Integer, default=0)
    latency_p95_ms: Mapped[int] = mapped_column(Integer, default=0)
    recording_url: Mapped[str] = mapped_column(String(400), default="")
    end_reason: Mapped[str] = mapped_column(String(40), default="")
    cost_estimate_inr: Mapped[float] = mapped_column(Float, default=0.0)


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    lead_id: Mapped[int | None] = mapped_column(ForeignKey("leads.id"), nullable=True, index=True)
    call_id: Mapped[int | None] = mapped_column(ForeignKey("calls.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(240))
    type: Mapped[str] = mapped_column(String(16), default="follow_up")  # callback|follow_up|meeting|transfer
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    done: Mapped[bool] = mapped_column(Boolean, default=False)
    assignee: Mapped[str] = mapped_column(String(80), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DNDEntry(Base):
    """Internal do-not-call list (opt-outs). Check the national DND registry via your telco too."""

    __tablename__ = "dnd_list"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phone: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    reason: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(60), default="system")
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[str] = mapped_column(String(60), default="")
    detail: Mapped[str] = mapped_column(Text, default="")
