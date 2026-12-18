"""Offline mock "LLM": a rule-based multilingual sales-qualification agent.

It lets the full product (simulator, campaigns, CRM updates, analytics) run with no
API keys. It emits the same events a real LLM does (text + tool calls), so the call
session, tools and CRM logic are exercised exactly as in production.
"""
from __future__ import annotations

import re
from typing import AsyncIterator

from app.voice.languages import OPT_OUT_PATTERNS, VOICEMAIL_PATTERNS, detect_language_request
from app.voice.phrases import phrase
from app.voice.tools import parse_when


def _rx(*parts: str) -> re.Pattern:
    return re.compile("|".join(parts), re.I)


BUSY = _rx(r"\b(busy|later|not now|call back|driving|in a meeting|baad|abhi nahi|tarvata|taruvata|amele|nantara)\b",
           r"बाद में|अभी नहीं|बिज़ी|बिजी|తర్వాత|బిజీ|ఇప్పుడు కాదు|ನಂತರ|ಬ್ಯುಸಿ|ಆಮೇಲೆ")
NOT_INTERESTED = _rx(r"not interested|no thanks|no need|don'?t need|interest nahi|nahi chahiye|avasaram ledu|vaddu|"
                     r"beda|agatya illa", r"नहीं चाहिए|ज़रूरत नहीं|जरूरत नहीं|इंटरेस्ट नहीं|అవసరం లేదు|వద్దు|"
                     r"ఆసక్తి లేదు|ಬೇಡ|ಅಗತ್ಯವಿಲ್ಲ|ಆಸಕ್ತಿ ಇಲ್ಲ")
HUMAN = _rx(r"\b(human|real person|someone from|talk to (a )?(person|someone|manager)|manager|executive|insaan)\b",
            r"इंसान|किसी व्यक्ति|मैनेजर|మనిషి|మేనేజర్|ವ್ಯಕ್ತಿ|ಮ್ಯಾನೇಜರ್")
IS_AI = _rx(r"\b(robot|bot|machine|are you (an? )?ai|are you human|are you real|recorded)\b",
            r"रोबोट|मशीन|రోబో|ರೋಬೋ")
PRICE = _rx(r"\b(price|pricing|cost|how much|charges?|fees?|kitna|kitne|entha|eshtu|rate)\b",
            r"कितना|कितने|कीमत|दाम|ఎంత|ధర|ಎಷ್ಟು|ಬೆಲೆ")
NAME = _rx(r"(?:my name is|mera naam|naa peru|nanna hesaru)\s+([A-Za-z][A-Za-z]+)",
           r"(?:मेरा नाम|నా పేరు|ನನ್ನ ಹೆಸರು)\s+(\S+)")
CITIES = ["Hyderabad", "Bengaluru", "Bangalore", "Mysuru", "Mysore", "Vijayawada", "Visakhapatnam", "Vizag",
          "Warangal", "Guntur", "Tirupati", "Hubli", "Hubballi", "Mangaluru", "Mangalore", "Chennai", "Mumbai",
          "Delhi", "Pune", "Kolkata", "Belagavi", "Nellore", "Karimnagar"]
NATIVE_CITIES = {"హైదరాబాద్": "Hyderabad", "బెంగళూరు": "Bengaluru", "విజయవాడ": "Vijayawada", "విశాఖపట్నం": "Visakhapatnam",
                 "వరంగల్": "Warangal", "గుంటూరు": "Guntur", "తిరుపతి": "Tirupati", "ಬೆಂಗಳೂರು": "Bengaluru",
                 "ಮೈಸೂರು": "Mysuru", "ಹುಬ್ಬಳ್ಳಿ": "Hubballi", "ಮಂಗಳೂರು": "Mangaluru", "ಬೆಳಗಾವಿ": "Belagavi",
                 "हैदराबाद": "Hyderabad", "मुंबई": "Mumbai", "दिल्ली": "Delhi", "पुणे": "Pune", "बेंगलुरु": "Bengaluru"}
MONEY = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(k|thousand|hazaar|hazar|हज़ार|हजार|వేలు|వేల|ಸಾವಿರ|lakh|lac|लाख|లక్ష|ಲಕ್ಷ)?",
                   re.I)

