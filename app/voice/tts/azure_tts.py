"""Azure neural TTS, streamed chunk-by-chunk for low time-to-first-audio.

Outputs raw PCM16 at 8 kHz (phone) or 16 kHz (browser) directly, so no resampling
is needed on the hot path.
"""
from __future__ import annotations

import asyncio
import logging
from typing import AsyncIterator
from xml.sax.saxutils import escape

from app.config import settings
from app.voice.languages import LANGUAGES

log = logging.getLogger("nestweb.tts.azure")


class AzureTTS:
    def __init__(self, sample_rate: int = 8000):
        import azure.cognitiveservices.speech as speechsdk

        self._sdk = speechsdk
        self.sample_rate = sample_rate
        cfg = speechsdk.SpeechConfig(subscription=settings.azure_speech_key, region=settings.azure_speech_region)
        fmt = (speechsdk.SpeechSynthesisOutputFormat.Raw8Khz16BitMonoPcm if sample_rate == 8000
               else speechsdk.SpeechSynthesisOutputFormat.Raw16Khz16BitMonoPcm)
        cfg.set_speech_synthesis_output_format(fmt)
        self._synth = speechsdk.SpeechSynthesizer(speech_config=cfg, audio_config=None)
        self._queue: asyncio.Queue[bytes | None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._synth.synthesizing.connect(self._on_chunk)
        self._synth.synthesis_completed.connect(lambda _e: self._put(None))
        self._synth.synthesis_canceled.connect(lambda _e: self._put(None))

    def _put(self, item: bytes | None) -> None:
        if self._loop and self._queue is not None:
            q = self._queue
            self._loop.call_soon_threadsafe(q.put_nowait, item)

    def _on_chunk(self, evt) -> None:  # SDK thread
        data = evt.result.audio_data
        if data:
            self._put(bytes(data))

    async def warmup(self) -> None:
        """Open the websocket ahead of time so the first sentence isn't slowed by a TLS handshake."""
        try:
            conn = self._sdk.Connection.from_speech_synthesizer(self._synth)
            await asyncio.get_running_loop().run_in_executor(None, lambda: conn.open(True))
        except Exception as e:  # pragma: no cover
            log.debug("tts warmup failed: %s", e)

    @staticmethod
    def build_ssml(text: str, lang: str, voice: str, rate: str) -> str:
        locale = LANGUAGES.get(lang, LANGUAGES["en"])["azure_locale"]
        return (
            f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xml:lang='{locale}'>"
            f"<voice name='{voice}'><prosody rate='{rate}'>{escape(text)}</prosody></voice></speak>"
        )

    async def stream(self, text: str, lang: str, voice: str, rate: str = "+0%") -> AsyncIterator[bytes]:
        self._loop = asyncio.get_running_loop()
        self._queue = asyncio.Queue()
        ssml = self.build_ssml(text, lang, voice, rate)
        self._synth.start_speaking_ssml_async(ssml)
        while True:
            item = await self._queue.get()
            if item is None:
                break
            yield item

    async def cancel(self) -> None:
        q = self._queue
        try:
            await asyncio.get_running_loop().run_in_executor(None, lambda: self._synth.stop_speaking_async().get())
        except Exception:  # pragma: no cover
            pass
        # Detach the queue so late events from the stopped synthesis can't leak into the next one.
        self._queue = None
        if q is not None:
            q.put_nowait(None)

    async def close(self) -> None:
        await self.cancel()
