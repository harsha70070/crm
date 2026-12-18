# Phone line setup

The agent needs a phone provider that can stream call audio to a WebSocket in both directions.

| Provider | Best for | Status in this project |
|---|---|---|
| **Exotel** | Indian numbers, Indian compliance, Mumbai media region | Built in (`app/telephony/exotel.py`) |
| Twilio | Testing from abroad / international numbers | Built in (`app/telephony/twilio.py`) |
| Plivo, Ozonetel, Knowlarity, SIP trunks | Alternatives | Add an adapter: copy `exotel.py` (≈150 lines) |

## Exotel (recommended for India)

Exotel's **Voicebot applet** opens a secure WebSocket to your server and streams the caller's audio as
base64 JSON frames (`connected`, `start`, `media`, `dtmf`, `mark`, `stop`, `clear`). Your server sends
audio back the same way. Classic format: raw/slin 16-bit, 8 kHz, mono PCM; newer accounts can choose mu-law.

### 1. Account and number
1. Sign up at exotel.com, complete KYC, and get an **ExoPhone**. For outbound promotional/sales calling,
   ask Exotel which **commercial number series** and registration your use case needs (see COMPLIANCE.md).
2. Ask Exotel support to **enable AgentStream / Voicebot streaming** on your account.
3. Note your **Account SID**, **API key**, **API token** and **subdomain** (`api.in.exotel.com` for Mumbai).

### 2. Build the call flow (App Bazaar)
Create a new app (flow):

```
[Voicebot applet]  URL: wss://YOUR_DOMAIN/ws/exotel     (Record: optional)
        │
[Passthru applet]  URL: https://YOUR_DOMAIN/telephony/exotel/passthru
        │ 302 → [Connect applet: your sales team number]    (customer asked for a human)
        │ 200 → [Hangup]
```

Save it and copy the **App ID** (the number in the flow URL).

### 3. Configure `.env`
```
TELEPHONY_PROVIDER=exotel
EXOTEL_SID=your_sid
EXOTEL_API_KEY=...
EXOTEL_API_TOKEN=...
EXOTEL_SUBDOMAIN=api.in.exotel.com
EXOTEL_CALLER_ID=0XXXXXXXXXX        # your ExoPhone
EXOTEL_APP_ID=123456
EXOTEL_MEDIA_FORMAT=pcm16           # or mulaw, matching the applet
PUBLIC_BASE_URL=https://YOUR_DOMAIN
```

### 4. How a call runs
1. The dialer calls Exotel `Calls/connect` with `From=<lead>`, `CallerId=<ExoPhone>`, `Url=<your flow>`,
   `CustomField=<call id>` and a `StatusCallback`.
2. When the lead answers, the flow reaches the Voicebot applet; Exotel connects to `/ws/exotel`.
3. The `start` event's `call_sid` is matched to the CRM call record; the `CallSession` starts and speaks the opening line.
4. Audio flows both ways; `clear` is sent when the caller interrupts (barge-in).
5. When the agent ends the call, the server closes the stream; the flow continues to Passthru →
   Hangup (or Connect, if a transfer was requested).
6. Unanswered/busy calls arrive on `/telephony/exotel/status` and are marked `no_answer` for retry.

### 5. Test
1. Add yourself as a lead (with consent), open the lead and press **Call now**.
2. Watch **Live calls**. Check the reply-time numbers on the call page afterwards.

> Exotel's streaming docs mark some options (media format selection) as beta. Verify field names
> (`stream_sid`, `call_sid`, custom parameters) against your account's current docs and adjust
> `handle_exotel_ws` if needed; the code reads them defensively.

## Twilio
```
TELEPHONY_PROVIDER=twilio
TWILIO_ACCOUNT_SID=AC...
TWILIO_AUTH_TOKEN=...
TWILIO_FROM_NUMBER=+1...
PUBLIC_BASE_URL=https://YOUR_DOMAIN
```
Outbound calls use inline TwiML `<Connect><Stream url="wss://…/ws/twilio">` (mu-law 8 kHz). Transfers update
the live call with `<Dial>`. For Indian customers, an Indian provider is usually the better choice.

## Local testing with a public URL
Telcos must reach your server over HTTPS/WSS. For development, use a tunnel (e.g. `cloudflared tunnel`
or `ngrok http 8000`) and put the tunnel URL in `PUBLIC_BASE_URL` and in the Exotel flow.
