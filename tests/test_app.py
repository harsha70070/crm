"""End-to-end tests through the real API and call engine (mock LLM, demo telephony)."""
import asyncio
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.voice.llm.anthropic_llm import to_anthropic_messages
from app.voice.llm.openai_llm import to_openai_messages

AGENT = {
    "name": "Test agent", "persona_name": "Priya", "company_name": "Acme", "goal": "Qualify",
    "languages": ["en", "hi", "te", "kn"], "default_language": "en",
}


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def agent_id(client):
    return client.post("/api/agents", json=AGENT).json()["id"]


def test_health(client):
    h = client.get("/api/health").json()
    assert h["ok"] and h["providers"]["llm"] == "mock" and h["demo_mode"]


def test_agent_requires_ai_disclosure(client):
    bad = {**AGENT, "opening_lines": {"en": "Hi, this is Priya from Acme."}}
    r = client.post("/api/agents", json=bad)
    assert r.status_code == 400 and "AI" in r.json()["detail"]


def test_lead_crud_and_import(client):
    r = client.post("/api/leads", json={"name": "Ravi", "phone": "98765 43210", "consent": True})
    assert r.status_code == 200 and r.json()["phone"] == "+919876543210"
    assert client.post("/api/leads", json={"name": "Dup", "phone": "9876543210"}).status_code == 409
    csv = "name,phone,city,preferred_language,consent\nLakshmi,9876500001,Mysuru,kn,yes\nBad,123,,,\n"
    res = client.post("/api/leads/import", content=csv, headers={"Content-Type": "text/csv"}).json()
    assert res["created"] == 1 and res["skipped"][0]["reason"] == "invalid phone"
    leads = client.get("/api/leads?q=Lakshmi").json()
    assert leads[0]["preferred_language"] == "kn"


def _run_simulator(client, agent_id, lines, lead_id=None):
    url = f"/ws/simulator?agent_id={agent_id}" + (f"&lead_id={lead_id}" if lead_id else "")
    events = []
    with client.websocket_connect(url) as ws:
        def drain_until(pred, timeout=5):
            end = time.time() + timeout
            while time.time() < end:
                ev = json.loads(ws.receive_text())
                events.append(ev)
                if pred(ev):
                    return ev
            raise AssertionError("timeout")

        drain_until(lambda e: e["type"] == "agent_say")
        hung_up = False
        for line in lines:
            ws.send_text(json.dumps({"type": "user", "text": line}))
            ev = drain_until(lambda e: e["type"] in ("agent_say", "hangup"))
            if ev["type"] == "hangup":
                hung_up = True
                break
        if not hung_up:
            drain_until(lambda e: e["type"] == "hangup", timeout=8)
    return events


def _wait_call_done(client, call_id, timeout=8):
    end = time.time() + timeout
    while time.time() < end:
        c = client.get(f"/api/calls/{call_id}").json()
        if c["outcome"]:
            return c
        time.sleep(0.1)
    raise AssertionError("call not finalised")


def test_simulator_telugu_switch_books_demo(client, agent_id):
    lead = client.post("/api/leads", json={"name": "Suresh", "phone": "9876511111", "consent": True}).json()
    events = _run_simulator(client, agent_id, [
        "Yes, tell me.", "Telugu lo matladandi please.", "నాకు బట్టల షాప్ ఉంది.", "హైదరాబాద్", "కొత్త కస్టమర్లు కావాలి.",
        "నెలకు 10 వేలు.", "వచ్చే వారం నుండి.", "రేపు సాయంత్రం 5 గంటలకు."], lead_id=lead["id"])
    switches = [e for e in events if e["type"] == "language_switch"]
    assert switches and switches[0]["lang"] == "te"
    agent_lines = [e for e in events if e["type"] == "agent_say"]
    assert "AI" in agent_lines[0]["text"]                                   # disclosure in the opening
    assert any("డెమో" in e["text"] for e in agent_lines)                    # spoke Telugu after switching
    call_id = events[0]["call_id"]
    call = _wait_call_done(client, call_id)
    assert call["outcome"] == "qualified"
    assert call["languages_used"] == ["en", "te"]
    assert call["extracted"]["city"] == "Hyderabad"
    assert call["extracted"]["budget"] == "₹10,000/month"
    lead_after = client.get(f"/api/leads/{lead['id']}").json()
    assert lead_after["status"] == "qualified" and lead_after["preferred_language"] == "te"
    assert any(t["type"] == "demo" for t in lead_after["tasks"])


