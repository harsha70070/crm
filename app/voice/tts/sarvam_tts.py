"""Sarvam AI "Bulbul" text-to-speech for English, Hindi, Telugu and Kannada.

One sentence per request (REST). The call session already speaks sentence by sentence, so the next
sentence is synthesised while the current one plays. Audio is requested at the call's own sample rate
(8 kHz for phone lines, 16 kHz for the browser), so no resampling is needed in the normal case.

Voices: by default ONE voice speaks every language (ONE_VOICES below; chosen on Go live, stored on the agent as
voices["all"]), so a caller who moves from Telugu to Kannada hears the same Priya. SARVAM_VOICE_STYLE=native gives
each language its own native speaker (NATIVE_VOICES, e.g. kavitha_te_narration for Telugu) instead; SARVAM_VOICES='{"te": "..."}' picks your own per language. Voice names on the agent that look like
Sarvam speakers (no "Neural" suffix) override everything. SARVAM_TTS_PACE sets the speed.
Docs: https://docs.sarvam.ai/api-reference/text-to-speech/convert
"""
from __future__ import annotations

import base64
import io
import logging
import wave
from typing import AsyncIterator

import httpx

from app.config import settings
from app.voice.audio import chunk, resample_pcm16
from app.voice.languages import LANGUAGES

log = logging.getLogger("nestweb.tts.sarvam")
REST_RATES = (8000, 16000, 22050, 24000, 32000, 44100, 48000)


# Native voices: a speaker recorded for each language sounds like a local, not a Hindi voice reading Telugu.
# bulbul:v4-flash personas are named <name>_<language>_<style>; where Sarvam has no conversational persona for a
# language yet, we use its best-rated bulbul:v3 speaker for that language (Sarvam's CER ranking).
NATIVE_VOICES = {
    "female": {"te": "kavitha_te_narration", "hi": "aarti_hi_customer", "en": "aparna_en_companion",
               "kn": "ishita", "ta": "ritu"},
    "male": {"te": "tarun_te_narration", "hi": "shubh_hi_customer", "en": "sunny_en_social",
             "kn": "shubh", "ta": "gokul_ta_narration"},
}
# Voices you can choose from on the Go live page (checked at startup; any Sarvam refuses is hidden).
CANDIDATES = {
    "te": [("pooja_te_conversation", "Pooja · conversational", "female"), ("neha", "Neha · Sarvam's Telugu showcase voice", "female"),
           ("kavitha_te_narration", "Kavitha · calm, clear", "female"), ("priya", "Priya · the original voice", "female"),
           ("ishita", "Ishita · bright", "female"), ("shruti", "Shruti", "female"),
           ("tarun_te_narration", "Tarun · male", "male"), ("shubh", "Shubh · male", "male"), ("ratan", "Ratan · male", "male")],
    "kn": [("ishita", "Ishita", "female"), ("neha", "Neha", "female"), ("priya", "Priya", "female"),
           ("shubh", "Shubh · male", "male"), ("ratan", "Ratan · male", "male")],
    "ta": [("ishita", "Ishita", "female"), ("ritu", "Ritu", "female"), ("priya", "Priya", "female"),
           ("gokul_ta_narration", "Gokul · male", "male"), ("vijay_ta_narration", "Vijay · male", "male"), ("ratan", "Ratan · male", "male")],
    "hi": [("aparna_hi_customer", "Aparna · customer calls", "female"), ("aarti_hi_customer", "Aarti · customer calls", "female"),
           ("priya", "Priya", "female"), ("shubh_hi_customer", "Shubh · male", "male")],
    "en": [("simran_en_sales", "Simran · sales", "female"), ("aparna_en_companion", "Aparna · warm", "female"),
           ("sanchita_en_companion", "Sanchita · warm", "female"), ("ishita", "Ishita", "female"), ("sunny_en_social", "Sunny · male", "male")],
}
# ONE voice for the whole call (the default): a bulbul:v3 speaker speaks all our languages, so when the caller moves
# from Telugu to Kannada or Hindi, Priya follows in the same voice. Ranked by Sarvam's pronunciation tests (CER):
# priya and ishita are their tier-1 voices; Sarvam recommends priya/neha for Telugu, ishita/neha for Kannada,
# ishita/ritu for Tamil, priya for Hindi and ishita for English.
ONE_VOICES = [
    ("priya", "Priya · clearest in Telugu and Hindi", "female"),
    ("ishita", "Ishita · clearest in Kannada, Tamil and English", "female"),
    ("neha", "Neha · good in Telugu and Kannada", "female"),
    ("kavitha", "Kavitha", "female"), ("ritu", "Ritu · good in Tamil", "female"), ("roopa", "Roopa", "female"),
    ("pooja", "Pooja", "female"), ("shubh", "Shubh · male", "male"), ("ratan", "Ratan · male", "male"),
]
ONE_VOICE_DEFAULT = {"female": "priya", "male": "shubh"}
VOICE_OK: dict[str, bool] = {}
_BAD_SPEAKERS: set[str] = set()  # personas Sarvam refused (e.g. renamed): fall back to the default speaker


