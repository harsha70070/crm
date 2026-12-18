"""Demo telephony: simulated customers, so campaigns can run end-to-end with no telco account.

Each simulated customer is a short multilingual script (Telugu, Kannada, Hindi, English,
language switches, voicemail, opt-out, "are you a robot?", busy -> callback). The *real*
call engine handles them: language tracking, tools, compliance, analysis and CRM updates.
"""
from __future__ import annotations

import asyncio
import random

from app.analysis import finalize_call
from app.models import Call, Lead, utcnow
from app.telephony.base import load_call_context, set_call_status
from app.voice.session import CallSession, Transport

PERSONAS: list[dict] = [
    {"id": "telugu_switch", "lines": [
        "Yes, tell me.", "Telugu lo matladandi please.", "నాకు బట్టల షాప్ ఉంది.", "హైదరాబాద్",
        "కొత్త కస్టమర్లు కావాలి.", "నెలకు 10 వేలు.", "వచ్చే వారం నుండి.", "రేపు సాయంత్రం 5 గంటలకు."]},
    {"id": "kannada", "lines": [
        "ಹೌದು, ಹೇಳಿ.", "ನನ್ನದು ಬೇಕರಿ ಇದೆ.", "ಮೈಸೂರು", "ಹೊಸ ಗ್ರಾಹಕರು ಬೇಕು.", "ತಿಂಗಳಿಗೆ 15 ಸಾವಿರ.",
        "ಈ ತಿಂಗಳೇ.", "ನಾಳೆ ಬೆಳಿಗ್ಗೆ 11 ಗಂಟೆಗೆ."]},
    {"id": "hindi_busy", "lines": ["हाँ बोलिए, पर अभी मैं बिज़ी हूँ।", "कल शाम 4 बजे कॉल कीजिए।"]},
    {"id": "english_to_hindi", "lines": [
        "Yes, go ahead.", "I run a pharmacy.", "Pune", "Hindi mein baat karein? मुझे ज़्यादा ग्राहक चाहिए।",
        "20 हज़ार महीना।", "अगले महीने से।", "परसों दोपहर 2 बजे।"]},
    {"id": "robot_question", "lines": [
        "Wait, are you a robot?", "Okay fine, go ahead.", "We install solar panels.", "Vijayawada",
        "We want more leads.", "Around 50k per month.", "Immediately.", "Can I talk to a real person now?"]},
    {"id": "not_interested", "lines": ["Sorry, I'm not interested."]},
    {"id": "kannada_maybe", "lead_lang": "kn", "lines": [
        "ಹೇಳಿ.", "ನಮ್ಮದು ಬೇಕರಿ.", "ಮೈಸೂರು", "ಹೊಸ ಗ್ರಾಹಕರು ಬೇಕು, ಆದರೆ ಮೊದಲು ಯೋಚಿಸಬೇಕು."]},
    {"id": "voicemail", "lines": ["The number you are calling is switched off. Please try again later."]},
    {"id": "opt_out", "lines": ["Please don't call me again."]},
    {"id": "telugu_native", "lead_lang": "te", "lines": [
        "చెప్పండి.", "మాది రెస్టారెంట్.", "విజయవాడ", "ఉన్న కస్టమర్లను మేనేజ్ చేయాలి.", "నెలకు 25 వేలు.",
        "ఇప్పుడే మొదలుపెట్టాలి.", "ఎల్లుండి ఉదయం 10 గంటలకు."]},
]


class DemoTransport(Transport):
    mode = "text"

    def __init__(self, persona: dict, realtime: bool = True):
        self.persona = persona
        self.lines = list(persona["lines"])
        self.realtime = realtime
        self.session: CallSession | None = None
        self._reply_task: asyncio.Task | None = None
        self.hung_up = False

    async def send_event(self, event: dict) -> None:
        if event.get("type") != "agent_say" or event.get("filler") or self.hung_up:
            return
        # Wait until the agent has finished its turn, then answer.
        if self._reply_task and not self._reply_task.done():
            self._reply_task.cancel()
        speak_time = min(6.0, len(event.get("text", "")) * 0.035) if self.realtime else 0
        self._reply_task = asyncio.create_task(self._reply_after(speak_time + (random.uniform(0.8, 1.8)
                                                                               if self.realtime else 0.01)))

    async def _reply_after(self, delay: float) -> None:
        await asyncio.sleep(delay)
        if not self.session or self.session.ended or self.hung_up:
            return
        while self.session._response_task and not self.session._response_task.done():
            await asyncio.sleep(0.2)  # let the agent finish its turn
        await asyncio.sleep(0.05)
        if self.session.ended or self.hung_up:
            return
        if not self.lines:
            await asyncio.sleep(1.0)
            if not self.session.ended:
                await self.session.end("customer_hung_up")
            return
        # detached so a later agent_say can't cancel it half-way
        asyncio.create_task(self.session.user_said(self.lines.pop(0)))

    async def hangup(self) -> None:
        self.hung_up = True


class DemoProvider:
    name = "demo"

    def __init__(self, realtime: bool = True, no_answer_rate: float = 0.15):
        self.realtime = realtime
        self.no_answer_rate = no_answer_rate

    async def place_call(self, call: Call, lead: Lead) -> str:
        provider_id = f"demo-{call.id}"
        asyncio.create_task(self._run(call.id))
        return provider_id

    async def _run(self, call_id: int, persona: dict | None = None) -> None:
        set_call_status(call_id, "ringing")
        if self.realtime:
            await asyncio.sleep(random.uniform(1.5, 3.5))
        if persona is None and random.random() < self.no_answer_rate:
            set_call_status(call_id, "no_answer", ended_at=utcnow())
            await finalize_call(call_id, [], {}, "no_answer", "no_answer", [], [], [])
            return
        persona = persona or random.choice(PERSONAS)
        _call, agent, lead, variables = load_call_context(call_id)
        transport = DemoTransport(persona, realtime=self.realtime)
        session = CallSession(call_id=call_id, agent=agent, lead=lead, transport=transport, campaign_vars=variables)
        transport.session = session
        await session.start()
