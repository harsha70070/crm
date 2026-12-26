"""Calls, live monitor, analytics, system health."""
from __future__ import annotations

import logging

from collections import Counter
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import require_auth, to_dict
from app.config import settings
from app.db import get_db
from app.models import Agent, Call, Lead, Task, utcnow
from app.voice.session import ACTIVE_SESSIONS

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@router.get("/calls")
def list_calls(lead_id: int | None = None, campaign_id: int | None = None, outcome: str = "", limit: int = 300,
               transcript: int = 0, db: Session = Depends(get_db)):
    stmt = select(Call).order_by(Call.id.desc()).limit(min(limit, 2000))
    if lead_id:
        stmt = stmt.where(Call.lead_id == lead_id)
    if campaign_id:
        stmt = stmt.where(Call.campaign_id == campaign_id)
    if outcome:
        stmt = stmt.where(Call.outcome == outcome)
    calls = db.scalars(stmt).all()
    leads = {l.id: l for l in db.scalars(select(Lead).where(Lead.id.in_([c.lead_id for c in calls if c.lead_id]))).all()}
    return [{**to_dict(c, exclude=None if transcript else {"transcript"}),
             "lead_name": (leads[c.lead_id].name or leads[c.lead_id].phone) if c.lead_id in leads
             else ("Test call" if c.direction == "test" else "Deleted lead")}
            for c in calls]


@router.get("/calls/{call_id}")
def get_call(call_id: int, db: Session = Depends(get_db)):
    c = db.get(Call, call_id)
    if not c:
        raise HTTPException(404)
    lead = db.get(Lead, c.lead_id) if c.lead_id else None
    agent = db.get(Agent, c.agent_id) if c.agent_id else None
    live = ACTIVE_SESSIONS.get(call_id)
    d = to_dict(c)
    if live:
        d["transcript"] = live.transcript
        d["live_collected"] = live.collected
    tasks = db.scalars(select(Task).where(Task.call_id == call_id).order_by(Task.due_at)).all()
    return {**d, "lead": to_dict(lead) if lead else None, "agent_name": agent.name if agent else "",
            "persona": agent.persona_name if agent else "",
            "company": agent.company_name if agent else "", "tasks": [to_dict(t) for t in tasks]}


LANG_NAMES = {"en": "English", "hi": "Hindi", "te": "Telugu", "kn": "Kannada", "ta": "Tamil"}


@router.get("/calls/{call_id}/report.txt", response_class=PlainTextResponse)
def call_report(call_id: int, db: Session = Depends(get_db)):
    """Plain-text call report (conclusion + full conversation) to download, print or share."""
    data = get_call(call_id, db)
    lead = data["lead"] or {}
    who = lead.get("name") or lead.get("phone") or "Test call"
    lines = [f"CALL REPORT - {who}", "=" * 60,
             f"Date: {data['started_at']}   Length: {data['duration_s']}s   Outcome: {data['outcome'] or data['status']}",
             f"Languages: {' -> '.join(LANG_NAMES.get(l, l) for l in data.get('languages_used') or []) or '-'}",
             f"Lead score: {data['score']}/100   Sentiment: {data['sentiment'] or '-'}", "",
             "CONCLUSION", "-" * 60, data["summary"] or "-"]
    ex = data.get("extracted") or {}
    if ex.get("next_step"):
        lines.append(f"Next step: {ex['next_step']}")
    for t in data["tasks"]:
        lines.append(f"Booked: {t['title']} (due {t['due_at']})")
    details = {k: v for k, v in ex.items() if k != "next_step" and v not in (None, "")}
    if details:
        lines += ["", "DETAILS CAPTURED", "-" * 60] + [f"{k.replace('_', ' ').title()}: {v}" for k, v in details.items()]
    lines += ["", "FULL CONVERSATION", "-" * 60]
    for t in data.get("transcript") or []:
        if t.get("role") == "system":
            lines.append(f"   --- {t.get('text')} ---")
            continue
        speaker = (data.get("persona") or "AI agent") + " (AI)" if t.get("role") == "agent" else who
        lines.append(f"[{LANG_NAMES.get(t.get('lang'), t.get('lang') or '')}] {speaker}: {t.get('text')}")
    return "\n".join(lines) + "\n"


