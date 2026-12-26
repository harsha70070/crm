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

# Real estate pre-sales agent: calls home-buyer enquiries, finds what fits, books a site visit.
# The projects below are FICTIONAL demo data: replace business_context with your real projects before real calls.
OLD_REAL_ESTATE_PREFIX = "PROJECT (fictional demo): Nest Greens"
REAL_ESTATE_AGENT = dict(
    name="Real estate: site visit booking",
    persona_name="Priya",
    company_name="Nest Homes",
    voice_gender="female",
    goal=("You are calling someone who enquired about buying property with Nest Homes. Find out which city and area they "
          "want, what kind of home or plot, and roughly what budget, then suggest the one project that fits best and book "
          "a site visit (or a video walkthrough if they are out of town). Keep it a friendly conversation, not a survey. "
          "If they are not ready, offer the brochure on WhatsApp and a callback at a time they choose."),
    business_context=(
        "COMPANY (fictional demo): Nest Homes builds homes in Bengaluru, Hyderabad and Chennai. All projects are RERA "
        "registered. Prices below are base prices; GST, registration and parking are extra. The sales manager at the "
        "site gives the exact unit, cost sheet and current offers.\n"
        "\n"
        "BENGALURU\n"
        "1. Nest Meadows, Sarjapur Road (East): 2 BHK 1,180-1,300 sq ft from Rs 95 lakh; 3 BHK 1,600-1,750 sq ft from "
        "Rs 1.35 crore. 3 acres, 5 towers, clubhouse, pool. About 25 min to Bellandur / ORR tech parks. Possession March 2028.\n"
        "2. Nest Habitat, Whitefield (East): READY TO MOVE, occupancy certificate received. 2 BHK from Rs 1.05 crore, "
        "3 BHK from Rs 1.45 crore. 10 min walk to the Whitefield metro station, near ITPL.\n"
        "3. Nest Grove, Devanahalli (North, 15 min to the airport): BIAAPA-approved PLOTS 1,200-2,400 sq ft from "
        "Rs 5,500 per sq ft (a 1,200 sq ft plot from about Rs 66 lakh), and 4 BHK villas from Rs 2.4 crore. Ready to register.\n"
        "\n"
        "HYDERABAD\n"
        "4. Nest Greens, Tellapur (West): 2 BHK 1,250-1,350 sq ft from Rs 88 lakh; 3 BHK 1,650-1,900 sq ft from "
        "Rs 1.18 crore. 6 acres, 4 towers, 70% open space, 40,000 sq ft clubhouse. 20 min to Gachibowli / Financial "
        "District. Possession December 2028.\n"
        "5. Nest Vista, Kompally (North): 2 BHK from Rs 62 lakh; 3 BHK from Rs 85 lakh. Near the Medchal highway, good "
        "schools nearby. Possession June 2027.\n"
        "6. Nest Acres, Shadnagar (South, about 35 min to the airport): DTCP-approved open PLOTS 150-300 sq yards from "
        "Rs 18,000 per sq yard (a 150 sq yard plot from about Rs 27 lakh). Ready to register.\n"
        "\n"
        "CHENNAI\n"
        "7. Nest Bay, OMR Navalur (South): 2 BHK from Rs 72 lakh; 3 BHK from Rs 98 lakh. 10 min to the Siruseri IT park. "
        "Possession December 2027.\n"
        "\n"
        "BUYERS' USE: buyers can live in, rent out or run a PG in what they buy; that's their choice. "
        "WHAT WE DON'T HAVE: no 1 BHK, commercial space, homes for rent (we only sell) or resale, and no projects in other cities (Pune, Mumbai, "
        "Mysuru, Coimbatore, Vizag and so on). For those: say so simply, note the need with update_lead, and say the team "
        "will call if something comes up. Never invent a project, area, price or offer.\n"
        "BOOKING AMOUNT: Rs 2 lakh for flats and villas, Rs 1 lakh for plots.\n"
        "HOME LOANS: approved by major banks; our loan desk checks eligibility free at the site.\n"
        "SITE VISITS: every day 10 AM to 6 PM, about 45 minutes; model flats at the apartment projects. Free pickup and "
        "drop within the same city on request. Out of town or NRI: a live video walkthrough. A WhatsApp confirmation "
        "with the sales manager's name and number follows a booking.\n"
        "COMMON QUESTIONS (one or two spoken lines each):\n"
        "- Where exactly is it? Give the area and the landmark above; offer the location pin on WhatsApp.\n"
        "- Ready to move? Only Nest Habitat, Whitefield (occupancy certificate received). Others: the possession date above.\n"
        "- RERA approved? Yes, every project is RERA registered; the number is on the brochure we send on WhatsApp.\n"
        "- What's extra on top of the price? GST, registration and parking; the sales manager gives the full cost sheet at the visit.\n"
        "- Any discount / is the price negotiable? The sales manager shares the current offers at the visit. Never promise one.\n"
        "- Can I see it without coming? Yes, a live video walkthrough on WhatsApp.\n"
        "- Pickup? Free pickup and drop within the same city, on request.\n"
        "- How did you get my number? They enquired with us (online form or ad). If they never did: apologise and end (wrong number).\n"
        "- Can I rent it out? Yes, it's their home to use as they like. Don't promise rental income.\n"
        "- Is it a good investment / will prices go up? Never promise returns; say the team can show the area's growth at the visit.\n"
        "HANDLING CONCERNS (brief, never argue):\n"
        "- Price feels high: agree it's a big decision; mention a lower-priced project in the same city if one fits, or "
        "say the sales manager shares the cost sheet and offers at the visit. Never invent a discount.\n"
        "- Worried about delays: RERA registered, possession dates as above, and they can see progress at the site. "
        "If they want to move in now, suggest Nest Habitat (ready to move).\n"
        "- Must ask spouse/family: suggest visiting together, for example on the weekend.\n"
        "- Just looking / not now: offer the brochure on WhatsApp and ask when to call back.\n"
        "- Already seeing other projects: good idea to compare; give one difference (RERA, ready-to-move option, free "
        "pickup) and invite them to see ours on the same trip.\n"
        "NEVER: promise price appreciation, rental income or returns; ask for any payment, OTP, PAN, Aadhaar or bank "
        "details on the call."
    ),
    qualification_questions=[
        "Which city and area are they looking in? (Bengaluru, Hyderabad or Chennai, then the side of the city)",
        "Flat, plot or villa? For a flat, 2 BHK or 3 BHK?",
        "Roughly what budget? (confirm the unit if it sounds off, e.g. lakhs)",
        "Living in it themselves or an investment? When do they want to buy or move in?",
        "Only if it comes up naturally: home loan, and who else decides (invite them to the visit).",
        "Which day and time suits them for a site visit? Offer two options.",
    ],
    stages=[
        "Greet as Priya from Nest Homes, confirm they enquired about a home and ask if it's a good time",
        "Find the city, area and type of home, chatting naturally",
        "Get a rough budget and timeline; pick the ONE best-fitting project and describe it in a line or two",
        "Answer questions from the facts and handle concerns briefly",
        "Book a site visit (two slot options) or a video walkthrough; otherwise WhatsApp brochure + callback time",
        "Confirm the project, day and time once, mention the WhatsApp confirmation, and close warmly",
    ],
    opening_lines={
        "en": "Hi {name}, {persona} here from {company}. You'd enquired about buying a home with us. Is now a good time to talk for a couple of minutes?",
        "hi": "नमस्ते {name} जी, मैं {persona}, {company} से बात कर रही हूँ। आपने हमारे यहाँ घर लेने के बारे में पूछा था। अभी दो मिनट बात हो सकती है?",
        "te": "నమస్తే {name} గారు, నేను {persona}, {company} నుండి మాట్లాడుతున్నాను. మీరు మా దగ్గర ఇల్లు కొనడం గురించి ఎంక్వైరీ చేశారు. ఇప్పుడు రెండు నిమిషాలు మాట్లాడొచ్చా?",
        "kn": "ನಮಸ್ಕಾರ {name} ಅವರೇ, ನಾನು {persona}, {company} ಕಡೆಯಿಂದ ಮಾತಾಡ್ತಿದ್ದೀನಿ. ನೀವು ನಮ್ಮಲ್ಲಿ ಮನೆ ತಗೊಳ್ಳೋ ಬಗ್ಗೆ ವಿಚಾರಿಸಿದ್ರಿ. ಈಗ ಎರಡು ನಿಮಿಷ ಮಾತಾಡಬಹುದಾ?",
        "ta": "வணக்கம் {name}, நான் {persona}, {company}ல இருந்து பேசுறேன். நீங்க எங்ககிட்ட வீடு வாங்குறது பத்தி விசாரிச்சிருந்தீங்க. இப்போ ஒரு ரெண்டு நிமிஷம் பேசலாமா?",
    },
    languages=["en", "hi", "te", "kn", "ta"],
    default_language="en",
    analysis_fields=[
        {"name": "city", "type": "selector", "options": ["Bengaluru", "Hyderabad", "Chennai", "Other", "Not decided"],
         "description": "City they want to buy in"},
        {"name": "preferred_location", "type": "text", "description": "Area or locality they prefer"},
        {"name": "project", "type": "selector",
         "options": ["Nest Meadows", "Nest Habitat", "Nest Grove", "Nest Greens", "Nest Vista", "Nest Acres", "Nest Bay", "None fits"],
         "description": "Project suggested or chosen"},
        {"name": "purpose", "type": "selector", "options": ["Self-use", "Investment", "Unsure"], "description": "Why they are buying"},
        {"name": "configuration", "type": "selector", "options": ["1 BHK", "2 BHK", "3 BHK", "4 BHK", "Villa", "Plot", "Other"],
         "description": "Home they want"},
        {"name": "budget", "type": "text", "description": "Budget range in rupees, e.g. 80 lakh to 1 crore"},
        {"name": "timeline", "type": "selector",
         "options": ["Immediately", "Within 3 months", "3-6 months", "6-12 months", "More than a year", "Not decided"],
         "description": "When they plan to buy"},
        {"name": "home_loan", "type": "selector", "options": ["Yes", "No", "Unsure"], "description": "Do they need a home loan"},
        {"name": "decision_makers", "type": "text", "description": "Who else decides, e.g. spouse, parents"},
        {"name": "site_visit", "type": "text", "description": "Booked site visit or video walkthrough: project, day and time, or 'not booked'"},
        {"name": "objection", "type": "text", "description": "Main concern raised, if any"},
    ],
    transfer_number="",
)

