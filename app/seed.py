"""Demo data: one 4-language agent, fictional leads, and real engine-generated sample calls."""
from __future__ import annotations

import asyncio
import random
from datetime import timedelta

from sqlalchemy import select

from app.db import db_session
from app.models import Agent, Call, Campaign, CampaignLead, Lead, utcnow

DEMO_AGENT = dict(
    name="Sales Qualifier (EN/HI/TE/KN)",
    persona_name="Priya",
    company_name="NestWeb Demo Co.",
    voice_gender="female",
    goal="Find out if the business owner needs help getting more customers, qualify them "
         "(business, city, need, budget, timeline) and book a free 15-minute demo with a specialist.",
    business_context=(
        "NestWeb Demo Co. (fictional) offers a WhatsApp + Google listing marketing package for small businesses.\n"
        "- Starter plan: Rs 4,999/month. Growth plan: Rs 9,999/month. No setup fee.\n"
        "- Results usually visible in 3-4 weeks. Cancel any month.\n"
        "- Works for shops, clinics, restaurants, salons, coaching centres.\n"
        "- A specialist does a free 15-minute demo on video call or phone."
    ),
    qualification_questions=[
        "What kind of business do they run?", "Which city?", "Main need: more customers or managing existing ones?",
        "Rough monthly budget?", "How soon do they want to start?", "Are they the decision maker?",
    ],
    stages=["Greet, disclose AI, ask if it's a good time", "Discover the business and need",
            "Qualify budget, timeline and decision maker", "Handle questions/objections briefly",
            "Book demo or callback", "Thank and close"],
    languages=["en", "hi", "te", "kn"],
    default_language="en",
    analysis_fields=[
        {"name": "business_type", "type": "text", "description": "Type of business"},
        {"name": "monthly_budget_inr", "type": "number", "description": "Monthly budget in rupees"},
        {"name": "decision_maker", "type": "boolean", "description": "Is the person the decision maker?"},
        {"name": "product_interest", "type": "selector", "options": ["Starter", "Growth", "Unsure"],
         "description": "Which plan fits"},
        {"name": "objection", "type": "text", "description": "Main objection raised, if any"},
    ],
    transfer_number="",
)

