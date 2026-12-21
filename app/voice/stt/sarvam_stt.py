"""Sarvam AI realtime speech-to-text (Saaras) over WebSocket, with automatic language detection.

With language_code=auto, each transcript comes back tagged with the language the caller is speaking,
so the agent can follow a switch from English to Telugu, Kannada or Hindi the same way it does with
Azure's continuous language ID. Supports 8 kHz telephony audio and 16 kHz browser audio.

API: GET wss://api.sarvam.ai/speech-to-text-realtime/ws (header api-subscription-key).
Docs: https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/realtime-streaming
"""
from __future__ import annotations

import asyncio
import json
import logging
from urllib.parse import urlencode

from app.config import settings
from app.voice.languages import locale_to_lang
from app.voice.stt.base import TranscriptCallback

log = logging.getLogger("nestweb.stt.sarvam")

CHUNK_MS = 100  # Sarvam recommends ~100 ms frames and rejects frames over 500 ms


# Noise filter (Sarvam Realtime VAD settings): a sound must be clearly speech-like (threshold, default 0.3) and last
# long enough (min_speech_duration_ms, default 250) before it counts as speech. Fewer horns and road noise
# become "okay", while a real "hmm" (about 300-400 ms) still gets through.
NOISE_FILTER = {"threshold": "0.5", "min_speech_duration_ms": "150"}  # 150 ms: a quick "yes"/"haan" must still count


def realtime_url(sample_rate: int, noise_filter: bool = False, keyterms: list[str] | None = None) -> str:
    base = settings.sarvam_base_url.rstrip("/").replace("https://", "wss://").replace("http://", "ws://")
    q = {
        "language_code": "auto",
        "sample_rate": 8000 if sample_rate <= 8000 else 16000,
        "encoding": "linear16",
        "endpointing": "vad",
        "stream_type": "fast",
        # End of turn: how much silence closes an utterance. Main lever for response speed.
        "silence_duration_ms": max(300, settings.stt_segmentation_silence_ms),
    }
    if settings.sarvam_stt_model:
        q["model"] = settings.sarvam_stt_model
    if noise_filter:
        q.update(NOISE_FILTER)
        # Keep "hmm", "um", "uh-huh" in the final transcript so the agent can react to them like a person would.
        q["mode"] = "verbatim"
        model = settings.sarvam_stt_model or "saaras:v4"
        if keyterms and model.startswith("saaras:v4"):  # names of projects and places, spelled right
            q["keyterms"] = json.dumps([k[:64] for k in keyterms[:50]], ensure_ascii=False)
    return f"{base}/speech-to-text-realtime/ws?{urlencode(q)}"


MIN_LANGUAGE_CONFIDENCE = 0.6


def parse_message(raw: str | bytes) -> tuple[str, str, str | None] | None:
    """Return (kind, text, locale) for transcript messages, ('error', message, None) for errors, else None.

    Accepts both flat messages ({"type": "transcript.final", "text": ...}) and ones that nest the
    payload under "data", so small differences between API versions don't break transcription.
    """
    try:
        msg = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(msg, dict):
        return None
    kind = str(msg.get("type") or msg.get("event") or "")
    data = msg.get("data") if isinstance(msg.get("data"), dict) else msg
    if kind in ("transcript.partial", "transcript.final"):
        text = str(data.get("text") or data.get("transcript") or "").strip()
        locale = data.get("language") or data.get("language_code") or msg.get("language")
        conf = data.get("language_confidence")
        if isinstance(conf, (int, float)) and conf < MIN_LANGUAGE_CONFIDENCE:
            locale = None  # unsure which language: keep speaking the current one
        return ("final" if kind.endswith("final") else "partial", text, locale)
    if kind == "error":
        fatal = data.get("is_fatal", True)
        return ("error" if fatal else "warning", str(data.get("message") or data.get("code") or "STT error"), None)
    return None