@router.post("/calls/{call_id}/hangup")
async def hangup(call_id: int):
    s = ACTIVE_SESSIONS.get(call_id)
    if not s:
        raise HTTPException(404, "call not live")
    await s.end("supervisor_hangup")
    return {"ok": True}


@router.get("/live")
def live_calls():
    return [s.snapshot() for s in list(ACTIVE_SESSIONS.values())]


@router.get("/analytics/overview")
def overview(days: int = 30, db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=days)
    calls = db.scalars(select(Call).where(Call.started_at >= since, Call.direction == "outbound")).all()
    connected = [c for c in calls if c.answered_at]
    outcomes = Counter(c.outcome for c in calls if c.outcome)
    langs = Counter(l for c in connected for l in (c.languages_used or [])[-1:])
    switched = len([c for c in connected if len(set(c.languages_used or [])) > 1])
    lat = [c.latency_avg_ms for c in connected if c.latency_avg_ms and c.channel in ("phone", "web")]
    by_day: dict[str, dict] = {}
    for c in calls:
        k = c.started_at.strftime("%Y-%m-%d")
        d = by_day.setdefault(k, {"date": k, "dialed": 0, "connected": 0, "qualified": 0})
        d["dialed"] += 1
        d["connected"] += 1 if c.answered_at else 0
        d["qualified"] += 1 if c.outcome in ("qualified", "transferred") else 0
    open_tasks = db.scalars(select(Task).where(Task.done.is_(False))).all()
    return {
        "calls": len(calls), "connected": len(connected),
        "connect_rate": round(len(connected) / len(calls) * 100, 1) if calls else 0,
        "qualified": outcomes.get("qualified", 0) + outcomes.get("transferred", 0),
        "interested": sum(outcomes.get(k, 0) for k in ("interested", "qualified", "callback", "transferred")),
        "avg_duration_s": int(sum(c.duration_s for c in connected) / len(connected)) if connected else 0,
        "avg_latency_ms": int(sum(lat) / len(lat)) if lat else 0,
        "minutes": round(sum(c.duration_s for c in calls) / 60, 1),
        "cost_inr": round(sum(c.cost_estimate_inr for c in calls), 2),
        "outcomes": dict(outcomes), "languages": dict(langs), "language_switch_calls": switched,
        "by_day": sorted(by_day.values(), key=lambda d: d["date"]),
        "open_tasks": len(open_tasks), "live_calls": len(ACTIVE_SESSIONS),
    }


RESULT_BUCKETS = ("callback", "interested", "maybe", "not_interested", "unreached")


def result_bucket(outcome: str, extracted: dict | None) -> str:
    """Where a person stands after their latest call. Mirrored in static/src/demo-backend.js."""
    level = str((extracted or {}).get("interest_level") or "").lower()
    if outcome == "callback":
        return "callback"
    if outcome in ("qualified", "transferred") or (outcome == "interested" and level == "high"):
        return "interested"
    if outcome == "interested":
        return "maybe"
    if outcome in ("not_interested", "dnd_request", "wrong_number"):
        return "not_interested"
    if outcome in ("no_answer", "voicemail", "failed", "busy"):
        return "unreached"
    return ""


