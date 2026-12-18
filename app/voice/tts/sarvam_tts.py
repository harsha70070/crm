"""Sarvam AI "Bulbul" text-to-speech for English, Hindi, Telugu and Kannada.

One sentence per request (REST). The call session already speaks sentence by sentence, so the next
sentence is synthesised while the current one plays. Audio is requested at the call's own sample rate
(8 kHz for phone lines, 16 kHz for the browser), so no resampling is needed in the normal case.

Settings: SARVAM_TTS_MODEL (default bulbul:v3), SARVAM_TTS_SPEAKER (default priya; one speaker keeps the
same voice when the caller switches language), SARVAM_TTS_PACE. Voice names on the agent that look like
Sarvam speakers (no "Neural" suffix) override the default speaker per language.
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


def build_request(text: str, lang: str, voice: str, sample_rate: int) -> dict:
    speaker = voice if voice and "neural" not in voice.lower() and "-" not in voice else settings.sarvam_tts_speaker
    rate = sample_rate if sample_rate in REST_RATES else 16000
    return {
        "text": text[:2500],
        "language_code": LANGUAGES.get(lang, LANGUAGES["en"])["azure_locale"],
        "model": settings.sarvam_tts_model,
        "speaker": speaker,
        "speech_sample_rate": rate,
        "pace": settings.sarvam_tts_pace,
    }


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
        body = build_request(text, lang, voice, self.sample_rate)
        r = await self._client.post(self.url, json=body, headers={"api-subscription-key": settings.sarvam_api_key})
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

    async def cancel(self) -> None:
        self._cancelled = True

    async def close(self) -> None:
        self._cancelled = True
        await self._client.aclose()