class SarvamSTTStream:
    def __init__(self, sample_rate: int, languages: list[str], on_partial: TranscriptCallback,
                 on_final: TranscriptCallback):
        self.sample_rate = sample_rate
        self.allowed = set(languages or ["en"])
        self._on_partial = on_partial
        self._on_final = on_final
        self.keyterms: list[str] = []
        self._buf = bytearray()
        self._queue: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=200)
        self._ws = None
        self._tasks: list[asyncio.Task] = []
        self._closed = False
        self._chunk_bytes = (8000 if sample_rate <= 8000 else 16000) * 2 * CHUNK_MS // 1000
        if sample_rate not in (8000, 16000):
            log.warning("Sarvam STT accepts 8 or 16 kHz audio; got %s Hz", sample_rate)

    def _lang(self, locale: str | None) -> str | None:
        lang = locale_to_lang(locale)
        return lang if lang in self.allowed else None  # ignore detections outside the agent's languages

    async def _connect(self):
        self._filtered = False
        if settings.stt_noise_filter:
            try:
                ws = await self._open(realtime_url(self.sample_rate, noise_filter=True, keyterms=self.keyterms))
                self._filtered = True
                return ws
            except Exception as e:  # the service refused the extra settings: carry on without them
                log.warning("Sarvam STT noise filter settings not accepted (%s); connecting without them", e)
        return await self._open(realtime_url(self.sample_rate))

    async def _open(self, url: str):
        import websockets

        headers = {"api-subscription-key": settings.sarvam_api_key}
        try:
            return await websockets.connect(url, additional_headers=headers,
                                            open_timeout=8, ping_interval=20, max_size=2 ** 22)
        except TypeError:  # websockets < 14
            return await websockets.connect(url, extra_headers=headers,
                                            open_timeout=8, ping_interval=20, max_size=2 ** 22)

    async def start(self) -> None:
        self._ws = await self._connect()
        self._tasks = [asyncio.create_task(self._sender()), asyncio.create_task(self._receiver())]

    def push(self, pcm16: bytes) -> None:
        if self._closed:
            return
        self._buf.extend(pcm16)
        while len(self._buf) >= self._chunk_bytes:
            frame = bytes(self._buf[:self._chunk_bytes])
            del self._buf[:self._chunk_bytes]
            try:
                self._queue.put_nowait(frame)
            except asyncio.QueueFull:  # network stalled: drop the oldest audio rather than grow forever
                try:
                    self._queue.get_nowait()
                    self._queue.put_nowait(frame)
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass

    async def _sender(self) -> None:
        try:
            while True:
                frame = await self._queue.get()
                if frame is None:
                    break
                await self._ws.send(frame)
        except Exception as e:  # connection closed
            if not self._closed:
                log.warning("Sarvam STT send stopped: %s", e)

    async def _receiver(self) -> None:
        while not self._closed:
            fallback = await self._receive_once()
            if not fallback:
                return
            # The service rejected the noise-filter settings mid-session: reconnect without them, keep the call going.
            log.warning("Sarvam STT: reconnecting without the noise filter settings")
            self._filtered = False
            try:
                old, self._ws = self._ws, await self._open(realtime_url(self.sample_rate))
                await old.close()
            except Exception as e:
                log.error("Sarvam STT reconnect failed: %s", e)
                return

    async def _receive_once(self) -> bool:
        """Read messages until the socket ends. True means: retry without the noise filter."""
        got_text = False
        try:
            async for raw in self._ws:
                if isinstance(raw, bytes):
                    continue
                parsed = parse_message(raw)
                if not parsed:
                    continue
                kind, text, locale = parsed
                if kind == "partial" and text:
                    got_text = True
                    await self._on_partial(text, self._lang(locale))
                elif kind == "final" and text:
                    got_text = True
                    await self._on_final(text, self._lang(locale))
                elif kind == "error":
                    log.error("Sarvam STT error: %s", text)
                    if getattr(self, "_filtered", False) and not got_text:
                        return True
                elif kind == "warning":
                    log.warning("Sarvam STT: %s", text)
        except Exception as e:
            if not self._closed:
                log.warning("Sarvam STT connection ended: %s", e)
                return bool(getattr(self, "_filtered", False) and not got_text)
        return False

    async def stop(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            if self._buf:
                self._queue.put_nowait(bytes(self._buf))
                self._buf.clear()
            self._queue.put_nowait(None)
        except asyncio.QueueFull:
            pass
        try:
            if self._tasks:
                await asyncio.wait_for(self._tasks[0], timeout=2)
            if self._ws is not None:
                await self._ws.send(json.dumps({"event": "end"}))
                await asyncio.wait_for(self._tasks[1], timeout=2)
        except Exception:
            pass
        finally:
            for t in self._tasks:
                t.cancel()
            if self._ws is not None:
                try:
                    await self._ws.close()
                except Exception:
                    pass