def test_opt_out_adds_to_dnd_and_blocks_calls(client, agent_id):
    lead = client.post("/api/leads", json={"name": "Meena", "phone": "9876522222", "consent": True}).json()
    events = _run_simulator(client, agent_id, ["నాకు కాల్ చేయకండి"], lead_id=lead["id"])
    _wait_call_done(client, events[0]["call_id"])
    assert any(d["phone"] == "+919876522222" for d in client.get("/api/dnd").json())
    r = client.post(f"/api/leads/{lead['id']}/call", json={"agent_id": agent_id})
    assert r.status_code == 400 and "do-not-call" in r.json()["detail"]


def test_campaign_skips_leads_without_consent_and_runs(client, agent_id):
    ok = client.post("/api/leads", json={"name": "Kavya", "phone": "9876533333", "consent": True}).json()
    no = client.post("/api/leads", json={"name": "Imran", "phone": "9876544444", "consent": False}).json()
    camp = client.post("/api/campaigns", json={"name": "T", "agent_id": agent_id, "lead_ids": [ok["id"], no["id"]],
                                               "window_start": "00:00", "window_end": "23:59",
                                               "days": [0, 1, 2, 3, 4, 5, 6]}).json()
    client.post(f"/api/campaigns/{camp['id']}/start")
    end = time.time() + 40
    detail = None
    while time.time() < end:
        detail = client.get(f"/api/campaigns/{camp['id']}").json()
        states = {x["lead_id"]: x for x in detail["leads"]}
        if states[no["id"]]["state"] == "skipped" and states[ok["id"]]["state"] in ("done", "retry"):
            break
        time.sleep(0.5)
    states = {x["lead_id"]: x for x in detail["leads"]}
    assert states[no["id"]]["state"] == "skipped" and states[no["id"]]["skip_reason"] == "no recorded consent"
    assert states[ok["id"]]["state"] in ("done", "retry")
    assert detail["stats"]["funnel"]["dialed"] >= 1


def test_message_converters():
    msgs = [{"role": "assistant", "content": "Hello"}, {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "name": "update_lead", "arguments": {"city": "Pune"}}]},
            {"role": "tool", "tool_call_id": "t1", "name": "update_lead", "content": "saved"},
            {"role": "user", "content": "ok"}]
    a = to_anthropic_messages(msgs)
    assert a[0]["role"] == "user"                       # placeholder before the opening line
    assert [m["role"] for m in a] == ["user", "assistant", "user", "assistant", "user"]
    assert a[-1]["content"][0]["type"] == "tool_result" and a[-1]["content"][1]["text"] == "ok"
    o = to_openai_messages("sys", msgs)
    assert o[0]["role"] == "system" and o[3]["tool_calls"][0]["function"]["name"] == "update_lead"
    assert o[4]["role"] == "tool"


def test_audio_session_barge_in_and_latency():
    """Drive an audio-mode session with a fake STT + mock TTS to check barge-in and latency metrics."""
    from app.models import Agent
    from app.telephony.base import create_call
    from app.voice import session as sess_mod
    from app.voice.session import CallSession, Transport
    from app.voice.tts.mock_tts import MockTTS

    class FakeTransport(Transport):
        mode = "audio"
        sample_rate = 8000

        def __init__(self):
            self.audio = 0
            self.cleared = 0

        async def send_audio(self, pcm):
            self.audio += len(pcm)

        async def clear_audio(self):
            self.cleared += 1

    class FakeSTT:
        sample_rate = 8000

        async def start(self): ...
        def push(self, pcm): ...
        async def stop(self): ...

    async def run():
        from app.db import db_session, init_db

        init_db()
        with db_session() as db:
            a = Agent(**AGENT)
            db.add(a)
            db.flush()
            aid = a.id
            db.expunge(a)
        call_id = create_call(None, aid, None, "phone", "test")
        tr = FakeTransport()
        s = CallSession(call_id=call_id, agent=a, lead=None, transport=tr)
        import app.voice.stt.base as stt_base
        import app.voice.tts.base as tts_base

        orig_stt, orig_tts = stt_base.create_stt, tts_base.create_tts
        stt_base.create_stt = lambda *a_, **k: FakeSTT()
        tts_base.create_tts = lambda rate: MockTTS(rate, realtime=True)
        try:
            await s.start()
            await asyncio.sleep(0.3)
            assert s.is_speaking                          # opening line is playing
            await s._on_partial("hello wait", "en")       # caller talks over the agent
            assert tr.cleared >= 1 and not s.is_speaking
            await s.user_said("Yes, go ahead.", "en")
            await asyncio.sleep(0.6)
            assert s.latencies and s.latencies[0] < 1500  # first audio quickly after end of speech
            await s.end("test")
        finally:
            stt_base.create_stt, tts_base.create_tts = orig_stt, orig_tts
        assert call_id not in sess_mod.ACTIVE_SESSIONS

    asyncio.run(run())


