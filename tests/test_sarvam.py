"""Sarvam AI provider: protocol helpers, provider selection, and a full voice call against a fake Sarvam."""
import base64
import importlib
import io
import json
import wave

import pytest


def _settings(monkeypatch, **env):
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    import app.config as cfg
    return cfg.Settings()


def test_provider_resolution(monkeypatch):
    s = _settings(monkeypatch, SARVAM_API_KEY="k", AZURE_SPEECH_KEY="", LLM_PROVIDER="auto", TTS_PROVIDER="auto", STT_PROVIDER="auto")
    assert (s.resolved_stt_provider, s.resolved_tts_provider, s.resolved_llm_provider) == ("sarvam", "sarvam", "sarvam")
    assert s.voice_ready
    s = _settings(monkeypatch, SARVAM_API_KEY="", AZURE_SPEECH_KEY="", STT_PROVIDER="auto")
    assert s.resolved_stt_provider == "none" and not s.voice_ready
    s = _settings(monkeypatch, SARVAM_API_KEY="k", AZURE_SPEECH_KEY="a", AZURE_SPEECH_REGION="centralindia", STT_PROVIDER="sarvam")
    assert s.resolved_stt_provider == "sarvam"


def test_stt_message_parsing():
    from app.voice.stt.sarvam_stt import parse_message
    assert parse_message(json.dumps({"type": "transcript.final", "text": " నమస్తే ", "language": "te-IN"})) == ("final", "నమస్తే", "te-IN")
    assert parse_message(json.dumps({"type": "transcript.partial", "data": {"transcript": "hel", "language_code": "en-IN"}})) == ("partial", "hel", "en-IN")
    assert parse_message(json.dumps({"type": "error", "message": "bad", "is_fatal": False}))[0] == "warning"
    assert parse_message(json.dumps({"type": "vad.speech_start"})) is None
    assert parse_message("not json") is None


def test_stt_url_and_language_filter(monkeypatch):
    from app.voice.stt import sarvam_stt
    url = sarvam_stt.realtime_url(8000)
    assert url.startswith("wss://api.sarvam.ai/speech-to-text-realtime/ws?") and "language_code=auto" in url and "sample_rate=8000" in url

    async def nop(*a):
        return None
    s = sarvam_stt.SarvamSTTStream(16000, ["en", "te"], nop, nop)
    assert s._lang("te-IN") == "te" and s._lang("ta-IN") is None and s._lang("kn-IN") is None
    s.push(b"\x00" * 3300)  # 100 ms at 16 kHz = 3200 bytes -> one frame queued, 100 bytes buffered
    assert s._queue.qsize() == 1 and len(s._buf) == 100


def test_tts_request_and_wav(monkeypatch):
    monkeypatch.setenv("SARVAM_VOICE_STYLE", "native")  # per-language voices
    from app.voice.tts.sarvam_tts import build_request, wav_to_pcm16
    body = build_request("ನಮಸ್ಕಾರ", "kn", "kn-IN-SapnaNeural", 8000)
    assert body["language_code"] == "kn-IN" and body["speech_sample_rate"] == 8000 and body["speaker"] == "ishita"  # native Kannada pick
    assert build_request("hi", "en", "anushka", 16000)["speaker"] == "anushka"
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\x01\x00" * 800)
    pcm, rate = wav_to_pcm16(buf.getvalue())
    assert rate == 8000 and len(pcm) == 1600


def test_full_voice_call_through_sarvam(monkeypatch):
    monkeypatch.setenv("SARVAM_VOICE_STYLE", "native")  # per-language voices
    """Starts a fake Sarvam and the app, places a browser voice call, checks STT, TTS, LLM, language switch and report."""
    import tests.e2e_sarvam as e2e
    assert e2e.main() == 0


def test_think_filter_and_reasoning_off(monkeypatch):
    from app.voice.llm.openai_llm import OpenAICompatibleLLM, ThinkFilter, strip_think
    f = ThinkFilter()
    out = "".join(f.feed(c) for c in ["Hi", " <thi", "nk>plan the reply", "</thi", "nk>there"])
    assert out == "Hi there"
    assert strip_think("<think>x</think> {\"a\": 1}") == '{"a": 1}'
    monkeypatch.setenv("SARVAM_API_KEY", "k")
    llm = OpenAICompatibleLLM(sarvam=True)
    body = llm._body(messages=[])
    assert "reasoning_effort" in body and body["reasoning_effort"] is None


def test_cloned_voice_streams_pcm_and_falls_back(monkeypatch):
    import asyncio

    import httpx

    from app.config import settings
    from app.voice.tts import sarvam_tts as st

    monkeypatch.setattr(settings, "sarvam_api_key", "k")
    pcm = (b"\x10\x00" * 22050)  # one second at 22.05 kHz
    seen = {}

    def handler(req: httpx.Request):
        if req.url.path.endswith("/voices/clone/stream"):
            seen["form"] = req.content
            return httpx.Response(200, content=pcm, headers={"content-type": "audio/pcm"})
        return httpx.Response(500)

    tts = st.SarvamTTS(sample_rate=16000)
    tts._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    out = asyncio.run(_collect(tts.stream("ನಮಸ್ಕಾರ", "kn", "clone:svc-abc")))
    assert b"svc-abc" in seen["form"] and b"kn-IN" in seen["form"] and b"linear16" in seen["form"]
    assert abs(len(out) - 16000 * 2) < 400  # resampled to 16 kHz

    def broken(req: httpx.Request):  # cloning down: the line is still spoken, in the stock voice
        if req.url.path.endswith("/voices/clone/stream"):
            return httpx.Response(503, json={"error": {"message": "busy"}})
        import base64, io, wave
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 1600)
        return httpx.Response(200, json={"audios": [base64.b64encode(buf.getvalue()).decode()]})

    tts2 = st.SarvamTTS(sample_rate=16000)
    tts2._client = httpx.AsyncClient(transport=httpx.MockTransport(broken))
    assert len(asyncio.run(_collect(tts2.stream("ನಮಸ್ಕಾರ", "kn", "clone:svc-abc")))) == 3200


async def _collect(gen):
    return b"".join([p async for p in gen])
