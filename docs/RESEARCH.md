# Research notes: what the leading platforms do best (December 2026)

Goal: build our own multilingual (EN/HI/TE/KN) calling agent + CRM by taking the strongest idea from each
platform, while owning the stack (Azure speech, our CRM, Indian telephony).

## Platforms reviewed

| Platform | What it does best | What we took |
|---|---|---|
| **Retell AI** | Batch calling with dynamic variables and a Sent → Picked up → Successful funnel; post-call analysis with custom typed fields; warm transfer; webhooks; automatic PII redaction | Campaign funnel, typed analysis fields, transfer tool, outbound webhook, `REDACT_PII` |
| **Vapi** | Developer platform; default tools (transfer, end call, voicemail); *Squads* (specialised assistants handing off with shared context); simulations/testing | Tool set, simulator-first testing; Squads noted as a roadmap item |
| **Bland AI** | *Conversational Pathways* (node-based flows) with *Flex mode* (skip ahead/backtrack); variable extraction between steps | "Stages" in the agent: ordered but flexible; live variable capture via `update_lead` |
| **ElevenLabs Agents** | Turn-taking model, **integrated automatic language detection & switching**, batch calls, evals | Language switching design; turn-taking via STT segmentation + barge-in |
| **Sarvam AI (Samvaad)** | Built for India: 10-11 Indian languages, code-mixed speech, 8 kHz telephony robustness, rupee pricing | Code-mixing in prompts; optional Sarvam TTS adapter; Indian-first defaults |
| **CloudTalk / JustCall** | AI agent inside a full calling + CRM stack | CRM built-in (not bolted on): pipeline, tasks, lead scoring |
| **Salesforce Agentforce Voice** | Filler audio during unavoidable latency; enterprise CRM data | `FILLER_AFTER_MS` fillers |
| **Exotel AgentStream** | Indian telephony with bidirectional Voicebot WebSocket, Mumbai media | Exotel adapter as the primary phone line |

## Key technical findings
- **Azure AI Speech** supports Telugu (te-IN), Kannada (kn-IN) and Hindi (hi-IN) for streaming STT, and
  *continuous language identification* (up to 10 candidate languages) that detects switches between sentences.
- **Amazon Polly** has Hindi and Indian English voices but no Telugu or Kannada; that ruled AWS out for speaking.
- **Azure neural TTS** has Telugu (Shruti, Mohan) and Kannada (Sapna, Gagan) voices, plus Hindi and Indian English.
- Natural-feeling replies need ~0.5-1 s; typical deployed agents land around 1-1.5 s. Streaming every stage,
  same-region hosting, small fast LLMs and fillers are the main levers.
- AI voice agents work best as fast follow-up for warm leads; cold outbound is harder (both on quality
  and on compliance).

## Sources
- Retell AI: retellai.com/features/batch-call, /features/post-call-analysis, /solutions/outbound-call-center-solutions
- Vapi docs: docs.vapi.ai (Squads, default tools, changelog Oct-Nov 2026)
- Bland AI: bland.ai/product/conversational-pathways, docs.bland.ai/tutorials/pathways
- ElevenLabs: elevenlabs.io/blog/conversational-ai-2-0, elevenlabs.io/docs/eleven-agents/overview
- Sarvam AI: sarvam.ai/products/voice-agents, docs.sarvam.ai/voice-agents/overview
- Azure: learn.microsoft.com/azure/ai-services/speech-service/language-identification; Speech pricing page
- AWS: docs.aws.amazon.com/transcribe/latest/dg/supported-languages.html; docs.aws.amazon.com/polly/latest/dg/available-voices.html
- Exotel: developer.exotel.com/docs/agentstream/stream-voicebot-applet; Pipecat Exotel guide
- TRAI: trai.gov.in press release 119/2026 and 2026 TCCCPR amendment coverage
- Industry reviews: CloudTalk, JustCall, Close, Instantly, Murf (2026 comparisons)

## Roadmap ideas
1. Squads-style hand-offs (e.g. qualifier → booking specialist agent).
2. Visual flow editor for stages (Bland-style).
3. WhatsApp follow-up after calls (send brochure / booking link).
4. Calendar integration (Google/Outlook) for real demo slots.
5. Recording storage + playback (Exotel recording URL via Passthru).
6. Automated evals: replay simulator personas against prompt changes before going live.
7. Redis event bus + Postgres for multi-instance scale.