@router.get("/analytics/results")
def results(days: int = 30, db: Session = Depends(get_db)):
    """One row per person, from their latest finished call: who to call back, who is interested, etc."""
    since = utcnow() - timedelta(days=days)
    calls = db.scalars(select(Call).where(Call.started_at >= since, Call.direction.in_(("outbound", "web")),
                                          Call.lead_id.is_not(None), Call.outcome != "")
                       .order_by(Call.started_at.desc(), Call.id.desc())).all()
    latest: dict[int, Call] = {}
    attempts: Counter = Counter()
    for c in calls:
        attempts[c.lead_id] += 1
        latest.setdefault(c.lead_id, c)
    leads = {l.id: l for l in db.scalars(select(Lead).where(Lead.id.in_(list(latest)))).all()}
    due: dict[int, Task] = {}
    for t in db.scalars(select(Task).where(Task.done.is_(False), Task.lead_id.in_(list(latest)))
                        .order_by(Task.due_at)).all():
        due.setdefault(t.lead_id, t)
    out = {b: {"count": 0, "languages": Counter(), "items": []} for b in RESULT_BUCKETS}
    for lid, c in latest.items():
        lead = leads.get(lid)
        b = result_bucket(c.outcome, c.extracted)
        if not lead or not b:
            continue
        ex = c.extracted or {}
        lang = c.final_language or (c.languages_used or [""])[-1] or lead.preferred_language or ""
        t = due.get(lid)
        out[b]["count"] += 1
        if lang:
            out[b]["languages"][lang] += 1
        out[b]["items"].append({
            "lead_id": lid, "name": lead.name or lead.phone, "phone": lead.phone, "company": lead.company,
            "city": ex.get("city") or lead.city, "lead_status": lead.status,
            "call_id": c.id, "outcome": c.outcome, "score": c.score, "summary": c.summary,
            "next_step": ex.get("next_step", ""), "interest_level": ex.get("interest_level", ""),
            "language": lang, "languages_used": c.languages_used or [], "when": c.started_at.isoformat(),
            "duration_s": c.duration_s, "attempts": attempts[lid],
            "task": {"id": t.id, "title": t.title, "type": t.type, "due_at": t.due_at.isoformat() if t.due_at else None}
            if t else None,
        })
    for b, v in out.items():
        if b == "callback":
            v["items"].sort(key=lambda i: ((i["task"] or {}).get("due_at") or "9999", -i["score"]))
        elif b in ("interested", "maybe"):
            v["items"].sort(key=lambda i: i["when"], reverse=True)
            v["items"].sort(key=lambda i: -i["score"])
        else:
            v["items"].sort(key=lambda i: i["when"], reverse=True)
        v["languages"] = dict(v["languages"])
    reached = sum(out[b]["count"] for b in RESULT_BUCKETS if b != "unreached")
    return {"days": days, "people": reached + out["unreached"]["count"], "reached": reached, "buckets": out}


public_router = APIRouter(prefix="/api")


@public_router.get("/health")
def health():
    from app import main as _main

    err = getattr(_main, "STARTUP_ERROR", "")
    db = settings.database_url.split(":", 1)[0] if settings.database_url else ""
    return {
        "ok": not err, "app": settings.app_name, "database": ("postgres" if db.startswith("postgres") else db or "none"),
        **({"startup_error": err} if err else {}),
        "providers": {
            "stt": settings.resolved_stt_provider if settings.voice_ready else "not configured (text simulator only)",
            "tts": settings.resolved_tts_provider,
            "llm": settings.resolved_llm_provider,
            "telephony": settings.telephony_provider,
        },
        "voice_ready": settings.voice_ready,
        "demo_mode": settings.telephony_provider == "demo",
        "auth": bool(settings.admin_token or settings.admin_password),
        "auth_mode": __import__("app.auth", fromlist=["auth_mode"]).auth_mode(),
        "timezone": settings.timezone,
        "alerts": __import__("app.alerts", fromlist=["channels"]).channels(),
        "voice_isolation": __import__("app.voice.isolation", fromlist=["status"]).status(),
        "voices": voices_status() if settings.voice_ready else None,
    }


_TRANSLATIONS: dict[str, str] = {}