# Real estate pre-sales agent: calls home-buyer enquiries, qualifies one question at a time, books a site visit.
# The project below is FICTIONAL demo data: replace business_context with your real project's facts before real calls.
REAL_ESTATE_AGENT = dict(
    name="Real estate: site visit booking",
    persona_name="Priya",
    company_name="Nest Homes",
    voice_gender="female",
    goal=("You are calling someone who enquired about buying a home. Understand what they want, qualify them one question "
          "at a time (purpose, BHK, location, budget, timeline, home loan, who decides), answer their questions from the "
          "project facts, and book a site visit (or a video walkthrough if they are out of town). If they are not ready, "
          "offer the brochure on WhatsApp and a callback at a time they choose."),
    business_context=(
        "PROJECT (fictional demo): Nest Greens by Nest Homes, Tellapur, Hyderabad. Gated community on 6 acres, 4 towers of "
        "G+20 floors, about 600 flats, 70% open space. RERA registered; possession as per RERA: December 2028.\n"
        "HOMES: 2 BHK 1,250-1,350 sq ft from Rs 88 lakh. 3 BHK 1,650-1,900 sq ft from Rs 1.18 crore. These are base prices; "
        "GST, registration and car parking are extra. Exact unit, floor, facing and a full cost sheet come from the sales "
        "manager at the site visit. Booking amount: Rs 2 lakh.\n"
        "ONLY apartments (2 BHK and 3 BHK flats). No plots, villas, 1 BHK, commercial space or rentals in this project.\n"
        "LOCATION: 10 minutes to the Outer Ring Road, about 20 minutes to Gachibowli and the Financial District. Schools, "
        "hospitals and supermarkets within 3 km.\n"
        "AMENITIES: 40,000 sq ft clubhouse, swimming pool, gym, kids' play area, jogging track, EV charging, 24x7 security.\n"
        "HOME LOANS: approved by major banks; our loan desk checks eligibility for free at the site visit.\n"
        "SITE VISITS: every day 10 AM to 6 PM, about 45 minutes, a model flat is ready to see. Free pickup and drop "
        "within Hyderabad on request. For buyers outside Hyderabad or NRIs: a live video walkthrough.\n"
        "HANDLING CONCERNS (be brief, never argue):\n"
        "- Price feels high: acknowledge it, say the sales manager shares the exact cost sheet and any current offers at the "
        "visit, and that seeing the space helps compare. Never offer or invent a discount.\n"
        "- Worried about delays: the project is RERA registered with possession in December 2028, and they can see the "
        "construction progress at the site.\n"
        "- Must ask spouse/family: suggest visiting together, for example on the weekend.\n"
        "- Just looking / not now: offer the brochure on WhatsApp and ask when to call back.\n"
        "- Wants rent or resale, or another city: say this is a new project for purchase, note their need, and say the team "
        "will get back if something fits.\n"
        "NEVER: promise price appreciation, rental income or returns; quote prices or availability not listed above; ask "
        "for any payment, OTP, PAN, Aadhaar or bank details on the call."
    ),
    qualification_questions=[
        "Are they buying to live in (self-use) or as an investment?",
        "Which home: 2 BHK or 3 BHK (or something else)?",
        "Is the Tellapur / Gachibowli side fine, or do they prefer another area?",
        "What budget range are they comfortable with (all-in)?",
        "When are they planning to buy or move in?",
        "Will they need a home loan?",
        "Who else will decide with them (spouse, parents)? Invite them to the visit.",
        "Which day and time suits them for a site visit? Offer two options, e.g. Saturday 11 AM or Sunday 4 PM.",
    ],
    stages=[
        "Greet, say you are an AI assistant, confirm they enquired about a home and ask if it's a good time",
        "Understand their need: self-use or investment, BHK, preferred area",
        "Qualify: budget, timeline, home loan, who decides",
        "Answer questions from the project facts and handle concerns briefly",
        "Book a site visit (two slot options) or a video walkthrough; otherwise WhatsApp brochure + callback time",
        "Confirm the booked day and time, say they will get a WhatsApp confirmation, thank them and close",
    ],
    opening_lines={
        "en": "Hello {name}, this is {persona}, an AI assistant from {company}. You had enquired about homes at our Nest Greens project in Tellapur, Hyderabad. Is this a good time to talk for two minutes?",
        "hi": "नमस्ते {name} जी, मैं {persona}, {company} की AI असिस्टेंट बोल रही हूँ। आपने हैदराबाद के तेल्लापुर में हमारे Nest Greens प्रोजेक्ट के बारे में पूछा था। क्या अभी दो मिनट बात हो सकती है?",
        "te": "నమస్తే {name} గారు, నేను {persona}, {company} నుండి AI అసిస్టెంట్‌ని. హైదరాబాద్ తెల్లాపూర్ లోని మా Nest Greens ప్రాజెక్ట్ గురించి మీరు ఎంక్వైరీ చేశారు. ఇప్పుడు రెండు నిమిషాలు మాట్లాడవచ్చా?",
        "kn": "ನಮಸ್ಕಾರ {name} ಅವರೇ, ನಾನು {persona}, {company} ಕಡೆಯಿಂದ AI ಅಸಿಸ್ಟೆಂಟ್. ಹೈದರಾಬಾದ್ ತೆಲ್ಲಾಪುರದಲ್ಲಿರುವ ನಮ್ಮ Nest Greens ಪ್ರಾಜೆಕ್ಟ್ ಬಗ್ಗೆ ನೀವು ವಿಚಾರಿಸಿದ್ದೀರಿ. ಈಗ ಎರಡು ನಿಮಿಷ ಮಾತನಾಡಬಹುದೇ?",
    },
    languages=["en", "hi", "te", "kn"],
    default_language="en",
    analysis_fields=[
        {"name": "purpose", "type": "selector", "options": ["Self-use", "Investment", "Unsure"], "description": "Why they are buying"},
        {"name": "configuration", "type": "selector", "options": ["1 BHK", "2 BHK", "3 BHK", "4 BHK", "Villa", "Plot", "Other"],
         "description": "Home they want"},
        {"name": "preferred_location", "type": "text", "description": "Area or locality they prefer"},
        {"name": "budget", "type": "text", "description": "Budget range in rupees, e.g. 80 lakh to 1 crore"},
        {"name": "timeline", "type": "selector",
         "options": ["Immediately", "Within 3 months", "3-6 months", "6-12 months", "More than a year", "Not decided"],
         "description": "When they plan to buy"},
        {"name": "home_loan", "type": "selector", "options": ["Yes", "No", "Unsure"], "description": "Do they need a home loan"},
        {"name": "decision_makers", "type": "text", "description": "Who else decides, e.g. spouse, parents"},
        {"name": "site_visit", "type": "text", "description": "Booked site visit or video walkthrough day and time, or 'not booked'"},
        {"name": "objection", "type": "text", "description": "Main concern raised, if any"},
    ],
    transfer_number="",
)


def ensure_starter_agents() -> bool:
    """A brand-new database (e.g. a fresh cloud deploy without demo data) gets the real estate agent, ready to share."""
    with db_session() as db:
        if db.scalar(select(Agent)):
            return False
        db.add(Agent(**REAL_ESTATE_AGENT))
        return True