def test_deleting_a_campaign_lead_does_not_break_the_dialer(client, agent_id):
    """Regression: a deleted lead left an orphan campaign row that crashed every dialer tick."""
    a = client.post("/api/leads", json={"name": "Gone", "phone": "9876555501", "consent": True}).json()
    b = client.post("/api/leads", json={"name": "Stays", "phone": "9876555502", "consent": True}).json()
    camp = client.post("/api/campaigns", json={"name": "orphan", "agent_id": agent_id, "lead_ids": [a["id"], b["id"]],
                                               "window_start": "00:00", "window_end": "23:59", "days": [0, 1, 2, 3, 4, 5, 6]}).json()
    assert client.delete(f"/api/leads/{a['id']}").json()["ok"]
    client.post(f"/api/campaigns/{camp['id']}/start")
    end = time.time() + 30
    while time.time() < end:
        d = client.get(f"/api/campaigns/{camp['id']}").json()
        if d["stats"]["funnel"]["dialed"] >= 1:
            break
        time.sleep(0.5)
    assert d["stats"]["funnel"]["dialed"] >= 1           # remaining lead still gets called
    assert [x["lead_id"] for x in d["leads"]] == [b["id"]]


def test_call_report_and_tasks_in_call_detail(client, agent_id):
    lead = client.post("/api/leads", json={"name": "Report", "phone": "9876555503", "consent": True}).json()
    events = _run_simulator(client, agent_id, ["Yes, go ahead.", "I run a pharmacy.", "Pune", "More customers", "20000", "Next month",
                                               "Tomorrow 3 pm"], lead_id=lead["id"])
    call = _wait_call_done(client, events[0]["call_id"])
    assert call["tasks"] and call["tasks"][0]["type"] == "demo"
    txt = client.get(f"/api/calls/{call['id']}/report.txt").text
    assert "CONCLUSION" in txt and "FULL CONVERSATION" in txt and "Priya (AI)" in txt and "Report:" in txt


def test_stale_calls_recovered_after_restart(client, agent_id):
    from app.db import db_session
    from app.dialer import recover_stale_calls
    from app.models import Call

    with db_session() as db:
        c = Call(agent_id=agent_id, status="in_progress", channel="phone", provider="exotel")
        db.add(c)
        db.flush()
        cid = c.id
    assert recover_stale_calls() >= 1
    got = client.get(f"/api/calls/{cid}").json()
    assert got["status"] == "failed" and got["end_reason"] == "server_restart"


def test_results_buckets(client):
    from app.api.calls import result_bucket
    assert result_bucket("callback", {}) == "callback"
    assert result_bucket("qualified", {}) == "interested"
    assert result_bucket("interested", {"interest_level": "high"}) == "interested"
    assert result_bucket("interested", {"interest_level": "medium"}) == "maybe"
    assert result_bucket("dnd_request", {}) == "not_interested"
    assert result_bucket("no_answer", {}) == "unreached"
    r = client.get("/api/analytics/results").json()
    assert set(r["buckets"]) == {"callback", "interested", "maybe", "not_interested", "unreached"}
    total = sum(b["count"] for b in r["buckets"].values())
    assert total == r["people"] and r["reached"] <= r["people"]
    for b in r["buckets"].values():
        assert len(b["items"]) == b["count"]
        assert len({i["lead_id"] for i in b["items"]}) == b["count"]  # one row per person


def test_export_feeds(client):
    r = client.get("/api/export/results.csv")
    assert r.status_code == 200 and r.text.startswith("﻿Group,Name,Phone")
    r = client.get("/api/export/results.csv?bucket=callback")
    assert all(line.startswith("Call back,") for line in r.text.strip().splitlines()[1:])
    assert client.get("/api/export/calls.csv").text.startswith("﻿Call ID,")
    assert client.get("/api/export/leads.csv").text.startswith("﻿Lead ID,")
    calls = client.get("/api/calls?transcript=1&limit=5").json()
    assert all("transcript" in c for c in calls)


def test_simulator_unknown_agent(client):
    with client.websocket_connect("/ws/simulator?agent_id=99999") as ws:
        msg = json.loads(ws.receive_text())
        assert msg["type"] == "error" and "agent" in msg["message"]


