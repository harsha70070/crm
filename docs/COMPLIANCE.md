# Compliance (India): read before calling real customers

> Engineering guidance, **not legal advice**. Rules changed several times in 2025-2026. Confirm your
> obligations with your telecom provider (TSP) and a telecom/privacy lawyer.

## What the rules cover (summary, December 2026)

- **TRAI TCCCPR** (Telecom Commercial Communications Customer Preference Regulations, 2018) was amended in
  2025 and again in 2026. The 2026 amendments define **A2P calls** (calls placed by software without direct
  human dialling, including AI / artificial-voice calls) and require entities using them to **pre-declare**
  this to their TSP.
- Commercial calls must come from **designated headers / allotted number series**, not ordinary 10-digit
  mobile numbers. Misuse can lead to blocking and disconnection.
- Telcos now use **AI-based spam detection**; flagged senders can face outgoing-call bans (reported: 15 days
  for a first violation, up to a year's disconnection for repeat offences).
- Consumers can block categories of promotional calls (e.g. SMS "BLOCK PROMO" to 1909); **digital consent**
  frameworks are being rolled out.
- The **DPDP Act** applies to the personal data you collect on calls (purpose, consent, retention, security).

Sources: TRAI press releases and amendment notifications (trai.gov.in), and coverage by S.S. Rana & Co.,
Moneylife, Upstox and Corpseed (2026). Read the current notification text yourself.

## What this software enforces

| Guard-rail | Where |
|---|---|
| Opening line must say it's an **AI assistant** (agent can't be saved otherwise; runtime fallback too) | `compliance.opening_discloses_ai`, agent API |
| Honest answer if asked "are you a robot?", offer a human | system prompt, demo agent |
| **Consent required** per campaign (default on); consent source + timestamp stored per lead | `can_call`, Lead model |
| **Do-not-call list**: "don't call me" detected deterministically in en/hi/te/kn → number added instantly, call ends politely | `OPT_OUT_PATTERNS`, `add_to_dnd` |
| Calling window + allowed days per campaign (local time) | `in_calling_window` |
| Max attempts + retry gap | campaign settings, dialer |
| Never asks for OTP / passwords / card / Aadhaar | system prompt |
| Optional PII redaction in stored transcripts | `REDACT_PII=1` |
| Audit log (consent, opt-outs, skips, campaign actions) | Compliance page |

## What you must do

1. **Register** as a principal entity / business sender on your TSP's DLT platform as required for your
   category (promotional vs service/transactional), and use the **number series** the TSP allots.
2. **Pre-declare automated/AI calling** to your TSP.
3. **Scrub** your lists against the national preference registry (via TSP/DLT) before campaigns. The internal
   DND list here does *not* replace that.
4. Only upload leads with **documented consent** (form opt-in, existing customer relationship, etc.).
5. Choose calling hours with your TSP's guidance; the default window is 10:00–19:00, Mon–Sat.
6. Publish a **privacy notice**; set retention for recordings/transcripts; restrict dashboard access (`ADMIN_TOKEN`).
7. Have **native speakers** review the scripts; keep claims factual (only what's in *Facts the agent may share*).

## Recommended first use
Start with **warm leads** (people who filled a form or asked for a callback). Industry experience is that AI
callers perform best as a fast follow-up to expressed interest, not for cold lists.