def voice_mode() -> str:
    """"one" (default): the same voice in every language. "native": a separate native voice per language."""
    from app.voice.languages import voice_mode as _vm

    return _vm()


def model_for(speaker: str) -> str:
    return "bulbul:v4-flash" if "_" in speaker else ("bulbul:v3" if settings.sarvam_tts_model.startswith("bulbul:v4") else settings.sarvam_tts_model)


def pick_speaker(lang: str, voice: str) -> str:
    """Agent override (a Sarvam speaker name) > native voice for the language > SARVAM_TTS_SPEAKER."""
    import json
    import os

    if voice and (voice.startswith("clone:") or voice.startswith("cartesia:")):
        return voice  # a cloned voice ("clone:<id>") or a Cartesia voice ("cartesia:<id>"): speaks every language
    if voice and "neural" not in voice.lower() and "-" not in voice:
        return voice
    style = voice_mode()
    info = LANGUAGES.get(lang) or LANGUAGES["en"]
    gender = "male" if voice and voice == info["voices"].get("male") else "female"
    if style == "one":
        sp = ONE_VOICE_DEFAULT[gender]
        return settings.sarvam_tts_speaker if sp in _BAD_SPEAKERS else sp
    try:
        custom = json.loads(os.getenv("SARVAM_VOICES", "") or "{}")
    except ValueError:
        custom = {}
    if custom.get(lang):
        return custom[lang]
    speaker = NATIVE_VOICES[gender].get(lang) or settings.sarvam_tts_speaker
    return settings.sarvam_tts_speaker if speaker in _BAD_SPEAKERS else speaker


def build_request(text: str, lang: str, voice: str, sample_rate: int, speaker: str | None = None) -> dict:
    speaker = speaker or pick_speaker(lang, voice)
    rate = sample_rate if sample_rate in REST_RATES else 16000
    body = {
        "text": text[:2500],
        "language_code": LANGUAGES.get(lang, LANGUAGES["en"])["azure_locale"],
        "model": model_for(speaker),
        "speaker": speaker,
        "speech_sample_rate": rate,
        "pace": settings.sarvam_tts_pace,
    }
    if body["model"].startswith("bulbul:v4"):
        body["enable_preprocessing"] = True  # numbers, dates and ₹ amounts read the way people say them
    return body


def wav_to_pcm16(wav_bytes: bytes) -> tuple[bytes, int]:
    with wave.open(io.BytesIO(wav_bytes)) as w:
        if w.getsampwidth() != 2:
            raise ValueError("Sarvam TTS returned non-16-bit audio")
        pcm = w.readframes(w.getnframes())
        if w.getnchannels() == 2:  # keep the left channel
            pcm = b"".join(pcm[i:i + 2] for i in range(0, len(pcm), 4))
        return pcm, w.getframerate()


