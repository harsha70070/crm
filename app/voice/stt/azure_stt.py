"""Azure AI Speech streaming STT with *continuous* language identification.

Continuous LID lets the caller switch between English / Hindi / Telugu / Kannada
between sentences; each recognised phrase comes back tagged with its locale.
"""
from __future__ import annotations

import asyncio
import logging

from app.config import settings
from app.voice.languages import LANGUAGES, locale_to_lang
from app.voice.stt.base import TranscriptCallback

log = logging.getLogger("nestweb.stt.azure")


class AzureSTTStream:
    def __init__(self, sample_rate: int, languages: list[str], on_partial: TranscriptCallback,
                 on_final: TranscriptCallback):
        import azure.cognitiveservices.speech as speechsdk

        self._sdk = speechsdk
        self.sample_rate = sample_rate
        self._on_partial = on_partial
        self._on_final = on_final
        self._loop: asyncio.AbstractEventLoop | None = None

        locales = [LANGUAGES[l]["azure_locale"] for l in languages if l in LANGUAGES][:10]
        if len(locales) < 2:  # LID needs at least two candidates
            locales = ["en-IN", "hi-IN"] if not locales else locales + ["en-IN" if locales[0] != "en-IN" else "hi-IN"]

        # Continuous LID requires the v2 universal endpoint.
        endpoint = f"wss://{settings.azure_speech_region}.stt.speech.microsoft.com/speech/universal/v2"
        cfg = speechsdk.SpeechConfig(subscription=settings.azure_speech_key, endpoint=endpoint)
        cfg.set_property(speechsdk.PropertyId.SpeechServiceConnection_LanguageIdMode, "Continuous")
        # End-of-turn: how much silence closes a phrase. Main lever for response speed.
        cfg.set_property(speechsdk.PropertyId.Speech_SegmentationSilenceTimeoutMs,
                         str(settings.stt_segmentation_silence_ms))
        cfg.output_format = speechsdk.OutputFormat.Simple

        auto_detect = speechsdk.languageconfig.AutoDetectSourceLanguageConfig(languages=locales)
        fmt = speechsdk.audio.AudioStreamFormat(samples_per_second=sample_rate, bits_per_sample=16, channels=1)
        self._push = speechsdk.audio.PushAudioInputStream(stream_format=fmt)
        audio_cfg = speechsdk.audio.AudioConfig(stream=self._push)
        self._rec = speechsdk.SpeechRecognizer(speech_config=cfg, auto_detect_source_language_config=auto_detect,
                                               audio_config=audio_cfg)
        self._rec.recognizing.connect(self._recognizing)
        self._rec.recognized.connect(self._recognized)
        self._rec.canceled.connect(lambda evt: log.warning("Azure STT canceled: %s", evt.cancellation_details))

    def _lang_of(self, result) -> str | None:
        try:
            locale = self._sdk.AutoDetectSourceLanguageResult(result).language
        except Exception:
            locale = None
        return locale_to_lang(locale)

    def _dispatch(self, coro_fn, text: str, lang: str | None) -> None:
        if self._loop and text:
            self._loop.call_soon_threadsafe(lambda: asyncio.ensure_future(coro_fn(text, lang)))

    def _recognizing(self, evt) -> None:  # SDK thread
        self._dispatch(self._on_partial, evt.result.text, self._lang_of(evt.result))

    def _recognized(self, evt) -> None:  # SDK thread
        if evt.result.reason == self._sdk.ResultReason.RecognizedSpeech:
            self._dispatch(self._on_final, evt.result.text.strip(), self._lang_of(evt.result))

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        await self._loop.run_in_executor(None, lambda: self._rec.start_continuous_recognition_async().get())

    def push(self, pcm16: bytes) -> None:
        self._push.write(pcm16)

    async def stop(self) -> None:
        try:
            self._push.close()
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, lambda: self._rec.stop_continuous_recognition_async().get())
        except Exception as e:  # pragma: no cover
            log.debug("stt stop: %s", e)