def test_public_link_security(client, agent_id):
    from app.share import agent_from_token, link_token
    tok = link_token(agent_id)
    assert agent_from_token(tok) == agent_id and agent_from_token(f"{agent_id}-AAAA") is None and agent_from_token("x") is None
    assert client.get(f"/talk/{agent_id}-forged").status_code == 404
    assert client.get(f"/api/public/talk/{tok}").json()["voice_ready"] is False
    share = client.get(f"/api/agents/{agent_id}/share").json()
    assert share["path"] == f"/talk/{tok}"
    with client.websocket_connect(f"/ws/public-call?t={tok}&name=A&phone=9876500002") as ws:
        assert json.loads(ws.receive_text())["type"] == "error"  # no voice provider in tests: refused politely


def test_real_estate_opening_without_name(client):
    from app.models import Agent
    from app.seed import REAL_ESTATE_AGENT
    from app.voice.session import CallSession

    agent = Agent(**REAL_ESTATE_AGENT)
    for lang, expect in (("en", "Hi, Priya here"), ("te", "నమస్తే, నేను Priya"), ("hi", "नमस्ते, मैं Priya")):
        s = CallSession(call_id=0, agent=agent, lead=None, transport=None, campaign_vars={})
        s.tracker.current = lang
        line = s._opening_line()
        assert line.startswith(expect), line
        assert "{" not in line


def test_old_real_estate_agent_is_upgraded_to_portfolio(client):
    from sqlalchemy import select
    from app.db import db_session
    from app.models import Agent
    from app.seed import REAL_ESTATE_AGENT, ensure_starter_agents

    with db_session() as db:
        old = Agent(**{**REAL_ESTATE_AGENT, "business_context": "PROJECT (fictional demo): Nest Greens by Nest Homes, Tellapur."})
        custom = Agent(**{**REAL_ESTATE_AGENT, "business_context": "My own real project facts."})
        db.add_all([old, custom]); db.flush(); ids = (old.id, custom.id)
    ensure_starter_agents()
    with db_session() as db:
        a, b = (db.get(Agent, i) for i in ids)
        assert "BENGALURU" in a.business_context and "Chennai" in a.business_context
        assert any(f["name"] == "city" for f in a.analysis_fields)
        assert b.business_context == "My own real project facts."


def test_booking_sends_alert(client, agent_id, monkeypatch):
    import app.alerts as alerts
    sent = []

    class FakeClient:
        def __init__(self, *a, **k): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, json=None, **k):
            sent.append((url, json))
            class R:
                def raise_for_status(self): pass
            return R()

    monkeypatch.setenv("ALERT_NTFY_TOPIC", "nestweb-test-topic")
    monkeypatch.setattr(alerts.httpx, "AsyncClient", FakeClient)
    lead = client.post("/api/leads", json={"name": "Anitha", "phone": "9876547771", "consent": True}).json()
    events = _run_simulator(client, agent_id, ["Yes, tell me.", "I run a bakery.", "Chennai", "More customers.",
                                               "About 10,000 a month.", "Next week.", "Tomorrow at 5 pm."], lead_id=lead["id"])
    _wait_call_done(client, events[0]["call_id"])
    import time
    for _ in range(40):
        if sent: break
        time.sleep(0.1)
    assert sent and sent[0][1]["topic"] == "nestweb-test-topic"
    assert "booked" in sent[0][1]["title"] and "Anitha" in sent[0][1]["title"] and "+919876547771" in sent[0][1]["message"]
    assert client.get("/api/health").json()["alerts"] == ["ntfy"]
    assert client.post("/api/alerts/test").json()["ok"]


def test_username_password_login(client, monkeypatch):
    from app import auth
    from app.config import settings
    monkeypatch.setattr(settings, "admin_username", "harsha")
    monkeypatch.setattr(settings, "admin_password", "Correct-Horse-42")
    monkeypatch.setattr(settings, "admin_token", "")
    auth._attempts.clear()
    assert client.get("/api/leads").status_code == 401
    assert client.get("/api/health").json()["auth_mode"] == "password"
    assert client.post("/api/login", json={"username": "harsha", "password": "wrong"}).status_code == 401
    r = client.post("/api/login", json={"username": "Harsha", "password": "Correct-Horse-42"}).json()
    assert r["ok"] and r["token"].startswith("s.")
    assert client.get("/api/leads", headers={"Authorization": "Bearer " + r["token"]}).status_code == 200
    assert client.get("/api/leads", headers={"Authorization": "Bearer s.forged"}).status_code == 401
    monkeypatch.setattr(settings, "admin_password", "Changed-Password-7")      # changing it signs everyone out
    assert client.get("/api/leads", headers={"Authorization": "Bearer " + r["token"]}).status_code == 401
    for _ in range(10):
        client.post("/api/login", json={"username": "harsha", "password": "x"})
    assert client.post("/api/login", json={"username": "harsha", "password": "Changed-Password-7"}).status_code == 429
    auth._attempts.clear()


