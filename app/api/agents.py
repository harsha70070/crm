"""AI agent configuration + language/voice catalogue."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import require_auth, to_dict
from app.compliance import opening_discloses_ai
from app.config import settings
from app.db import get_db
from app.models import Agent
from app.voice.languages import LANGUAGES
from app.voice.phrases import default_opening

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


class AgentIn(BaseModel):
    name: str
    persona_name: str = "Priya"
    company_name: str = "Your Company"
    voice_gender: str = "female"
    goal: str = ""
    business_context: str = ""
    opening_lines: dict[str, str] = {}
    qualification_questions: list[str] = []
    stages: list[str] = []
    languages: list[str] = ["en", "hi", "te", "kn", "ta"]
    default_language: str = "en"
    voices: dict[str, str] = {}
    analysis_fields: list[dict] = []
    transfer_number: str = ""
    voicemail_message: str = ""
    speaking_rate: str = "+0%"
    max_call_seconds: int = 420


def _validate(body: AgentIn) -> None:
    bad = [l for l in body.languages if l not in LANGUAGES]
    if bad:
        raise HTTPException(400, f"Unsupported languages: {bad}")
    if body.default_language not in body.languages:
        raise HTTPException(400, "default_language must be one of languages")
    for lang, line in body.opening_lines.items():
        if line.strip() and not opening_discloses_ai(line):
            raise HTTPException(400, f"Opening line ({lang}) must say the caller is an AI assistant")


@router.get("/agents")
def list_agents(db: Session = Depends(get_db)):
    return [to_dict(a) for a in db.scalars(select(Agent).order_by(Agent.id)).all()]


@router.get("/agents/{agent_id}")
def get_agent(agent_id: int, db: Session = Depends(get_db)):
    a = db.get(Agent, agent_id)
    if not a:
        raise HTTPException(404)
    d = to_dict(a)
    d["default_openings"] = {l: default_opening(l, a.persona_name, a.company_name, "{name}") for l in LANGUAGES}
    return d


@router.post("/agents")
def create_agent(body: AgentIn, db: Session = Depends(get_db)):
    _validate(body)
    a = Agent(**body.model_dump())
    db.add(a)
    db.commit()
    return to_dict(a)


@router.put("/agents/{agent_id}")
def update_agent(agent_id: int, body: AgentIn, db: Session = Depends(get_db)):
    a = db.get(Agent, agent_id)
    if not a:
        raise HTTPException(404)
    _validate(body)
    for k, v in body.model_dump().items():
        setattr(a, k, v)
    db.commit()
    return to_dict(a)


@router.delete("/agents/{agent_id}")
def delete_agent(agent_id: int, db: Session = Depends(get_db)):
    a = db.get(Agent, agent_id)
    if a:
        from app.models import Call, Campaign

        if db.scalar(select(Campaign).where(Campaign.agent_id == agent_id)):
            raise HTTPException(400, "This agent is used by a campaign. Delete or change that campaign first.")
        for c in db.scalars(select(Call).where(Call.agent_id == agent_id)).all():
            c.agent_id = None
        db.delete(a)
        db.commit()
    return {"ok": True}


@router.get("/languages")
def languages():
    return {code: {"name": v["name"], "native": v["native"], "azure_locale": v["azure_locale"], "voices": v["voices"]}
            for code, v in LANGUAGES.items()}


@router.get("/agents/{agent_id}/share")
def share_link(agent_id: int, db: Session = Depends(get_db)):
    """The private "talk to our AI" link for this agent: a voice call in the browser, no phone line needed."""
    from app.share import link_token

    if not db.get(Agent, agent_id):
        raise HTTPException(404, "Agent not found")
    base = settings.public_base_url.rstrip("/")
    local = any(h in base for h in ("localhost", "127.0.0.1", "0.0.0.0")) or not base.startswith("http")
    return {"path": f"/talk/{link_token(agent_id)}", "public_base_url": "" if local else base, "voice_ready": settings.voice_ready,
            "max_concurrent": settings.public_call_max_concurrent, "daily_limit": settings.public_call_daily_limit}