QUESTION_ORDER = ["business_type", "city", "need", "budget", "timeline"]
QUESTION_PHRASE = {"business_type": "ask_business", "city": "ask_city", "need": "ask_need",
                   "budget": "ask_budget", "timeline": "ask_timeline"}


def _money(text: str) -> str | None:
    m = MONEY.search(text)
    if not m:
        return None
    try:
        n = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    unit = (m.group(2) or "").lower()
    if unit in ("k", "thousand", "hazaar", "hazar", "हज़ार", "हजार", "వేలు", "వేల", "ಸಾವಿರ"):
        n *= 1000
    elif unit in ("lakh", "lac", "लाख", "లక్ష", "ಲಕ್ಷ"):
        n *= 100000
    if n < 100:
        return None
    return f"₹{int(n):,}/month"


def _only_language_request(text: str) -> bool:
    """True if the utterance is just 'speak Telugu please' with no real answer in it."""
    lang = detect_language_request(text)
    if not lang:
        return False
    from app.voice.languages import _REQUEST_RE

    rest = _REQUEST_RE[lang].sub(" ", text)
    words = [w for w in re.findall(r"\w+", rest) if w.lower() not in
             ("please", "plz", "baat", "karein", "kariye", "karo", "can", "you", "we", "matladandi", "cheppandi")]
    return len(words) < 2


def _clean_business(text: str) -> str:
    t = re.sub(r"^\s*(i|we)\s+(run|have|own|sell|install|manage|do)\s+(a|an|the)?\s*", "", text.strip(), flags=re.I)
    t = t.strip(" .!।")
    return (t[:1].upper() + t[1:])[:80] if t else text.strip()[:80]


def _city(text: str) -> str:
    for c in CITIES:
        if c.lower() in text.lower():
            return {"Bangalore": "Bengaluru", "Mysore": "Mysuru", "Vizag": "Visakhapatnam", "Hubli": "Hubballi",
                    "Mangalore": "Mangaluru"}.get(c, c)
    for native, c in NATIVE_CITIES.items():
        if native in text:
            return c
    return text.strip()[:60]


def _need(text: str) -> str:
    t = text.lower()
    if re.search(r"more customer|new customer|leads|grahak|zyada|kotha|కొత్త|ಹೊಸ|ज़्यादा|ज्यादा|ग्राहक", t):
        return "Get more customers / leads"
    if re.search(r"manag|existing|sambhal|unna|ఉన్న|ಇರುವ|संभाल|मौजूदा|track", t):
        return "Manage existing customers"
    return text.strip()[:120]


