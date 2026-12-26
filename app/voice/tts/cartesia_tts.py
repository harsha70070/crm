"""Cartesia Sonic 3.6 text-to-speech: an optional premium voice next to Sarvam's.

With CARTESIA_API_KEY set (Cloudflare Secret), Cartesia's Indian voices are listed in the voice picker as
"cartesia:<voice id>". Nothing changes until one is chosen: then that one voice speaks every language
(Cartesia keeps a voice's sound when the language changes). Any other voice, or anything Cartesia can't do
(an error, out of credit), is spoken by Sarvam, so a call never goes silent.
"""
from __future__ import annotations

import json
import logging
import os
from typing import AsyncIterator

import httpx

from app.voice.audio import chunk

log = logging.getLogger("nestweb.tts.cartesia")
API = "https://api.cartesia.ai"
VERSION = os.getenv("CARTESIA_VERSION", "2026-03-01")
MODEL = os.getenv("CARTESIA_MODEL", "sonic-3.6")
RATES = (8000, 16000, 22050, 24000, 44100, 48000)
_VOICE_CACHE: dict[tuple[str, str], str | None] = {}


def cartesia_enabled() -> bool:
    return bool(os.getenv("CARTESIA_API_KEY", "").strip())


def _headers() -> dict:
    key = os.getenv("CARTESIA_API_KEY", "").strip()
    return {"X-API-Key": key, "Authorization": f"Bearer {key}", "Cartesia-Version": VERSION}


class CartesiaTTS:
    def __init__(self, sample_rate: int = 16000):
        from app.voice.tts.sarvam_tts import SarvamTTS

        self.sample_rate = sample_rate
        self._client = httpx.AsyncClient(timeout=httpx.Timeout(15, connect=5))
        self._fallback = SarvamTTS(sample_rate)
        self._cancelled = False
        self._off = False  # set after an auth/credit error: Sarvam for the rest of the call

    async def warmup(self) -> None:
        return None

    async def _voice(self, lang: str, gender: str) -> str | None:
        try:
            custom = json.loads(os.getenv("CARTESIA_VOICES", "") or "{}")
        except ValueError:
            custom = {}
        if custom.get(lang):
            return custom[lang]
        key = (lang, gender)
        if key in _VOICE_CACHE:
            return _VOICE_CACHE[key]
        vid = None
        try:
            r = await self._client.get(f"{API}/voices", headers=_headers(),
                                       params={"language": lang, "gender": "feminine" if gender == "female" else "masculine",
                                               "limit": 20})
            r.raise_for_status()
            data = r.json()
            items = data.get("data", data) if isinstance(data, dict) else data
            for v in items or []:
                if (v.get("language") or lang) == lang:
                    vid = v.get("id")
                    break
        except Exception as e:
            log.warning("Cartesia voice lookup for %s failed: %s", lang, e)
        _VOICE_CACHE[key] = vid
        log.info("Cartesia voice for %s/%s: %s", lang, gender, vid or "none (Sarvam will speak)")
        return vid

    async def stream(self, text: str, lang: str, voice: str, rate: str = "+0%") -> AsyncIterator[bytes]:
        self._cancelled = False
        # Only a chosen Cartesia voice goes to Cartesia; Sarvam voices and cloned voices stay on Sarvam.
        vid = voice[len("cartesia:"):] if (voice or "").startswith("cartesia:") and not self._off else None
        if vid:
            out_rate = self.sample_rate if self.sample_rate in RATES else 16000
            body = {"model_id": MODEL, "transcript": text, "voice": {"mode": "id", "id": vid}, "language": lang,
                    "output_format": {"container": "raw", "encoding": "pcm_s16le", "sample_rate": out_rate}}
            try:
                r = await self._client.post(f"{API}/tts/bytes", headers=_headers(), json=body)
                if r.status_code in (401, 402, 403, 429):
                    self._off = True
                r.raise_for_status()
                pcm = r.content
                if out_rate != self.sample_rate:
                    from app.voice.audio import resample_pcm16

                    pcm = resample_pcm16(pcm, out_rate, self.sample_rate)
                for part in chunk(pcm, self.sample_rate // 10 * 2):
                    if self._cancelled:
                        return
                    yield part
                return
            except Exception as e:
                log.warning("Cartesia TTS failed (%s); Sarvam speaks this sentence", str(e)[:200])
        if (voice or "").startswith("cartesia:"):
            voice = ""  # Sarvam's stock voice for this sentence
        async for part in self._fallback.stream(text, lang, voice, rate):
            if self._cancelled:
                return
            yield part

    async def cancel(self) -> None:
        self._cancelled = True
        await self._fallback.cancel()

    async def close(self) -> None:
        self._cancelled = True
        await self._fallback.close()
        await self._client.aclose()


_LIBRARY: dict = {"at": 0.0, "voices": []}


async def list_indian_voices() -> list[dict]:
    """Cartesia voices for our languages (Telugu first), cached for an hour. Each speaks every language."""
    import time

    if not cartesia_enabled():
        return []
    if _LIBRARY["voices"] and time.time() - _LIBRARY["at"] < 3600:
        return _LIBRARY["voices"]
    found: dict[str, dict] = {}
    async with httpx.AsyncClient(timeout=15) as c:
        for lang in ("te", "kn", "ta", "hi"):
            try:
                r = await c.get(f"{API}/voices", headers=_headers(), params={"language": lang, "limit": 20})
                r.raise_for_status()
                data = r.json()
                items = data.get("data", data) if isinstance(data, dict) else data
                for v in items or []:
                    vid = v.get("id")
                    if not vid or vid in found:
                        continue
                    g = str(v.get("gender") or "").lower()
                    found[vid] = {"id": vid, "name": (v.get("name") or "Cartesia voice").strip(), "language": lang,
                                  "gender": "male" if g.startswith("masc") or g == "male" else "female"}
            except Exception as e:  # noqa: BLE001
                log.warning("Cartesia voice list for %s failed: %s", lang, str(e)[:200])
    _LIBRARY.update(at=time.time(), voices=list(found.values()))
    log.info("Cartesia voices found: %d", len(found))
    return _LIBRARY["voices"]