@router.post("/translate")
async def translate(body: dict):
    """English translation of one transcript line (Telugu, Kannada, Tamil, Hindi or mixed), for the Translate button."""
    import httpx

    text = str(body.get("text") or "").strip()[:2000]
    if not text:
        raise HTTPException(400, "Nothing to translate")
    if text in _TRANSLATIONS:
        return {"text": _TRANSLATIONS[text]}
    if not settings.sarvam_api_key:
        raise HTTPException(503, "Translation needs the Sarvam AI key")
    src = {"hi": "hi-IN", "te": "te-IN", "kn": "kn-IN", "ta": "ta-IN"}.get(str(body.get("lang") or ""), "auto")
    url, key = "https://api.sarvam.ai/translate", {"api-subscription-key": settings.sarvam_api_key}
    if src == "auto":  # work out the language from the letters (Telugu, Kannada, Tamil, Hindi)
        from app.voice.languages import detect_script_language
        src = {"hi": "hi-IN", "te": "te-IN", "kn": "kn-IN", "ta": "ta-IN"}.get(detect_script_language(text) or "", "auto")
    tries = ([{"model": "sarvam-translate:v1", "source_language_code": src}] if src != "auto" else []) + [
        {"model": "mayura:v1", "source_language_code": src, "mode": "modern-colloquial"},
        {"model": "mayura:v1", "source_language_code": "auto"}]
    out, last = "", None
    async with httpx.AsyncClient(timeout=15) as client:
        for t in tries:  # newest model first (better with Telugu-English mixing), older ones as backup
            try:
                r = await client.post(url, headers=key, json={"input": text, "target_language_code": "en-IN", **t})
                if r.status_code < 400 and (r.json().get("translated_text") or "").strip():
                    out = r.json()["translated_text"].strip()
                    break
                last = f"{t['model']} {r.status_code}: {r.text[:160]}"
            except Exception as e:  # noqa: BLE001
                last = f"{t['model']}: {e}"
    if not out:
        logging.getLogger("nestweb.translate").warning("translation failed: %s", last)
        raise HTTPException(502, "Couldn't translate right now. Try again in a moment.")
    if len(_TRANSLATIONS) > 2000:
        _TRANSLATIONS.clear()
    _TRANSLATIONS[text] = out
    return {"text": out}


@router.get("/voices")
async def voices_list():
    """Voices you can pick, with the one in use. One-voice mode (default): the same list and choice in every language."""
    from app.voice.languages import voice_for, voice_mode
    from app.voice.tts.sarvam_tts import CANDIDATES, ONE_VOICES, VOICE_OK, pick_speaker

    from app.db import db_session

    with db_session() as db:
        agent = db.scalars(select(Agent).order_by(Agent.id)).first()
        overrides = dict(agent.voices or {}) if agent else {}
        gender = agent.voice_gender if agent else "female"
    out = {"mode": voice_mode()}
    from app.voice.tts.cartesia_tts import list_indian_voices

    lang_name = {"te": "Telugu", "kn": "Kannada", "ta": "Tamil", "hi": "Hindi"}
    premium = [{"speaker": "cartesia:" + v["id"], "label": f"{v['name']} · Cartesia premium ({lang_name.get(v['language'], v['language'])} voice)",
                "gender": v["gender"]} for v in await list_indian_voices()]
    clones = [{"speaker": "clone:" + c["id"], "label": f"{c.get('name') or 'Your voice'} · your own voice, every language",
               "gender": c.get("gender", "male"), "clone": True} for c in (overrides.get("clones") or [])]
    for lang in ("te", "kn", "ta", "hi", "en"):
        items = ONE_VOICES if out["mode"] == "one" else CANDIDATES.get(lang, [])
        current = pick_speaker(lang, voice_for(lang, gender, overrides))
        out[lang] = {"current": current, "voices": clones + premium + [
            {"speaker": sp, "label": label, "gender": g} for sp, label, g in items if VOICE_OK.get(sp, True)]}
    return out


@router.post("/voices/clone")
async def voices_clone(body: dict):
    """Make a voice from a short recording (10-15 s, WAV, sent as base64 by the browser). Only with the speaker's
    permission: the request must say so."""
    import base64

    from app.voice.tts.sarvam_tts import create_clone

    if not body.get("consent"):
        raise HTTPException(400, "Please confirm this is your voice or that you have the speaker's permission.")
    if not settings.sarvam_api_key:
        raise HTTPException(400, "Add a Sarvam AI key first.")
    try:
        wav = base64.b64decode(str(body.get("audio_b64") or ""), validate=False)
    except ValueError:
        raise HTTPException(400, "The recording couldn't be read.") from None
    if len(wav) < 24000 * 2 * 5 // 3:  # well under 5 seconds even at 8 kHz
        raise HTTPException(400, "The recording is too short. Send 10 to 15 seconds of clear speech.")
    if len(wav) > 20 * 1024 * 1024:
        raise HTTPException(400, "The recording is too large. Send 10 to 15 seconds.")
    name = str(body.get("name") or "My voice").strip()[:60]
    gender = "female" if body.get("gender") == "female" else "male"
    lang = str(body.get("language") or "te")
    locale = {"te": "te-IN", "kn": "kn-IN", "ta": "ta-IN", "hi": "hi-IN", "en": "en-IN"}.get(lang, "te-IN")
    try:
        made = await create_clone(wav, name, locale, gender)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"Sarvam couldn't make a voice from this recording: {e}") from None
    entry = {"id": made["id"], "name": name, "gender": gender, "language": lang, "reference_text": made["reference_text"]}
    from app.db import db_session

    with db_session() as db:
        for agent in db.scalars(select(Agent)).all():
            v = dict(agent.voices or {})
            v["clones"] = [c for c in (v.get("clones") or []) if c.get("id") != entry["id"]] + [entry]
            agent.voices = v
    return {"ok": True, "speaker": "clone:" + entry["id"], **entry}