OLD_EN_OPENING = ("Hi {name}, this is {persona}, an AI assistant from {company}. You'd enquired about buying a home with "
                  "us. Is this a good time to talk for two minutes?")
_UPGRADE_FIELDS = ("goal", "business_context", "qualification_questions", "stages", "opening_lines", "analysis_fields")


def ensure_starter_agents() -> bool:
    """A brand-new database gets the real estate agent, ready to share. An existing copy that still has the old
    single-project demo facts is upgraded to the multi-city portfolio (agents the user rewrote are left alone)."""
    with db_session() as db:
        old = db.scalars(select(Agent).where(Agent.name == REAL_ESTATE_AGENT["name"])).all()
        upgraded = False
        for agent in old:
            if (agent.business_context or "").startswith(OLD_REAL_ESTATE_PREFIX):
                for f in _UPGRADE_FIELDS:
                    setattr(agent, f, REAL_ESTATE_AGENT[f])
                upgraded = True
            elif "BUYERS' USE" not in (agent.business_context or "") and "WHAT WE DON'T HAVE: no 1 BHK, commercial space, rentals or resale," in (agent.business_context or ""):
                # Small fix to the portfolio facts: "no rentals" was read as "you can't rent out what you buy".
                agent.business_context = agent.business_context.replace(
                    "WHAT WE DON'T HAVE: no 1 BHK, commercial space, rentals or resale,",
                    "BUYERS' USE: buyers can live in, rent out or run a PG in what they buy; that's their choice. "
                    "WHAT WE DON'T HAVE: no 1 BHK, commercial space, homes for rent (we only sell) or resale,")
            ctx = agent.business_context or ""
            if "COMMON QUESTIONS" not in ctx and "HANDLING CONCERNS (brief, never argue):" in ctx and "Nest Homes" in ctx:
                # Top questions and one more objection, from the calling-agent prompting checklist.
                new = REAL_ESTATE_AGENT["business_context"]
                faq = new[new.index("COMMON QUESTIONS"):new.index("HANDLING CONCERNS")]
                ctx = ctx.replace("HANDLING CONCERNS (brief, never argue):", faq + "HANDLING CONCERNS (brief, never argue):", 1)
                extra = new[new.index("- Already seeing other projects"):new.index("NEVER:")]
                agent.business_context = ctx.replace("NEVER:", extra + "NEVER:", 1) if "Already seeing" not in ctx else ctx
            if "ta" not in (agent.languages or []) and (agent.opening_lines or {}).get("en", "").startswith("Hi {name}, this is {persona}"):
                # Tamil added for the Chennai project.
                agent.languages = list(agent.languages or []) + ["ta"]
                agent.opening_lines = {**(agent.opening_lines or {}), "ta": REAL_ESTATE_AGENT["opening_lines"]["ta"]}
            if (agent.opening_lines or {}).get("en", "") == OLD_EN_OPENING:
                agent.opening_lines = dict(REAL_ESTATE_AGENT["opening_lines"])
                agent.stages = list(REAL_ESTATE_AGENT["stages"])
        if upgraded or db.scalar(select(Agent)):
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
