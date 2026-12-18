"""Streaming speech-to-text interface."""
from __future__ import annotations

from typing import Awaitable, Callable, Protocol

# (text, lang_code or None)
TranscriptCallback = Callable[[str, "str | None"], Awaitable[None]]


class STTStream(Protocol):
    sample_rate: int

    async def start(self) -> None: ...

    def push(self, pcm16: bytes) -> None:
        """Feed raw PCM16 mono audio at `sample_rate`."""

    async def stop(self) -> None: ...


def create_stt(sample_rate: int, languages: list[str], on_partial: TranscriptCallback, on_final: TranscriptCallback):
    from app.config import settings

    provider = settings.resolved_stt_provider
    if provider == "azure":
        from app.voice.stt.azure_stt import AzureSTTStream

        return AzureSTTStream(sample_rate, languages, on_partial, on_final)
    if provider == "sarvam":
        from app.voice.stt.sarvam_stt import SarvamSTTStream

        return SarvamSTTStream(sample_rate, languages, on_partial, on_final)
    raise RuntimeError(
        "Voice calls need a speech-to-text provider. Set SARVAM_API_KEY (easiest, see docs/SETUP_SARVAM.md) "
        "or AZURE_SPEECH_KEY and AZURE_SPEECH_REGION (docs/SETUP_AZURE.md). Text simulator and demo calls work without it."
    )