@router.post("/voices/choose")
async def voices_choose(body: dict):
    """Use this voice on every agent: for every language (lang "all", one-voice mode) or for one language."""
    from app.voice.tts.sarvam_tts import CANDIDATES, ONE_VOICES

    lang, speaker = str(body.get("lang", "") or "all"), str(body.get("speaker", ""))
    allowed = {sp for sp, _, _ in ONE_VOICES} if lang == "all" else {sp for sp, _, _ in CANDIDATES.get(lang, [])}
    from app.db import db_session

    with db_session() as db:
        agents = db.scalars(select(Agent)).all()
        clones = {"clone:" + c["id"]: c for a in agents for c in ((a.voices or {}).get("clones") or [])}
        cartesia = {}
        if speaker.startswith("cartesia:"):
            from app.voice.tts.cartesia_tts import list_indian_voices

            cartesia = {"cartesia:" + v["id"]: v for v in await list_indian_voices()}
        if speaker.startswith("clone:") or speaker.startswith("cartesia:"):
            if speaker not in clones and speaker not in cartesia:
                raise HTTPException(400, "Unknown voice")
            lang = "all"  # a cloned or Cartesia voice speaks every language
        elif speaker not in allowed:
            raise HTTPException(400, "Unknown voice")
        gender = (next((g for sp, _, g in ONE_VOICES if sp == speaker), None) or clones.get(speaker, {}).get("gender")
                  or cartesia.get(speaker, {}).get("gender"))
        for agent in agents:
            agent.voices = {**(agent.voices or {}), lang: speaker}
            if lang == "all" and gender in ("male", "female"):
                agent.voice_gender = gender  # Hindi verbs and the stock fallback voice follow the voice's gender
    return {"ok": True, "lang": lang, "speaker": speaker, "gender": gender}


@router.get("/voices/preview")
async def voice_preview(lang: str = "en", gender: str = "female", speaker: str = "", name: str = ""):
    """A short sample of the agent's voice in one language (WAV), to compare voices before calling."""
    import io
    import wave

    from fastapi.responses import Response

    from app.voice.languages import LANGUAGES
    from app.voice.tts.base import create_tts
    from app.voice.tts.sarvam_tts import SAMPLE_LINES

    if lang not in LANGUAGES:
        raise HTTPException(404, "Unknown language")
    if not settings.voice_ready:
        raise HTTPException(400, "Add a Sarvam AI key first.")
    tts = create_tts(24000)
    voice = speaker or LANGUAGES[lang]["voices"]["male" if gender == "male" else "female"]
    from app.db import db_session

    with db_session() as db:
        agent = db.scalars(select(Agent).order_by(Agent.id)).first()
        clones = list(((agent.voices or {}).get("clones") or []) if agent else [])
        persona = agent.persona_name if agent else "Priya"
    clone = next((c for c in clones if "clone:" + c["id"] == speaker), None)
    if clone:
        gender = clone.get("gender", gender)
    line = SAMPLE_LINES[lang].format(name=(name or persona or "Priya")[:30])
    if gender == "male" and lang == "hi":
        line = line.replace("बात कर रही हूँ", "बात कर रहा हूँ")
    try:
        pcm = b"".join([p async for p in tts.stream(line, lang, voice)])
    finally:
        await tts.close()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(pcm)
    return Response(buf.getvalue(), media_type="audio/wav", headers={"Cache-Control": "no-store"})


