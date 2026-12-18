"""Mock TTS: emits a soft tone with realistic speaking duration, so timing/barge-in logic can be tested offline."""
from __future__ import annotations

import asyncio
from typing import AsyncIterator

from app.voice.audio import chunk, tone


class MockTTS:
    def __init__(self, sample_rate: int = 8000, realtime: bool = False):
        self.sample_rate = sample_rate
        self.realtime = realtime
        self._cancelled = False

    async def warmup(self) -> None:
        return None

    async def stream(self, text: str, lang: str, voice: str, rate: str = "+0%") -> AsyncIterator[bytes]:
        self._cancelled = False
        ms = max(300, min(8000, len(text) * 60))  # ~16 chars/sec
        audio = tone(ms, self.sample_rate, freq=330.0, volume=0.05)
        for part in chunk(audio, self.sample_rate // 10 * 2):  # 100 ms chunks
            if self._cancelled:
                return
            if self.realtime:
                await asyncio.sleep(0.1)
            else:
                await asyncio.sleep(0)
            yield part

    async def cancel(self) -> None:
        self._cancelled = True

    async def close(self) -> None:
        self._cancelled = True