class MockLLM:
    name = "mock"

    async def stream(self, system: str, messages: list[dict], tools: list[dict],
                     context: dict | None = None) -> AsyncIterator[dict]:
        ctx = context or {}
        state = ctx.setdefault("mock_state", {"stage": "greeting", "asked": None, "collected": {}, "n": 0})
        lang = ctx.get("language", "en")
        company = ctx.get("company", "our company")

        if not messages or messages[-1]["role"] != "user":
            return  # after tool results: nothing more to say (text was already spoken)
        text = messages[-1].get("content", "").split("\n[")[0]  # drop system notes added by the session
        state["n"] += 1
        calls: list[dict] = []

        def tool(tool_name: str, **args) -> None:
            calls.append({"type": "tool_call", "id": f"mock_{state['n']}_{len(calls)}", "name": tool_name,
                          "arguments": args})

        def say(key: str, **kw) -> str:
            return phrase(key, lang, company=company, **kw)

        # Name can be mentioned at any time
        m = NAME.search(text)
        if m and "name" not in state["collected"]:
            state["collected"]["name"] = m.group(1)
            tool("update_lead", name=m.group(1))

        reply: str | None = None
        if VOICEMAIL_PATTERNS.search(text) and state["n"] == 1:
            reply = phrase("voicemail", lang, persona=ctx.get("persona", "Priya"), company=company)
            tool("end_call", outcome="voicemail", reason="voicemail/carrier message detected")
        elif OPT_OUT_PATTERNS.search(text):
            reply = say("opt_out")
            tool("mark_do_not_call", reason="customer asked not to be called")
            tool("end_call", outcome="dnd_request")
        elif HUMAN.search(text):
            reply = say("transfer")
            tool("update_lead", interest_level="high", notes="Asked to speak with a person")
            tool("transfer_call", reason="customer requested a human")
        elif IS_AI.search(text):
            reply = say("is_ai")
        elif state["stage"] in ("await_callback_time", "await_demo_time"):
            when = parse_when(text)
            when_text = text.strip()[:60]
            kind = "demo" if state["stage"] == "await_demo_time" else "callback"
            if when or re.search(r"\d", text):
                label = when.strftime("%a %d %b, %I:%M %p") if when else when_text
                tool("schedule_callback", type=kind, when_text=when_text,
                     when_iso=when.isoformat() if when else None)
                if kind == "demo":
                    tool("update_lead", interest_level="high")
                    reply = say("confirm_demo", when=label)
                    tool("end_call", outcome="qualified", reason="demo booked")
                else:
                    reply = say("confirm_callback", when=label)
                    tool("end_call", outcome="callback", reason="callback requested")
                state["stage"] = "done"
            else:
                reply = say("ask_demo_time" if kind == "demo" else "ask_callback_time")
        elif state["stage"] == "greeting":
            if NOT_INTERESTED.search(text):
                reply = say("not_interested")
                tool("end_call", outcome="not_interested")
                state["stage"] = "done"
            elif BUSY.search(text):
                reply = say("ask_callback_time")
                state["stage"] = "await_callback_time"
            else:
                state["stage"] = "qualifying"
                reply = self._next_question(state, lang, company)
        elif state["stage"] == "qualifying":
            if NOT_INTERESTED.search(text) and state["asked"] != "need":
                reply = say("not_interested")
                tool("update_lead", interest_level="low")
                tool("end_call", outcome="not_interested")
                state["stage"] = "done"
            elif _only_language_request(text) and state.get("asked"):
                # customer only asked to switch language: repeat the same question in the new language
                reply = phrase(QUESTION_PHRASE[state["asked"]], lang, company=company)
            else:
                prefix = ""
                if PRICE.search(text):
                    prefix = say("price") + " "
                else:
                    self._store_answer(state, text, tool)
                reply = prefix + self._next_question(state, lang, company)
        elif state["stage"] == "proposed":
            if NOT_INTERESTED.search(text) or re.search(r"\b(no|nahi|ledu|illa)\b|नहीं|లేదు|ಇಲ್ಲ", text, re.I):
                reply = say("ask_callback_time")
                tool("update_lead", interest_level="medium")
                state["stage"] = "await_callback_time"
            else:
                when = parse_when(text)
                if when:
                    state["stage"] = "await_demo_time"
                    async for ev in self.stream(system, messages, tools, context):
                        yield ev
                    return
                reply = say("ask_demo_time")
                state["stage"] = "await_demo_time"
        else:
            reply = say("ack")

        if reply:
            # stream word-by-word like a real model
            for i, word in enumerate(reply.split(" ")):
                yield {"type": "text", "text": (" " if i else "") + word}
        for c in calls:
            yield c

    def _store_answer(self, state: dict, text: str, tool) -> None:
        key = state.get("asked")
        if not key:
            return
        col = state["collected"]
        if key == "business_type":
            col[key] = _clean_business(text)
            tool("update_lead", business_type=col[key])
        elif key == "city":
            col[key] = _city(text)
            tool("update_lead", city=col[key])
        elif key == "need":
            col[key] = _need(text)
            tool("update_lead", need=col[key], interest_level="medium")
        elif key == "budget":
            col[key] = _money(text) or text.strip()[:60]
            tool("update_lead", budget=col[key])
        elif key == "timeline":
            col[key] = text.strip()[:60]
            tool("update_lead", timeline=col[key], interest_level="high")

    def _next_question(self, state: dict, lang: str, company: str) -> str:
        for key in QUESTION_ORDER:
            if key not in state["collected"]:
                state["asked"] = key
                return phrase(QUESTION_PHRASE[key], lang, company=company)
        state["asked"] = None
        state["stage"] = "proposed"
        return phrase("propose_demo", lang, company=company)

    async def complete_json(self, system: str, prompt: str, context: dict | None = None) -> dict:
        return {}  # analysis falls back to heuristics (see analysis.py)
