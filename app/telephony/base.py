"""Telephony abstraction + helpers shared by all providers."""
from __future__ import annotations

from typing import Protocol

from app.config import settings
from app.db import db_session
from app.models import Agent, Call, Campaign, Lead


class TelephonyProvider(Protocol):
    name: str

    async def place_call(self, call: Call, lead: Lead) -> str:
        """Dial the lead; return the provider's call id. The audio arrives later on a WebSocket."""


def get_provider() -> TelephonyProvider:
    p = settings.telephony_provider.lower()
    if p == "exotel":
        from app.telephony.exotel import ExotelProvider

        return ExotelProvider()
    if p == "twilio":
        from app.telephony.twilio import TwilioProvider

        return TwilioProvider()
    from app.telephony.demo import DemoProvider

    return DemoProvider()


def create_call(lead_id: int | None, agent_id: int, campaign_id: int | None, channel: str, provider: str,
                direction: str = "outbound") -> int:
    with db_session() as db:
        call = Call(lead_id=lead_id, agent_id=agent_id, campaign_id=campaign_id, channel=channel,
                    provider=provider, direction=direction, status="queued")
        db.add(call)
        db.flush()
        return call.id


def load_call_context(call_id: int) -> tuple[Call, Agent, Lead | None, dict]:
    with db_session() as db:
        call = db.get(Call, call_id)
        agent = db.get(Agent, call.agent_id)
        lead = db.get(Lead, call.lead_id) if call.lead_id else None
        campaign = db.get(Campaign, call.campaign_id) if call.campaign_id else None
        variables = dict(campaign.variables or {}) if campaign else {}
        db.expunge_all()
    return call, agent, lead, variables


def set_call_status(call_id: int, status: str, **fields) -> None:
    with db_session() as db:
        call = db.get(Call, call_id)
        if call:
            call.status = status
            for k, v in fields.items():
                setattr(call, k, v)
