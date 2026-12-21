"""Hear only the caller: primary-speaker voice isolation + an adaptive level gate.

This is how the leading voice-agent platforms handle TVs, people talking nearby and street noise:
  1. Voice isolation model before speech-to-text (LiveKit / Vapi / Retell use Krisp BVC or ai-coustics Quail
     Voice Focus). We use ai-coustics Quail Voice Focus when AIC_SDK_LICENSE is set (free 30-day trial at
     developers.ai-coustics.com). It keeps the dominant, close-to-the-phone voice and removes other voices,
     TV and noise, on CPU, with about 30 ms delay.
  2. An adaptive level gate (the idea behind Vapi's "Fourier denoising"): once we know how loud the caller is,
     sound far quieter than them (a voice across the room, a TV) is turned down before speech-to-text, with a
     short hold so the quiet ends of the caller's own words are never cut.
If anything fails, audio passes through unchanged: the call never breaks because of this layer.
"""
from __future__ import annotations

import logging
import os
import threading
from collections import deque

import numpy as np

log = logging.getLogger("nestweb.isolation")

_MODEL = None
_MODEL_ERR = ""
_MODEL_LOCK = threading.Lock()
MODEL_DIR = os.getenv("AIC_MODEL_DIR", "/tmp/aic-models")
MODEL_IDS = [m for m in (os.getenv("AIC_MODEL", ""), "quail-vf-2.3-s-16khz", "quail-vf-2.2-s-16khz",
                         "quail-vf-2.1-s-16khz") if m]


def license_key() -> str:
    return os.getenv("AIC_SDK_LICENSE", "").strip()


def isolation_enabled() -> bool:
    return bool(license_key()) and os.getenv("VOICE_ISOLATION", "1").strip() not in ("0", "false", "no")


def load_model():
    """Download (first time) and load the Quail Voice Focus model. Returns the model or None."""
    global _MODEL, _MODEL_ERR
    if _MODEL is not None or not isolation_enabled():
        return _MODEL
    with _MODEL_LOCK:
        if _MODEL is not None:
            return _MODEL
        try:
            import aic_sdk as aic
        except Exception as e:  # package missing
            _MODEL_ERR = f"aic-sdk not installed: {e}"
            return None
        os.makedirs(MODEL_DIR, exist_ok=True)
        for mid in MODEL_IDS:
            try:
                path = aic.Model.download(mid, MODEL_DIR)
                _MODEL = aic.Model.from_file(path)
                _MODEL_ERR = ""
                log.info("voice isolation model ready: %s", mid)
                return _MODEL
            except Exception as e:
                _MODEL_ERR = f"{mid}: {e}"
                log.warning("voice isolation model %s unavailable: %s", mid, e)
        return None


_loading = False


def start_background_load() -> None:
    global _loading
    if _loading or _MODEL is not None or not isolation_enabled():
        return
    _loading = True

    def run():
        global _loading
        try:
            load_model()
        finally:
            _loading = False

    threading.Thread(target=run, name="aic-model-load", daemon=True).start()


def status() -> dict:
    if not license_key():
        return {"on": False, "provider": None, "detail": "Add AIC_SDK_LICENSE to turn on voice isolation."}
    if _MODEL is not None:
        return {"on": True, "provider": "ai-coustics Quail Voice Focus", "detail": "Hearing only the caller."}
    return {"on": False, "provider": "ai-coustics", "detail": _MODEL_ERR or "Model loads with the first call."}


class LevelGate:
    """Turn down audio that is far quieter than the caller's own voice (TV, people across the room).

    The caller's level is learned from their answers (set_caller_level). Until then nothing is changed.
    A 400 ms hold after any loud frame keeps the soft consonants and word endings of the caller intact."""

    def __init__(self, sample_rate: int, offset_db: float = 15.0, floor_gain: float = 0.12, hold_ms: int = 400):
        self.ratio = 10 ** (-offset_db / 20)  # -15 dB
        self.floor_gain = floor_gain           # quiet audio is attenuated (about -18 dB), not cut to silence
        self.hold_s = hold_ms / 1000
        self.caller_level: float | None = None
        self._open_until = 0.0
        self._t = 0.0
        self._rate = sample_rate
        self.enabled = os.getenv("LEVEL_GATE", "1").strip() not in ("0", "false", "no")

    def set_caller_level(self, level: float | None) -> None:
        self.caller_level = level

    def process(self, pcm16: bytes, rms: float) -> bytes:
        n = len(pcm16) // 2
        self._t += n / self._rate
        if not self.enabled or not self.caller_level:
            return pcm16
        if rms >= self.caller_level * self.ratio:
            self._open_until = self._t + self.hold_s
            return pcm16
        if self._t <= self._open_until:
            return pcm16
        a = np.frombuffer(pcm16[: n * 2], dtype=np.int16).astype(np.float32) * self.floor_gain
        return a.astype(np.int16).tobytes()


class VoiceIsolator:
    """Per-call ai-coustics enhancer running on its own thread. push() is called with 16-bit PCM frames;
    cleaned frames are handed to `out` (called back on the event loop). Falls back to pass-through on error."""

    def __init__(self, sample_rate: int, out, loop):
        self.rate = sample_rate
        self.out = out
        self.loop = loop
        self.active = False
        self._q: deque = deque()
        self._ev = threading.Event()
        self._stop = False
        self._buf = np.zeros(0, dtype=np.float32)
        self._enh = None
        self._block = 0
        model = _MODEL  # loaded in the background at startup; never block a call on a download
        if model is None:
            start_background_load()
            return
        try:
            import aic_sdk as aic

            self._enh = aic.Enhancer(model, license_key())
            cfg = aic.AudioConfig.optimal(model, sample_rate=sample_rate)
            self._enh.initialize(cfg)
            self._block = int(cfg.block_size)
            self.active = True
            threading.Thread(target=self._run, name="voice-isolation", daemon=True).start()
        except Exception as e:
            log.warning("voice isolation off for this call: %s", e)
            self._enh = None

    def push(self, pcm16: bytes) -> None:
        if not self.active:
            self.out(pcm16)
            return
        self._q.append(pcm16)
        self._ev.set()

    def _emit(self, pcm16: bytes) -> None:
        try:
            self.loop.call_soon_threadsafe(self.out, pcm16)
        except RuntimeError:  # loop closed: call is over
            self._stop = True

    def _run(self) -> None:
        while not self._stop:
            self._ev.wait(0.5)
            self._ev.clear()
            while self._q and not self._stop:
                raw = self._q.popleft()
                if not self.active:
                    self._emit(raw)
                    continue
                self._buf = np.concatenate([self._buf, np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0])
                out = []
                try:
                    while len(self._buf) >= self._block:
                        blk, self._buf = self._buf[: self._block], self._buf[self._block:]
                        out.append(self._enh.process(blk))
                except Exception as e:
                    log.warning("voice isolation failed mid-call, passing audio through: %s", e)
                    self.active = False
                    self._emit(raw)
                    continue
                if out:
                    y = np.clip(np.concatenate(out), -1.0, 1.0)
                    self._emit((y * 32767.0).astype(np.int16).tobytes())

    def close(self) -> None:
        self._stop = True
        self._ev.set()
        try:
            if self._enh is not None:
                self._enh.terminate_session()
        except Exception:
            pass