FIRST = ["Ravi", "Lakshmi", "Suresh", "Kavya", "Arjun", "Meena", "Prakash", "Divya", "Naveen", "Anjali", "Venkat",
         "Pooja", "Kiran", "Sowmya", "Rahul", "Shilpa", "Manjunath", "Harika", "Imran", "Deepa"]
LAST = ["Reddy", "Rao", "Kumar", "Gowda", "Sharma", "Naidu", "Shetty", "Varma", "Patil", "Iyer"]
CITIES = ["Hyderabad", "Bengaluru", "Vijayawada", "Mysuru", "Warangal", "Hubballi", "Visakhapatnam", "Pune"]
_BACKGROUND: list = []  # keep task references alive
LANGS = ["te", "kn", "hi", "en", "", "te", "kn", "hi"]


def seed_if_empty() -> bool:
    with db_session() as db:
        if db.scalar(select(Agent)):
            return False
        agent = Agent(**DEMO_AGENT)
        db.add(agent)
        db.add(Agent(**REAL_ESTATE_AGENT))
        db.flush()
        rnd = random.Random(7)
        leads = []
        for i in range(20):
            name = f"{FIRST[i]} {rnd.choice(LAST)}"
            lead = Lead(name=name, phone=f"+9190000000{i:02d}", city=rnd.choice(CITIES),
                        preferred_language=LANGS[i % len(LANGS)], source=rnd.choice(["website form", "Facebook ad",
                                                                                     "referral", "csv import"]),
                        consent=i not in (17, 19), consent_source="web form opt-in" if i not in (17, 19) else "",
                        consent_at=utcnow() if i not in (17, 19) else None, tags=["demo"])
            db.add(lead)
            leads.append(lead)
        db.flush()
        camp_done = Campaign(name="November warm leads", agent_id=agent.id, status="completed",
                             window_start="10:00", window_end="19:00", max_concurrent=3,
                             started_at=utcnow() - timedelta(days=6))
        camp_new = Campaign(name="December follow-ups (demo, click Start)", agent_id=agent.id, status="draft",
                            window_start="00:00", window_end="23:59", days=[0, 1, 2, 3, 4, 5, 6], max_concurrent=3,
                            variables={"offer": "December: first month 20% off"})
        db.add_all([camp_done, camp_new])
        db.flush()
        for lead in leads[:10]:
            db.add(CampaignLead(campaign_id=camp_done.id, lead_id=lead.id, state="done", attempts=1))
        for lead in leads[10:]:
            db.add(CampaignLead(campaign_id=camp_new.id, lead_id=lead.id))
        ids = [(l.id, camp_done.id, agent.id) for l in leads[:10]]
    _BACKGROUND.append(asyncio.get_running_loop().create_task(_generate_sample_calls(ids)))
    return True


async def _generate_sample_calls(ids: list[tuple[int, int, int]]) -> None:
    """Run the real engine against simulated customers (fast mode) to create realistic history."""
    from app.telephony.base import create_call
    from app.telephony.demo import PERSONAS, DemoProvider

    provider = DemoProvider(realtime=False, no_answer_rate=0)
    personas = {p["id"]: p for p in PERSONAS}
    order = ["telugu_switch", "kannada", "hindi_busy", "english_to_hindi", "robot_question", "not_interested",
             "voicemail", "telugu_native", "opt_out", "kannada_maybe"]
    for (lead_id, camp_id, agent_id), pid in zip(ids, order):
        with db_session() as db:  # align the lead's preferred language with the scripted customer
            db.get(Lead, lead_id).preferred_language = personas[pid].get("lead_lang", "")
        call_id = create_call(lead_id, agent_id, camp_id, channel="demo", provider="demo")
        await provider._run(call_id, personas[pid])
        for _ in range(200):  # wait for the call to finish
            await asyncio.sleep(0.05)
            with db_session() as db:
                c = db.get(Call, call_id)
                if c.outcome:
                    break
    # spread history over the last week so charts look like real usage
    rnd = random.Random(3)
    with db_session() as db:
        for c in db.scalars(select(Call).where(Call.campaign_id == ids[0][1])).all():
            shift = timedelta(days=rnd.randint(1, 6), hours=rnd.randint(0, 5))
            c.started_at -= shift
            if c.answered_at:
                c.answered_at -= shift
            if c.ended_at:
                c.ended_at -= shift
            c.duration_s = max(c.duration_s, rnd.randint(45, 160)) if c.outcome not in ("voicemail",) else 12
            c.cost_estimate_inr = round(c.duration_s / 60 * 2.5, 2)
