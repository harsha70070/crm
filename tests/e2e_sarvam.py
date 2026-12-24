"""End-to-end voice test of the Sarvam path, with no real Sarvam account.

Starts tests/fake_sarvam.py and the app (configured with SARVAM_API_KEY and SARVAM_BASE_URL pointing at
the fake), then places a browser voice call over /ws/browser-call exactly as the web page does:
16 kHz PCM up, agent audio and events down. Checks that the agent listened (STT), spoke (TTS), thought
(LLM with tools), switched to Telugu, hung up, and that the call report has a conclusion.

Run: python tests/e2e_sarvam.py
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parent.parent
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"  # local servers only
FAKE, APP = 8731, 8732


def start(cmd, env):
    return subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def wait_up(url, proc, secs=30):
    for _ in range(secs * 10):
        try:
            if httpx.get(url, timeout=1).status_code < 500:
                return
        except Exception:
            pass
        if proc.poll() is not None:
            raise SystemExit(proc.stdout.read())
        time.sleep(0.1)
    raise SystemExit(f"{url} did not start")


async def call(path: str = "/ws/browser-call?agent_id=1") -> dict:
    events, audio_bytes = [], 0
    async with websockets.connect(f"ws://127.0.0.1:{APP}{path}") as ws:
        frame = b"\x00\x00" * 1600  # 100 ms of 16 kHz silence; the fake STT "hears" its script
        deadline = time.time() + 60
        done = False

        async def reader():
            nonlocal audio_bytes, done
            async for m in ws:
                if isinstance(m, bytes):
                    audio_bytes += len(m)
                    continue
                ev = json.loads(m)
                events.append(ev)
                if ev.get("type") in ("hangup", "call_ended", "error"):
                    done = True
                    return

        rt = asyncio.create_task(reader())
        while not done and time.time() < deadline:
            await ws.send(frame)
            await asyncio.sleep(0.05)  # 2x real time
        await asyncio.wait_for(rt, timeout=10)
    return {"events": events, "audio_bytes": audio_bytes}


def main() -> int:
    tmp = tempfile.mkdtemp()
    base_env = {**os.environ, "PYTHONPATH": str(ROOT), "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}
    fake = start([sys.executable, "-m", "uvicorn", "tests.fake_sarvam:app", "--port", str(FAKE), "--log-level", "warning"], base_env)
    env = {**base_env, "DATABASE_URL": f"sqlite:///{tmp}/e2e.db", "SEED_DEMO_DATA": "1", "TELEPHONY_PROVIDER": "demo",
           "SARVAM_API_KEY": "test-key", "SARVAM_BASE_URL": f"http://127.0.0.1:{FAKE}", "ADMIN_TOKEN": "",
           "AZURE_SPEECH_KEY": "", "AZURE_OPENAI_KEY": "", "ANTHROPIC_API_KEY": "", "OPENAI_API_KEY": "",
           "LLM_PROVIDER": "auto", "TTS_PROVIDER": "auto", "STT_PROVIDER": "auto", "FILLER_AFTER_MS": "5000"}
    app = start([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(APP), "--log-level", "warning"], env)
    ok = False
    try:
        wait_up(f"http://127.0.0.1:{FAKE}/seen", fake)
        wait_up(f"http://127.0.0.1:{APP}/api/health", app)
        health = httpx.get(f"http://127.0.0.1:{APP}/api/health").json()
        print("providers:", health["providers"], "voice_ready:", health["voice_ready"])
        diag = httpx.get(f"http://127.0.0.1:{APP}/api/diagnostics", timeout=60).json()
        r = asyncio.run(call())
        call_id = next(e["call_id"] for e in r["events"] if e.get("type") == "call_started")
        for _ in range(50):  # wait for the post-call analysis
            detail = httpx.get(f"http://127.0.0.1:{APP}/api/calls/{call_id}").json()
            if detail.get("summary"):
                break
            time.sleep(0.2)
        seen = httpx.get(f"http://127.0.0.1:{FAKE}/seen").json()

        ok = True
        said = [e for e in r["events"] if e.get("type") == "transcript"]
        checks = {
            "Check connections: brain, voice and listening all working": all(diag[k]["ok"] for k in ("llm", "tts", "stt")),
            "health reports sarvam for stt, tts and llm": health["providers"]["stt"] == "sarvam" and health["providers"]["tts"] == "sarvam"
            and health["providers"]["llm"] == "sarvam" and health["voice_ready"],
            "STT asked for auto language at 16 kHz": (seen["stt_query"] or {}).get("language_code") == "auto"
            and (seen["stt_query"] or {}).get("sample_rate") == "16000",
            "agent audio streamed to the caller": r["audio_bytes"] > 16000,
            "TTS requested at 16 kHz with a native voice per language": bool(seen["tts"]) and all(
                t["speech_sample_rate"] == 16000 and (t["speaker"] in {v for g in __import__("app.voice.tts.sarvam_tts", fromlist=["NATIVE_VOICES"]).NATIVE_VOICES.values() for v in g.values()}
                     | {sp for items in __import__("app.voice.tts.sarvam_tts", fromlist=["CANDIDATES"]).CANDIDATES.values() for sp, _, _ in items}
                     or t["speaker"] == "priya")
                and t["model"] in ("bulbul:v4-flash", "bulbul:v3") for t in seen["tts"]),
            "TTS switched to Telugu voice language": any(t["language_code"] == "te-IN" for t in seen["tts"]),
            "LLM called with tools and the Sarvam model": any(l["tools"] > 0 and l["model"] == "sarvam-105b-conversations" and l["stream"] for l in seen["llm"]),
            "customer's Telugu heard": any("తెలుగు" in (e.get("text") or "") for e in said),
            "page told the call ended (hangup event)": any(e.get("type") == "hangup" for e in r["events"]),
            "agent hung up by itself (end_call tool)": detail.get("end_reason") not in ("", None, "tester_hung_up", "max_duration"),
            "call has Telugu in its languages": "te" in (detail.get("languages_used") or []),
            "conclusion written": bool(detail.get("summary")) and detail.get("outcome") == "qualified",
        }
        # 2) the shareable "talk to our AI" link: a stranger calls from their browser, no CRM access
        share = httpx.get(f"http://127.0.0.1:{APP}/api/agents/1/share").json()
        token = share["path"].rsplit("/", 1)[1]
        page = httpx.get(f"http://127.0.0.1:{APP}{share['path']}")
        bad = httpx.get(f"http://127.0.0.1:{APP}/talk/1-forged")
        info = httpx.get(f"http://127.0.0.1:{APP}/api/public/talk/{token}").json()
        pub = asyncio.run(call(f"/ws/public-call?t={token}&name=Ravi%20Tester&phone=9876500001&callback=1"))
        pub_id = None
        for _ in range(50):
            calls = httpx.get(f"http://127.0.0.1:{APP}/api/calls?limit=50").json()
            mine = [c for c in calls if c.get("direction") == "web"]
            if mine and mine[0].get("summary"):
                pub_id = mine[0]["id"]
                break
            time.sleep(0.2)
        results = httpx.get(f"http://127.0.0.1:{APP}/api/analytics/results").json()
        in_results = [i for b in results["buckets"].values() for i in b["items"] if i["phone"] == "+919876500001"]
        leads = httpx.get(f"http://127.0.0.1:{APP}/api/leads").json()
        lead = next((l for l in leads if l["phone"] == "+919876500001"), {})
        checks.update({
            "share link page opens, forged link refused": page.status_code == 200 and "Start voice call" in page.text and bad.status_code == 404,
            "public info shows persona, not CRM data": set(info) == {"persona", "company", "languages", "voice_ready"},
            "visitor had the conversation (audio + Telugu)": pub["audio_bytes"] > 16000 and any("తెలుగు" in (e.get("text") or "") for e in pub["events"]),
            "visitor never sees CRM tool events": not any(e.get("type") in ("tool", "lead_update", "latency") for e in pub["events"]),
            "visitor saved as a lead with callback consent": lead.get("name") == "Ravi Tester" and lead.get("consent") is True and lead.get("source") == "web call link",
            "web call appears in Call results": pub_id is not None and bool(in_results),
        })
        for k, v in checks.items():
            print(("PASS " if v else "FAIL ") + k)
            ok &= v
        if not ok:
            print(json.dumps({"events": r["events"][-12:], "seen": seen, "call": {k: detail.get(k) for k in ("status", "outcome", "end_reason", "languages_used", "summary")}}, ensure_ascii=False, indent=1)[:4000])
    except Exception as e:
        print("ERROR:", repr(e))
    finally:
        for p in (app, fake):
            p.terminate()
        for p in (app, fake):
            try:
                p.wait(5)
            except Exception:
                p.kill()
        if not ok:
            open("/tmp/e2e_app.log", "w").write(app.stdout.read()); print("--- app log in /tmp/e2e_app.log ---")
            print("--- fake log ---\n" + fake.stdout.read()[-1500:])
    print("ALL PASS" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