def test_old_admin_token_still_works(client, monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "admin_token", "old-token-123")
    monkeypatch.setattr(settings, "admin_password", "")
    assert client.get("/api/leads", headers={"Authorization": "Bearer old-token-123"}).status_code == 200
    assert client.get("/api/leads").status_code == 401


def test_pick_a_voice_per_language(client, monkeypatch):
    monkeypatch.setenv("SARVAM_VOICE_STYLE", "native")  # per-language voices
    from app.voice.languages import voice_for
    from app.voice.tts.sarvam_tts import pick_speaker
    v = client.get("/api/voices").json()
    te = [x["speaker"] for x in v["te"]["voices"]]
    assert "neha" in te and "pooja_te_conversation" in te
    assert client.post("/api/voices/choose", json={"lang": "te", "speaker": "neha"}).json()["ok"]
    assert client.get("/api/voices").json()["te"]["current"] == "neha"
    agent = client.get("/api/agents").json()[0]
    assert pick_speaker("te", voice_for("te", "female", agent["voices"])) == "neha"     # calls now use it
    assert client.post("/api/voices/choose", json={"lang": "te", "speaker": "nobody"}).status_code == 400
    client.post("/api/voices/choose", json={"lang": "te", "speaker": "pooja_te_conversation"})


def test_translate_needs_text(client):
    assert client.post("/api/translate", json={"text": ""}).status_code == 400


def test_old_agent_gets_faq_block():
    from sqlalchemy import select
    from app.db import db_session
    from app.models import Agent
    from app.seed import REAL_ESTATE_AGENT, ensure_starter_agents
    new = REAL_ESTATE_AGENT["business_context"]
    old = new[:new.index("COMMON QUESTIONS")] + new[new.index("HANDLING CONCERNS"):]
    old = old.replace(new[new.index("- Already seeing other projects"):new.index("NEVER:")], "")
    with db_session() as db:
        a = db.scalars(select(Agent).where(Agent.name == REAL_ESTATE_AGENT["name"])).first()
        a.business_context = old
    ensure_starter_agents()
    with db_session() as db:
        a = db.scalars(select(Agent).where(Agent.name == REAL_ESTATE_AGENT["name"])).first()
        assert a.business_context == new


def test_transfer_without_words_still_says_something():
    from app.voice.phrases import phrase
    for l in ("en", "hi", "te", "kn", "ta"):
        assert phrase("person_callback", l) and phrase("transfer_now", l)


def test_own_voice_clone_and_use(client, monkeypatch):
    import base64
    import app.voice.tts.sarvam_tts as st
    from app.config import settings

    async def fake_create(wav, name, language, gender):
        assert language == "te-IN" and gender == "male" and wav[:4] == b"RIFF"
        return {"id": "svc-test123", "reference_text": "నమస్కారం అండి"}
    monkeypatch.setattr(st, "create_clone", fake_create)
    monkeypatch.setattr(settings, "sarvam_api_key", "k")
    wav = b"RIFF" + b"\0" * (24000 * 2 * 12)
    r = client.post("/api/voices/clone", json={"audio_b64": base64.b64encode(wav).decode(), "name": "Harsha",
                                               "gender": "male", "language": "te", "consent": False})
    assert r.status_code == 400  # no permission, no clone
    r = client.post("/api/voices/clone", json={"audio_b64": base64.b64encode(wav).decode(), "name": "Harsha",
                                               "gender": "male", "language": "te", "consent": True})
    assert r.status_code == 200 and r.json()["speaker"] == "clone:svc-test123"
    v = client.get("/api/voices").json()
    assert v["te"]["voices"][0]["speaker"] == "clone:svc-test123"
    r = client.post("/api/voices/choose", json={"speaker": "clone:svc-test123"})
    assert r.status_code == 200 and r.json()["gender"] == "male"
    v = client.get("/api/voices").json()
    assert all(v[l]["current"] == "clone:svc-test123" for l in ("te", "kn", "ta", "hi", "en"))
    from app.voice.languages import voice_for
    from app.voice.tts.sarvam_tts import pick_speaker
    assert pick_speaker("kn", voice_for("kn", "male", {"all": "clone:svc-test123"})) == "clone:svc-test123"
    client.post("/api/voices/choose", json={"speaker": "priya"})  # put the default back for other tests