def voices_status() -> dict:
    from app.voice.tts.cartesia_tts import cartesia_enabled
    from app.voice.languages import voice_for, voice_mode
    from app.voice.tts.sarvam_tts import pick_speaker

    mode = voice_mode()
    out = {"provider": "Sarvam Bulbul (one voice for every language)" if mode == "one" else "Sarvam Bulbul (native voice per language)",
           "mode": mode, "speakers": {l: pick_speaker(l, "") for l in ("en", "hi", "te", "kn", "ta")}}
    try:  # what the agent actually uses (chosen on Go live → Priya's voice) and the language calls open in
        from app.db import db_session
        with db_session() as db:
            agent = db.scalars(select(Agent).order_by(Agent.id)).first()
            if agent:
                out["in_use"] = {l: pick_speaker(l, voice_for(l, agent.voice_gender, agent.voices or {})) for l in out["speakers"]}
                out["opens_in"] = agent.default_language
    except Exception:  # noqa: BLE001
        pass
    return out


@router.post("/alerts/test")
async def alerts_test():
    """Send a test booking alert to every configured channel (ntfy / Telegram)."""
    from app.alerts import channels, notify

    if not channels():
        return {"ok": False, "sent": [], "message": "No alert channel is set up yet."}
    sent = await notify("Test alert from NestWeb CRM", "Booking alerts are working. You'll get one like this "
                        "whenever a caller books a site visit or asks for a callback.",
                        settings.public_base_url.rstrip("/") + "/#calls")
    return {"ok": bool(sent), "sent": sent, "message": "Sent" if sent else "The alert service refused it: check the topic or bot settings."}


@router.get("/diagnostics")
async def diagnostics():
    """Try each provider for real (a 1-sentence AI reply, a short voice clip, opening the listening stream)
    and report what works, with the provider's own error message when something doesn't."""
    import asyncio
    import time as _t

    from app.voice.llm.base import create_llm
    from app.voice.stt.base import create_stt
    from app.voice.tts.base import create_tts

    async def timed(coro_fn, limit: float = 25):
        t0 = _t.monotonic()
        try:
            detail = await asyncio.wait_for(coro_fn(), timeout=limit)
            return {"ok": True, "ms": round((_t.monotonic() - t0) * 1000), "detail": detail}
        except Exception as e:  # report, don't raise
            msg = str(e) or e.__class__.__name__
            if isinstance(e, asyncio.TimeoutError):
                msg = f"no answer within {limit:.0f} s"
            return {"ok": False, "ms": round((_t.monotonic() - t0) * 1000), "error": msg[:400]}

    async def llm_check():
        llm = create_llm()
        text, tools = "", 0
        async for ev in llm.stream("You are a friendly assistant on a phone call. Reply in one short sentence.",
                                   [{"role": "user", "content": "Say hello and ask how you can help."}], [], {}):
            if ev["type"] == "text":
                text += ev["text"]
            elif ev["type"] == "tool_call":
                tools += 1
        if not text.strip():
            raise RuntimeError("the AI brain answered with an empty reply")
        return f'{settings.resolved_llm_provider}: "{text.strip()[:120]}"'

    async def tts_check():
        tts = create_tts(16000)
        n = 0
        try:
            async for chunk in tts.stream("Hello, this is a test.", "en", ""):
                n += len(chunk)
        finally:
            close = getattr(tts, "close", None)
            if close:
                await close()
        if not n:
            raise RuntimeError("no audio came back")
        return f"{settings.resolved_tts_provider}: {n / 32000:.1f} s of audio"

    async def stt_check():
        if not settings.voice_ready:
            raise RuntimeError("no speech-to-text provider configured (set SARVAM_API_KEY)")

        async def nop(*a):
            return None
        stt = create_stt(16000, ["en"], nop, nop)
        await stt.start()
        stt.push(b"\x00\x00" * 3200)
        await asyncio.sleep(0.3)
        filtered = getattr(stt, "_filtered", None)
        await stt.stop()
        extra = "" if filtered is None else ("; noise filter on" if filtered else "; noise filter not accepted, using defaults")
        return f"{settings.resolved_stt_provider}: listening stream opened{extra}"

    llm, tts, stt = await asyncio.gather(timed(llm_check), timed(tts_check), timed(stt_check, 15))
    return {"llm": llm, "tts": tts, "stt": stt}
