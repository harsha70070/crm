"""Tools the agent can call mid-conversation (function calling)."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.config import settings

TOOLS: list[dict] = [
    {
        "name": "update_lead",
        "description": "Save any detail the customer shares (name, city, need, budget, timeline, email, interest, and "
                       "the agent's own fields). Call it as soon as you learn something. Values in English where possible.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "company": {"type": "string"},
                "city": {"type": "string"},
                "business_type": {"type": "string"},
                "need": {"type": "string", "description": "What problem they want solved"},
                "budget": {"type": "string", "description": "e.g. '₹10,000/month'"},
                "timeline": {"type": "string", "description": "e.g. 'within 2 weeks'"},
                "email": {"type": "string"},
                "interest_level": {"type": "string", "enum": ["low", "medium", "high"]},
                "notes": {"type": "string"},
            },
        },
    },
    {
        "name": "schedule_callback",
        "description": "Book a callback, a demo meeting or a site visit at the time the customer chose.",
        "parameters": {
            "type": "object",
            "properties": {
                "type": {"type": "string", "enum": ["callback", "demo", "site_visit"]},
                "when_iso": {"type": "string", "description": "ISO 8601 local datetime (Asia/Kolkata), e.g. 2026-12-08T11:00"},
                "when_text": {"type": "string", "description": "How the customer said it, e.g. 'tomorrow 11 am'"},
                "notes": {"type": "string"},
            },
            "required": ["type", "when_text"],
        },
    },
    {
        "name": "transfer_call",
        "description": "Transfer to a human on the team when the customer asks for a person or wants to buy now.",
        "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}},
    },
    {
        "name": "mark_do_not_call",
        "description": "Customer asked not to be called again. Add them to the do-not-call list, apologise, then end the call.",
        "parameters": {"type": "object", "properties": {"reason": {"type": "string"}}},
    },
    {
        "name": "end_call",
        "description": "Hang up after you've said goodbye.",
        "parameters": {
            "type": "object",
            "properties": {
                "outcome": {"type": "string", "enum": ["interested", "qualified", "callback", "not_interested",
                                                        "voicemail", "wrong_number", "dnd_request", "transferred"]},
                "reason": {"type": "string"},
            },
            "required": ["outcome"],
        },
    },
]

_DAY_WORDS = {
    0: [r"\btoday\b", r"\baaj\b", r"आज", r"\bivala\b", r"ఈరోజు", r"ఇవాళ", r"\bivattu\b", r"ಇವತ್ತು", r"ಇಂದು"],
    1: [r"\btomorrow\b", r"\bkal\b", r"कल", r"\brepu\b", r"రేపు", r"\bnaale\b", r"\bnale\b", r"ನಾಳೆ"],
    2: [r"day after tomorrow", r"\bparson\b", r"परसों", r"ఎల్లుండి", r"\bellundi\b", r"ನಾಡಿದ್ದು", r"\bnaadiddu\b"],
}
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_EVENING = re.compile(r"\b(pm|evening|shaam|sham|saayantram|sanje)\b|शाम|సాయంత్రం|ಸಂಜೆ", re.I)
_MORNING = re.compile(r"\b(am|morning|subah|udayam|beligge)\b|सुबह|ఉదయం|ಬೆಳಿಗ್ಗೆ", re.I)
_AFTERNOON = re.compile(r"\b(afternoon|dopahar|madhyahnam|madhyahna)\b|दोपहर|మధ్యాహ్నం|ಮಧ್ಯಾಹ್ನ", re.I)


def now_local() -> datetime:
    return datetime.now(ZoneInfo(settings.timezone))


def parse_when(text: str, iso: str | None = None, base: datetime | None = None) -> datetime | None:
    """Best-effort parse of 'tomorrow 11am', 'kal 4 baje', 'రేపు సాయంత్రం 5', 'ನಾಳೆ 10 ಗಂಟೆಗೆ'. Returns local naive datetime."""
    base = base or now_local().replace(tzinfo=None)
    if iso:
        try:
            dt = datetime.fromisoformat(iso.replace("Z", ""))
            return dt.replace(tzinfo=None)
        except ValueError:
            pass
    if not text:
        return None
    t = text.lower()
    day_offset = None
    for off in (2, 0, 1):  # check 'day after tomorrow' before 'tomorrow'
        if any(re.search(p, t) for p in _DAY_WORDS[off]):
            day_offset = off
            break
    target = base
    if day_offset is not None:
        target = base + timedelta(days=day_offset)
    else:
        for i, wd in enumerate(_WEEKDAYS):
            if wd in t:
                delta = (i - base.weekday()) % 7 or 7
                target = base + timedelta(days=delta)
                day_offset = delta
                break
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", t)
    hour, minute = None, 0
    if m:
        hour = int(m.group(1))
        minute = int(m.group(2) or 0)
        ampm = m.group(3)
        if ampm == "pm" and hour < 12:
            hour += 12
        elif ampm == "am" and hour == 12:
            hour = 0
        elif not ampm:
            if _EVENING.search(t) and hour < 12:
                hour += 12
            elif _AFTERNOON.search(t) and hour < 6:
                hour += 12
            elif not _MORNING.search(t) and 1 <= hour <= 7:
                hour += 12  # "4 baje" on a business call almost always means 4 pm
    elif _EVENING.search(t):
        hour = 17
    elif _AFTERNOON.search(t):
        hour = 14
    elif _MORNING.search(t):
        hour = 11
    if hour is None and day_offset is None:
        return None
    if hour is None:
        hour = 11
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    result = target.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if result <= base:
        result += timedelta(days=1)
    return result


_JSON_TYPES = {"number": "number", "boolean": "boolean"}


def tools_for(agent) -> list[dict]:
    """TOOLS, with update_lead extended by the agent's own analysis fields (e.g. BHK, home loan for real estate)."""
    import copy

    tools = copy.deepcopy(TOOLS)
    upd = next(t for t in tools if t["name"] == "update_lead")
    props = upd["parameters"]["properties"]
    for f in (getattr(agent, "analysis_fields", None) or []):
        name = str(f.get("name") or "").strip()
        if not name or not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]{0,40}", name) or name in props:
            continue
        spec: dict = {"type": _JSON_TYPES.get(f.get("type"), "string")}
        if f.get("description"):
            spec["description"] = f["description"]
        if f.get("type") == "selector" and f.get("options"):
            spec["description"] = (spec.get("description", "") + " One of: " + ", ".join(map(str, f["options"]))).strip()
        props[name] = spec
    return tools
