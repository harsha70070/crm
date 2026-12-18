"""Campaign dialer: paces outbound calls per campaign with compliance checks and retries."""
from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import func, select

from app.compliance import audit, can_call, in_calling_window
from app.db import db_session
from app.events import bus
from app.models import Agent, Call, Campaign, CampaignLead, Lead, utcnow
from app.telephony.base import create_call, get_provider, set_call_status

log = logging.getLogger("nestweb.dialer")

ACTIVE_STATUSES = ("queued", "ringing", "in_progress")
RETRY_OUTCOMES = {"no_answer", "voicemail", "failed", ""}


class Dialer:
    def __init__(self, tick_seconds: float = 3.0):
        self.tick_seconds = tick_seconds
        self._task: asyncio.Task | None = None
        self.provider = get_provider()

    def start(self) -> None:
        if not self._task:
            self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick()
            except Exception:
                log.exception("dialer tick failed")
            await asyncio.sleep(self.tick_seconds)

    async def tick(self) -> None:
        self._sync_finished_calls()
        with db_session() as db:
            campaigns = db.scalars(select(Campaign).where(Campaign.status == "running")).all()
            plans: list[tuple[int, int, int]] = []  # (campaign_id, lead_id, agent_id)
            for camp in campaigns:
                if not db.get(Agent, camp.agent_id):
                    camp.status = "paused"
                    audit(db, "campaign_paused", f"campaign:{camp.id}", "agent missing")
                    continue
                window = in_calling_window(camp)
                # Demo calls reach simulated customers only, so the window is not enforced for them.
                if not window.ok and self.provider.name != "demo":
                    continue
                active = db.scalar(select(func.count(Call.id)).where(Call.campaign_id == camp.id,
                                                                     Call.status.in_(ACTIVE_STATUSES))) or 0
                slots = max(0, camp.max_concurrent - active)
                if slots == 0:
                    continue
                now = utcnow()
                candidates = db.scalars(
                    select(CampaignLead).where(
                        CampaignLead.campaign_id == camp.id,
                        CampaignLead.state.in_(("pending", "retry")),
                        (CampaignLead.next_attempt_at.is_(None)) | (CampaignLead.next_attempt_at <= now),
                    ).order_by(CampaignLead.id).limit(slots * 3)
                ).all()
                for cl in candidates:
                    if slots == 0:
                        break
                    lead = db.get(Lead, cl.lead_id)
                    if lead is None:  # lead was deleted
                        cl.state, cl.skip_reason = "skipped", "lead deleted"
                        continue
                    check = can_call(db, lead, camp, cl.attempts)
                    if not check.ok:
                        cl.state = "skipped"
                        cl.skip_reason = check.reason
                        audit(db, "call_skipped", f"lead:{lead.id}", check.reason)
                        continue
                    cl.state = "calling"
                    cl.attempts += 1
                    lead.attempts = (lead.attempts or 0) + 1
                    plans.append((camp.id, lead.id, camp.agent_id))
                    slots -= 1
                remaining = db.scalar(select(func.count(CampaignLead.id)).where(
                    CampaignLead.campaign_id == camp.id, CampaignLead.state.in_(("pending", "retry", "calling"))))
                if not remaining and not active and not plans:
                    camp.status = "completed"
                    bus.publish({"type": "campaign_completed", "campaign_id": camp.id})
        for campaign_id, lead_id, agent_id in plans:
            try:
                await self.dial(lead_id, agent_id, campaign_id)
            except Exception:
                log.exception("dial crashed for lead %s", lead_id)

    async def dial(self, lead_id: int, agent_id: int, campaign_id: int | None) -> int:
        call_id = create_call(lead_id, agent_id, campaign_id, channel="phone" if self.provider.name != "demo" else "demo",
                              provider=self.provider.name)
        with db_session() as db:
            call = db.get(Call, call_id)
            lead = db.get(Lead, lead_id)
            db.expunge_all()
        try:
            provider_id = await self.provider.place_call(call, lead)
            set_call_status(call_id, "ringing", provider_call_id=provider_id)
            bus.publish({"type": "call_dialing", "call_id": call_id, "lead_id": lead_id, "campaign_id": campaign_id})
        except Exception as e:
            log.warning("dial failed for lead %s: %s", lead_id, e)
            set_call_status(call_id, "failed", end_reason=str(e)[:40], ended_at=utcnow())
            bus.publish({"type": "error", "message": f"Dial failed: {e}"})
        return call_id

    def _sync_finished_calls(self) -> None:
        """Move campaign leads out of 'calling' once their call has finished; schedule retries."""
        with db_session() as db:
            calling = db.scalars(select(CampaignLead).where(CampaignLead.state == "calling")).all()
            for cl in calling:
                last = db.scalar(select(Call).where(Call.campaign_id == cl.campaign_id, Call.lead_id == cl.lead_id)
                                 .order_by(Call.id.desc()))
                if not last or last.status in ACTIVE_STATUSES:
                    continue
                if last.status == "completed" and not last.outcome:
                    continue  # analysis still running
                camp = db.get(Campaign, cl.campaign_id)
                cl.last_outcome = last.outcome or last.status
                if (last.outcome in RETRY_OUTCOMES or last.status in ("no_answer", "failed")) and \
                        cl.attempts < camp.max_attempts:
                    cl.state = "retry"
                    cl.next_attempt_at = utcnow() + timedelta(minutes=camp.retry_minutes)
                else:
                    cl.state = "done"


def recover_stale_calls() -> int:
    """After a restart no call can still be live: close calls left in queued/ringing/in_progress
    and put their campaign leads back in the queue, so campaigns don't stall with phantom calls."""
    n = 0
    with db_session() as db:
        for call in db.scalars(select(Call).where(Call.status.in_(ACTIVE_STATUSES))).all():
            call.status = "failed"
            call.outcome = call.outcome or "failed"
            call.end_reason = "server_restart"
            call.ended_at = call.ended_at or utcnow()
            if not call.summary:
                call.summary = "Call was interrupted because the server restarted."
            n += 1
        for cl in db.scalars(select(CampaignLead).where(CampaignLead.state == "calling")).all():
            cl.state = "retry"
            cl.next_attempt_at = utcnow()
    if n:
        log.warning("Recovered %s calls interrupted by a restart", n)
    return n


dialer: Dialer | None = None


def get_dialer() -> Dialer:
    global dialer
    if dialer is None:
        dialer = Dialer()
    return dialer
