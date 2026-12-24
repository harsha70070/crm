"""Streaming text-to-speech interface."""
from __future__ import annotations

from typing import AsyncIterator, Protocol


class TTSEngine(Protocol):
    sample_rate: int

    async def warmup(self) -> None: ...

    def stream(self, text: str, lang: str, voice: str, rate: str = "+0%") -> AsyncIterator[bytes]:
        """Yield PCM16 mono chunks at `sample_rate` as soon as they are synthesised."""

    async def cancel(self) -> None: ...

    async def close(self) -> None: ...


def create_tts(sample_rate: int):
    from app.config import settings

    provider = settings.resolved_tts_provider
    from app.voice.tts.cartesia_tts import cartesia_enabled

    if cartesia_enabled() and provider in ("sarvam", "cartesia"):
        from app.voice.tts.cartesia_tts import CartesiaTTS

        return CartesiaTTS(sample_rate)  # premium native voices; Sarvam fills any gaps
    if provider == "azure":
        from app.voice.tts.azure_tts import AzureTTS

        return AzureTTS(sample_rate)
    if provider == "sarvam":
        from app.voice.tts.sarvam_tts import SarvamTTS

        return SarvamTTS(sample_rate)
    from app.voice.tts.mock_tts import MockTTS

    return MockTTS(sample_rate)
