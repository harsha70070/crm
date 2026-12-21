"""Central configuration, read from environment variables (or a .env file).

Every external provider is optional. When a key is missing the app falls back to
a built-in mock, so the whole product runs as a demo with zero accounts.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except Exception:  # pragma: no cover - dotenv is optional
    pass


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    v = _env(name, "1" if default else "0").lower()
    return v in ("1", "true", "yes", "on")


@dataclass
class Settings:
    # ---- App ----
    app_name: str = field(default_factory=lambda: _env("APP_NAME", "NestWeb CRM"))
    public_base_url: str = field(default_factory=lambda: _env("PUBLIC_BASE_URL", "http://localhost:8000"))
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///./nestweb.db"))
    admin_token: str = field(default_factory=lambda: _env("ADMIN_TOKEN"))  # empty = no auth (local dev only!)
    # Username + password sign-in (Cloudflare Secrets). With these set, the dashboard shows a normal login page.
    admin_username: str = field(default_factory=lambda: _env("ADMIN_USERNAME") or "admin")
    admin_password: str = field(default_factory=lambda: _env("ADMIN_PASSWORD"))
    seed_demo_data: bool = field(default_factory=lambda: _env_bool("SEED_DEMO_DATA", True))
    timezone: str = field(default_factory=lambda: _env("TIMEZONE", "Asia/Kolkata"))

    # ---- Azure AI Speech (STT + TTS) ----
    azure_speech_key: str = field(default_factory=lambda: _env("AZURE_SPEECH_KEY"))
    azure_speech_region: str = field(default_factory=lambda: _env("AZURE_SPEECH_REGION", "centralindia"))
    # How long a pause (ms) ends a user's turn. Lower = snappier, higher = fewer cut-offs.
    stt_segmentation_silence_ms: int = field(default_factory=lambda: _env_int("STT_SEGMENTATION_SILENCE_MS", 500))

    # ---- LLM ----
    # one of: mock | azure_openai | openai | anthropic
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "auto"))
    azure_openai_endpoint: str = field(default_factory=lambda: _env("AZURE_OPENAI_ENDPOINT"))
    azure_openai_key: str = field(default_factory=lambda: _env("AZURE_OPENAI_KEY"))
    azure_openai_deployment: str = field(default_factory=lambda: _env("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini"))
    azure_openai_api_version: str = field(default_factory=lambda: _env("AZURE_OPENAI_API_VERSION", "2024-10-21"))
    openai_api_key: str = field(default_factory=lambda: _env("OPENAI_API_KEY"))
    openai_model: str = field(default_factory=lambda: _env("OPENAI_MODEL", "gpt-4o-mini"))
    openai_base_url: str = field(default_factory=lambda: _env("OPENAI_BASE_URL", "https://api.openai.com/v1"))
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY"))
    anthropic_model: str = field(default_factory=lambda: _env("ANTHROPIC_MODEL", "claude-haiku-5-5"))

    # ---- Optional: Sarvam AI TTS (alternative Indian-language voices) ----
    sarvam_api_key: str = field(default_factory=lambda: _env("SARVAM_API_KEY"))
    share_secret: str = field(default_factory=lambda: _env("SHARE_SECRET"))  # signs "talk to our AI" links
    public_call_max_concurrent: int = field(default_factory=lambda: _env_int("PUBLIC_CALL_MAX_CONCURRENT", 3))
    public_call_daily_limit: int = field(default_factory=lambda: _env_int("PUBLIC_CALL_DAILY_LIMIT", 100))
    stt_provider: str = field(default_factory=lambda: _env("STT_PROVIDER", "auto"))  # auto | azure | sarvam
    sarvam_base_url: str = field(default_factory=lambda: _env("SARVAM_BASE_URL", "https://api.sarvam.ai"))
    sarvam_stt_model: str = field(default_factory=lambda: _env("SARVAM_STT_MODEL"))  # empty = Sarvam's default
    sarvam_tts_model: str = field(default_factory=lambda: _env("SARVAM_TTS_MODEL", "bulbul:v3"))
    sarvam_tts_speaker: str = field(default_factory=lambda: _env("SARVAM_TTS_SPEAKER", "priya"))
    sarvam_tts_pace: float = field(default_factory=lambda: float(_env("SARVAM_TTS_PACE", "1.1") or 1.0))
    sarvam_llm_model: str = field(default_factory=lambda: _env("SARVAM_LLM_MODEL", "sarvam-105b-conversations"))
    tts_provider: str = field(default_factory=lambda: _env("TTS_PROVIDER", "auto"))  # auto | azure | sarvam | mock

    # ---- Telephony ----
    # one of: demo | exotel | twilio
    telephony_provider: str = field(default_factory=lambda: _env("TELEPHONY_PROVIDER", "demo"))
    exotel_sid: str = field(default_factory=lambda: _env("EXOTEL_SID"))
    exotel_api_key: str = field(default_factory=lambda: _env("EXOTEL_API_KEY"))
    exotel_api_token: str = field(default_factory=lambda: _env("EXOTEL_API_TOKEN"))
    exotel_subdomain: str = field(default_factory=lambda: _env("EXOTEL_SUBDOMAIN", "api.in.exotel.com"))
    exotel_caller_id: str = field(default_factory=lambda: _env("EXOTEL_CALLER_ID"))  # your ExoPhone
    exotel_app_id: str = field(default_factory=lambda: _env("EXOTEL_APP_ID"))  # App Bazaar flow with Voicebot applet
    # Audio the Voicebot applet streams: "pcm16" (raw/slin 16-bit 8 kHz, classic default) or "mulaw"
    exotel_media_format: str = field(default_factory=lambda: _env("EXOTEL_MEDIA_FORMAT", "pcm16"))
    twilio_account_sid: str = field(default_factory=lambda: _env("TWILIO_ACCOUNT_SID"))
    twilio_auth_token: str = field(default_factory=lambda: _env("TWILIO_AUTH_TOKEN"))
    twilio_from_number: str = field(default_factory=lambda: _env("TWILIO_FROM_NUMBER"))

    # ---- Call behaviour ----
    max_call_seconds: int = field(default_factory=lambda: _env_int("MAX_CALL_SECONDS", 420))
    silence_reprompt_seconds: int = field(default_factory=lambda: _env_int("SILENCE_REPROMPT_SECONDS", 10))
    filler_after_ms: int = field(default_factory=lambda: _env_int("FILLER_AFTER_MS", 1500))
    # Say "AI assistant" in the greeting itself. Off by default: Priya introduces herself by name like a person,
    # and always answers honestly if asked whether she is an AI. Turn on (1) if your rules require it up front.
    disclose_ai_in_greeting: bool = field(default_factory=lambda: os.getenv("DISCLOSE_AI_IN_GREETING", "0").strip() in ("1", "true", "yes"))
    # on_request: change language only when the caller asks (the agent offers once if they clearly speak another one).
    # auto: follow whatever language the caller speaks.
    language_switch: str = field(default_factory=lambda: (os.getenv("LANGUAGE_SWITCH", "on_request").strip().lower() or "on_request"))
    # Ask the speech service to ignore short or weak sounds (horns, road noise). Set 0 to turn off.
    stt_noise_filter: bool = field(default_factory=lambda: os.getenv("STT_NOISE_FILTER", "1").strip() not in ("0", "false", "no"))
    redact_pii: bool = field(default_factory=lambda: _env_bool("REDACT_PII", False))
    outbound_webhook_url: str = field(default_factory=lambda: _env("OUTBOUND_WEBHOOK_URL"))

    # ---- Derived helpers ----
    @property
    def azure_speech_enabled(self) -> bool:
        return bool(self.azure_speech_key and self.azure_speech_region)

    @property
    def resolved_llm_provider(self) -> str:
        p = self.llm_provider.lower()
        if p and p != "auto":
            return p
        if self.azure_openai_key and self.azure_openai_endpoint:
            return "azure_openai"
        if self.anthropic_api_key:
            return "anthropic"
        if self.openai_api_key:
            return "openai"
        if self.sarvam_api_key:
            return "sarvam"
        return "mock"

    @property
    def resolved_stt_provider(self) -> str:
        """Who listens to the caller: azure | sarvam | none."""
        p = self.stt_provider.lower()
        if p == "azure" and self.azure_speech_enabled:
            return "azure"
        if p == "sarvam" and self.sarvam_api_key:
            return "sarvam"
        if p not in ("", "auto", "azure", "sarvam"):
            return "none"
        if self.azure_speech_enabled:
            return "azure"
        if self.sarvam_api_key:
            return "sarvam"
        return "none"

    @property
    def voice_ready(self) -> bool:
        return self.resolved_stt_provider != "none"

    @property
    def resolved_tts_provider(self) -> str:
        p = self.tts_provider.lower()
        if p and p != "auto":
            return p
        if self.azure_speech_enabled:
            return "azure"
        if self.sarvam_api_key:
            return "sarvam"
        return "mock"

    @property
    def ws_base_url(self) -> str:
        u = self.public_base_url
        if u.startswith("https://"):
            return "wss://" + u[len("https://"):]
        if u.startswith("http://"):
            return "ws://" + u[len("http://"):]
        return u


settings = Settings()


def reload_settings() -> Settings:
    """Re-read env (used by tests)."""
    global settings
    settings = Settings()
    return settings