class SarvamTTS:
    def __init__(self, sample_rate: int = 8000):
        self.sample_rate = sample_rate
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5))
        self._cancelled = False
        self.url = settings.sarvam_base_url.rstrip("/") + "/text-to-speech"

    async def warmup(self) -> None:
        return None

    async def stream(self, text: str, lang: str, voice: str, rate: str = "+0%") -> AsyncIterator[bytes]:
        self._cancelled = False
        if voice and voice.startswith("clone:"):
            try:
                got_audio = False
                async for part in self._stream_clone(text, lang, voice[len("clone:"):]):
                    got_audio = True
                    yield part
                return
            except Exception as e:  # noqa: BLE001
                if got_audio:
                    return  # cut mid-sentence: don't start again in another voice
                # Cloning is in beta: if it fails, say the line in the stock voice rather than staying silent.
                log.warning("cloned voice failed (%s); using %s for this line", e, settings.sarvam_tts_speaker)
                voice = ""
        body = build_request(text, lang, voice, self.sample_rate)
        headers = {"api-subscription-key": settings.sarvam_api_key}
        r = await self._client.post(self.url, json=body, headers=headers)
        if r.status_code == 400 and body["speaker"] != settings.sarvam_tts_speaker:
            # The native persona was refused (renamed or not available on this account): use the default voice.
            log.warning("Sarvam refused speaker %s (%s); using %s", body["speaker"], r.text[:160], settings.sarvam_tts_speaker)
            _BAD_SPEAKERS.add(body["speaker"])
            body = build_request(text, lang, voice, self.sample_rate, speaker=settings.sarvam_tts_speaker)
            r = await self._client.post(self.url, json=body, headers=headers)
        if r.status_code >= 400:
            raise RuntimeError(f"Sarvam TTS error {r.status_code}: {r.text[:300]}")
        audios = r.json().get("audios") or []
        for item in audios:
            pcm, src_rate = wav_to_pcm16(base64.b64decode(item))
            if src_rate != self.sample_rate:
                pcm = resample_pcm16(pcm, src_rate, self.sample_rate)
            for part in chunk(pcm, self.sample_rate // 10 * 2):
                if self._cancelled:
                    return
                yield part

    async def _stream_clone(self, text: str, lang: str, voice_id: str) -> AsyncIterator[bytes]:
        """A cloned voice, streamed: raw 16-bit PCM arrives as soon as the first sentence is ready."""
        url = settings.sarvam_base_url.rstrip("/") + "/voices/clone/stream"
        src_rate = 22050  # Sarvam's default stream rate
        form = {"voice_id": voice_id, "text": text[:1000], "output_audio_codec": "linear16",
                "language_code": LANGUAGES.get(lang, LANGUAGES["en"])["azure_locale"]}
        headers = {"api-subscription-key": settings.sarvam_api_key}
        async with self._client.stream("POST", url, data=form, headers=headers,
                                       timeout=httpx.Timeout(20, connect=5)) as r:
            if r.status_code >= 400:
                raise RuntimeError(f"Sarvam clone error {r.status_code}: {(await r.aread())[:300]!r}")
            rest = b""
            async for raw in r.aiter_bytes():
                if self._cancelled:
                    return
                raw = rest + raw
                cut = len(raw) - (len(raw) % 2)
                raw, rest = raw[:cut], raw[cut:]
                if not raw:
                    continue
                pcm = resample_pcm16(raw, src_rate, self.sample_rate) if src_rate != self.sample_rate else raw
                for part in chunk(pcm, self.sample_rate // 10 * 2):
                    if self._cancelled:
                        return
                    yield part

    async def cancel(self) -> None:
        self._cancelled = True

    async def close(self) -> None:
        self._cancelled = True
        await self._client.aclose()


async def create_clone(wav: bytes, name: str, language: str, gender: str) -> dict:
    """Save a cloned voice from a short recording (the speaker's own, or with their permission)."""
    url = settings.sarvam_base_url.rstrip("/") + "/voices/create"
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(url, headers={"api-subscription-key": settings.sarvam_api_key},
                         data={"name": name[:100], "language": language, "gender": gender, "style": "conversational",
                               "remove_background_noise": "true"},
                         files={"file": ("voice.wav", wav, "audio/wav")})
    try:
        body = r.json()
    except ValueError:
        body = {"raw": r.text[:300]}
    if r.status_code >= 400:
        err = body.get("error") if isinstance(body, dict) else None
        msg = (err or {}).get("message") if isinstance(err, dict) else None
        reasons = (err or {}).get("failure_reasons") if isinstance(err, dict) else None
        raise RuntimeError(msg or str(reasons or body)[:300])
    data = body.get("data") or body
    return {"id": data["voice_id"], "reference_text": data.get("reference_text", "")}


SAMPLE_LINES = {
    "en": "Hi, {name} here from Nest Homes. Is now a good time to talk?",
    "hi": "नमस्ते, मैं Nest Homes से {name} बात कर रही हूँ। अभी दो मिनट बात हो सकती है?",
    "te": "నమస్తే, నేను Nest Homes నుండి {name} మాట్లాడుతున్నాను. ఇప్పుడు రెండు నిమిషాలు మాట్లాడొచ్చా?",
    "kn": "ನಮಸ್ಕಾರ, ನಾನು Nest Homes ಕಡೆಯಿಂದ {name} ಮಾತಾಡ್ತಿದ್ದೀನಿ. ಈಗ ಎರಡು ನಿಮಿಷ ಮಾತಾಡಬಹುದಾ?",
    "ta": "வணக்கம், நான் Nest Homes-ல இருந்து {name} பேசுறேன். இப்போ ஒரு ரெண்டு நிமிஷம் பேசலாமா?",
}


async def check_native_voices() -> dict:
    """At startup: one short word per voice we may use or offer. Refused voices are swapped for the default
    speaker before any caller hears them, and hidden from the voice picker. Costs a few characters."""
    if not settings.sarvam_api_key:
        return {}
    words = {"te": "నమస్తే", "hi": "नमस्ते", "en": "Hello", "kn": "ನಮಸ್ಕಾರ", "ta": "வணக்கம்"}
    out = {}
    async with httpx.AsyncClient(timeout=15) as c:
        for lang, word in words.items():
            speakers = {pick_speaker(lang, ""), pick_speaker(lang, LANGUAGES[lang]["voices"]["male"])}
            if voice_mode() == "one":
                speakers |= {sp for sp, _, _ in ONE_VOICES}
            else:
                speakers |= {sp for sp, _, _ in CANDIDATES.get(lang, [])}
            for sp in speakers:
                body = build_request(word, lang, "", 16000, speaker=sp)
                try:
                    r = await c.post(settings.sarvam_base_url.rstrip("/") + "/text-to-speech", json=body,
                                     headers={"api-subscription-key": settings.sarvam_api_key})
                    ok = r.status_code < 400
                    if r.status_code == 400 and sp != settings.sarvam_tts_speaker:
                        _BAD_SPEAKERS.add(sp)
                    out[f"{lang}:{sp}"] = "ok" if ok else f"refused {r.status_code}: {r.text[:120]}"
                except Exception as e:
                    ok = False
                    out[f"{lang}:{sp}"] = f"error {e}"
                # Hide a voice only when Sarvam refuses that voice (400); a credit or network problem isn't its fault.
                VOICE_OK[sp] = VOICE_OK.get(sp, True) and (ok or not out[f"{lang}:{sp}"].startswith("refused 400"))
                log.info("voice check %s %s (%s): %s", lang, sp, body["model"], out[f"{lang}:{sp}"])
    return out
