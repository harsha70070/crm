# Azure setup: speech (STT + TTS) and the AI brain

You need two things from Azure: **AI Speech** (listening + speaking) and, optionally, **Azure OpenAI**
(the brain). Both in an Indian region keeps latency low and data in India.

## 1. Create an Azure account
1. Go to https://azure.microsoft.com/free and sign up (card needed for verification).
2. In the portal, create a **Resource group**, e.g. `nestweb-rg`, region **Central India**.

## 2. Azure AI Speech
1. Portal → *Create a resource* → search **Speech** → *Create*.
2. Region: **Central India** (`centralindia`). Pricing tier: **Free F0** to try, **Standard S0** for production.
3. Open the resource → *Keys and Endpoint* → copy **Key 1** and the **Location/Region**.
4. In `.env`:
   ```
   AZURE_SPEECH_KEY=xxxxxxxx
   AZURE_SPEECH_REGION=centralindia
   ```
5. Restart the server. *Go live* should now show *Listening: azure*. Try **Test the agent → Voice test**.

What the app uses:

| Purpose | Azure feature | Settings |
|---|---|---|
| Listening | Real-time speech to text with **continuous language identification** across `en-IN, hi-IN, te-IN, kn-IN` | `app/voice/stt/azure_stt.py` |
| End-of-turn speed | `Speech_SegmentationSilenceTimeoutMs` | `STT_SEGMENTATION_SILENCE_MS` (500) |
| Speaking | Neural TTS streamed as raw 8 kHz PCM (phone) / 16 kHz (browser) | `app/voice/tts/azure_tts.py` |
| Voices | `en-IN-NeerjaNeural`, `hi-IN-SwaraNeural`, `te-IN-ShrutiNeural`, `kn-IN-SapnaNeural` (+ male: Prabhat, Madhur, Mohan, Gagan) | per agent in the UI |

Notes:
- Continuous language ID switches between **sentences**, not inside one sentence. Heavy Hinglish/Tenglish
  inside a single sentence will be transcribed in one language; the LLM still understands it.
- Continuous LID is billed as an add-on to real-time STT. Check the
  [Speech pricing page](https://azure.microsoft.com/pricing/details/speech/) and calculator for current rates;
  the free tier has included real-time hours and neural TTS characters each month.
- Voice list changes over time: see *Language and voice support* in the Azure docs, or the voice gallery in Speech Studio.

## 3. The AI brain (LLM)

### Option A: Azure OpenAI (recommended: same cloud, Indian region)
1. Portal → create **Azure OpenAI** (or an *Azure AI Foundry* project) in an Indian region if your subscription
   offers one (otherwise the nearest region).
2. Deploy a **small, fast chat model** (fast models reply quicker on calls). Note the deployment name.
3. `.env`:
   ```
   AZURE_OPENAI_ENDPOINT=https://<your-resource>.openai.azure.com
   AZURE_OPENAI_KEY=xxxxxxxx
   AZURE_OPENAI_DEPLOYMENT=<deployment-name>
   ```

### Option B: Anthropic Claude
```
ANTHROPIC_API_KEY=sk-ant-...
ANTHROPIC_MODEL=claude-haiku-5-5
```

### Option C: OpenAI directly
```
OPENAI_API_KEY=sk-...
OPENAI_MODEL=<fast model>
```

`LLM_PROVIDER=auto` picks whichever key is present (Azure OpenAI first). With none, the offline demo agent is used.

## 4. Optional: Sarvam AI voices
Sarvam's Bulbul TTS is built for Indian languages. Set `SARVAM_API_KEY` and `TTS_PROVIDER=sarvam`.
Check Sarvam's current API docs for speaker names; the adapter is in `app/voice/tts/sarvam_tts.py`.

## 5. Optional: Azure Voice Live
Azure also offers a managed speech-to-speech "Voice Live" API. This project keeps STT → LLM → TTS separate
so you control each piece (language rules, tools, CRM, costs), but Voice Live is worth evaluating later.

## Checklist
- [ ] Speech resource in Central India, key in `.env`
- [ ] LLM key in `.env`
- [ ] Voice test in the browser works in all four languages
- [ ] Reply time on the call page is around 1 s or less; if not, lower `STT_SEGMENTATION_SILENCE_MS`
      (e.g. 400) and use a faster model
