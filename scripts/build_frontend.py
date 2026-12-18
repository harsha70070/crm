"""Build static/index.html: inline CSS + JS, and embed demo data exported from the Python app.

The demo data (phrase bank, language rules, simulated customers and sample calls) comes
from the real backend: sample calls are produced by running the actual call engine, so
the in-browser demo shows genuine engine output.

Usage:  python scripts/build_frontend.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/seed.db"
os.environ["SEED_DEMO_DATA"] = "1"
for k in ("AZURE_SPEECH_KEY", "AZURE_OPENAI_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY", "SARVAM_API_KEY"):
    os.environ.pop(k, None)
os.environ["LLM_PROVIDER"] = "mock"
os.environ["TELEPHONY_PROVIDER"] = "demo"


async def build_seed() -> dict:
    from sqlalchemy import select

    from app import seed
    from app.db import db_session, init_db
    from app.models import Agent, AuditLog, Call, Campaign, CampaignLead, DNDEntry, Lead, Task

    init_db()
    seed.seed_if_empty()
    await asyncio.gather(*seed._BACKGROUND)

    def dump(rows):
        out = []
        for r in rows:
            d = {}
            for col in r.__table__.columns:
                v = getattr(r, col.name)
                if isinstance(v, (datetime, date)):
                    v = v.isoformat() + "Z"
                d[col.name] = v
            out.append(d)
        return out

    with db_session() as db:
        data = {
            "agents": dump(db.scalars(select(Agent)).all()),
            "leads": dump(db.scalars(select(Lead)).all()),
            "campaigns": dump(db.scalars(select(Campaign)).all()),
            "campaign_leads": dump(db.scalars(select(CampaignLead)).all()),
            "calls": dump(db.scalars(select(Call).order_by(Call.id.desc())).all()),
            "tasks": dump(db.scalars(select(Task)).all()),
            "dnd": dump(db.scalars(select(DNDEntry)).all()),
            "audit": dump(db.scalars(select(AuditLog).order_by(AuditLog.id.desc())).all()),
        }
    return data


def export() -> dict:
    from app.models import LEAD_STATUSES
    from app.telephony.demo import PERSONAS
    from app.voice.languages import _REQUEST_PATTERNS, LANGUAGES, OPT_OUT_PATTERNS, VOICEMAIL_PATTERNS
    from app.voice.phrases import NAME_SUFFIX, P

    langs = {k: {kk: v[kk] for kk in ("name", "native", "azure_locale", "voices", "script", "fillers", "reprompt", "goodbye")}
             for k, v in LANGUAGES.items()}
    return {
        "phrases": P, "langs": langs, "requestPatterns": _REQUEST_PATTERNS, "optOut": OPT_OUT_PATTERNS.pattern,
        "voicemail": VOICEMAIL_PATTERNS.pattern, "personas": PERSONAS, "nameSuffix": NAME_SUFFIX,
        "statuses": LEAD_STATUSES, "seed": asyncio.run(build_seed()),
    }


def main() -> None:
    src = ROOT / "static" / "src"
    html = (src / "index.html").read_text(encoding="utf-8")
    data = json.dumps(export(), ensure_ascii=False).replace("</", "<\\/")
    parts = {
        "/*__STYLES__*/": (src / "styles.css").read_text(encoding="utf-8"),
        "/*__DEMO_DATA__*/": data,
        "/*__DEMO_BACKEND__*/": (src / "demo-backend.js").read_text(encoding="utf-8"),
        "/*__APP__*/": (src / "app.js").read_text(encoding="utf-8").replace(
            "/*__EXPORT__*/", (src / "export.js").read_text(encoding="utf-8"), 1),
    }
    for k, v in parts.items():
        assert k in html, k
        html = html.replace(k, v)
    out = ROOT / "static" / "index.html"
    out.write_text(html, encoding="utf-8")
    print(f"wrote {out} ({len(html) // 1024} KB)")


if __name__ == "__main__":
    main()
