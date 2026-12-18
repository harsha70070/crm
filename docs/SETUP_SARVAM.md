# Set up Sarvam AI (one key for voice + AI brain)

Sarvam AI is an Indian company that builds speech and language models for Indian languages.
One Sarvam API key gives the app everything it needs to hold a voice conversation:

| Job | Sarvam model | What it does here |
|---|---|---|
| Listening (speech to text) | Saaras, realtime WebSocket | Hears the caller with `language_code=auto`, tags each sentence with its language, so the agent follows a switch from English to Telugu, Kannada or Hindi |
| Speaking (text to speech) | Bulbul (v3 by default) | Speaks English, Hindi, Telugu and Kannada at the call's sample rate (8 kHz phone / 16 kHz browser) |
| AI brain (LLM) | Sarvam-105B | Holds the conversation and calls the CRM tools (save details, book callback, end call). Used only when no Anthropic / OpenAI / Azure OpenAI key is set |

## 1. Get a key (about 5 minutes, no card)

1. Go to https://dashboard.sarvam.ai and create a free account.
2. Open **API keys** and create a key. Copy it.
3. New accounts get free starter credits. Check the dashboard for the current amount and prices.

## 2. Add it to the app

In the project folder, copy `.env.example` to `.env` and set:

```
SARVAM_API_KEY=sk_...your key...
```

Nothing else is required. Restart the server. On startup the log shows
`Providers: STT=sarvam TTS=sarvam LLM=sarvam`, and **Go live → Connected now** shows Sarvam.

## 3. Test it end to end with your own voice

1. Open http://localhost:8000 on the same computer (the browser only allows the microphone on
   `localhost` or HTTPS).
2. **Test the agent → Voice test.** Allow the microphone.
3. Answer in English, then say *"Telugu lo matladandi"* or just start speaking Telugu / Kannada / Hindi.
   The agent switches language and keeps going.
4. When the call ends, open **Call results** or the call itself to see the conversation and the AI conclusion.

## 4. Let other people test it from their phones (share link)

**AI agents → Share link** (or **Test the agent → Share a test link**) gives a private link like
`https://your-address/talk/1-rfM4nDyf...`. Anyone who opens it can talk to the agent by voice in
their browser: no phone line, no login, no access to the CRM. They enter a name and mobile number,
become a lead (with call-back consent if they tick the box), and the call lands in **Call results**
with the conversation and the AI conclusion.

Your laptop needs a public https address for this. The quickest free option is a Cloudflare quick tunnel:

```
cloudflared tunnel --url http://localhost:8000     # prints https://<random>.trycloudflare.com
```

Set `ADMIN_TOKEN` in `.env` first, because the tunnel also exposes the dashboard (which then asks for the
token). The share link doesn't need the token. Limits: `PUBLIC_CALL_MAX_CONCURRENT` (default 3) and
`PUBLIC_CALL_DAILY_LIMIT` (default 100). To revoke every link, change `SHARE_SECRET` and restart.

## Options

| Setting | Default | Notes |
|---|---|---|
| `SARVAM_TTS_SPEAKER` | `priya` | One speaker for all languages keeps the same voice when the caller switches. Try `kavya`, `ritu`, `shreya`, `rahul`, `aditya` |
| `SARVAM_TTS_MODEL` | `bulbul:v3` | `bulbul:v4-flash` is the low-latency tier; it uses different speaker ids (e.g. `simran_en_customer`), see Sarvam's Voices page |
| `SARVAM_TTS_PACE` | `1.1` | 0.5 to 2.0; 1.1 sounds closer to a natural phone conversation |
| `SARVAM_STT_MODEL` | Sarvam's default | Set only to pin a specific realtime model |
| `SARVAM_LLM_MODEL` | `sarvam-105b-conversations` | Made for conversations: no hidden reasoning step, so replies start fast. `sarvam-105b` thinks first and is slower |
| `STT_PROVIDER` / `TTS_PROVIDER` / `LLM_PROVIDER` | `auto` | Mix providers, e.g. Sarvam voice + Claude brain: set `SARVAM_API_KEY` and `ANTHROPIC_API_KEY` |

## Tested without a real account

`python tests/e2e_sarvam.py` starts a stand-in Sarvam server that speaks the same protocol and places
a full browser voice call through the app (English → Telugu, tools, hang-up, report). It runs in the
normal test suite too.
