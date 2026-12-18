"""Audio helpers: G.711 mu-law <-> PCM16, simple resampling, energy VAD.

Python 3.13 removed `audioop`, so this is implemented with numpy.
All PCM here is little-endian signed 16-bit mono.
"""
from __future__ import annotations

import numpy as np

_BIAS = 0x84
_CLIP = 32635


def _build_ulaw_decode_table() -> np.ndarray:
    table = np.zeros(256, dtype=np.int16)
    for i in range(256):
        u = ~i & 0xFF
        sign = u & 0x80
        exponent = (u >> 4) & 0x07
        mantissa = u & 0x0F
        sample = ((mantissa << 3) + _BIAS) << exponent
        sample -= _BIAS
        table[i] = -sample if sign else sample
    return table


_ULAW_DECODE = _build_ulaw_decode_table()


def ulaw_to_pcm16(data: bytes) -> bytes:
    idx = np.frombuffer(data, dtype=np.uint8)
    return _ULAW_DECODE[idx].astype("<i2").tobytes()


def pcm16_to_ulaw(data: bytes) -> bytes:
    pcm = np.frombuffer(data, dtype="<i2").astype(np.int32)
    sign = np.where(pcm < 0, 0x80, 0x00)
    mag = np.minimum(np.abs(pcm), _CLIP) + _BIAS
    exponent = np.floor(np.log2(np.maximum(mag, 1))).astype(np.int32) - 7
    exponent = np.clip(exponent, 0, 7)
    mantissa = (mag >> (exponent + 3)) & 0x0F
    ulaw = ~(sign | (exponent << 4) | mantissa) & 0xFF
    return ulaw.astype(np.uint8).tobytes()


def resample_pcm16(data: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linear-interpolation resampler. Good enough for 8k<->16k speech."""
    if src_rate == dst_rate or not data:
        return data
    x = np.frombuffer(data, dtype="<i2").astype(np.float32)
    n_out = int(round(len(x) * dst_rate / src_rate))
    if n_out <= 0:
        return b""
    src_idx = np.linspace(0, len(x) - 1, n_out)
    y = np.interp(src_idx, np.arange(len(x)), x)
    return np.clip(y, -32768, 32767).astype("<i2").tobytes()


def rms(data: bytes) -> float:
    if not data:
        return 0.0
    x = np.frombuffer(data, dtype="<i2").astype(np.float32)
    return float(np.sqrt(np.mean(x * x))) if len(x) else 0.0


def silence(ms: int, rate: int = 8000) -> bytes:
    return b"\x00\x00" * int(rate * ms / 1000)


def tone(ms: int, rate: int = 8000, freq: float = 440.0, volume: float = 0.15) -> bytes:
    t = np.arange(int(rate * ms / 1000)) / rate
    y = (np.sin(2 * np.pi * freq * t) * 32767 * volume).astype("<i2")
    return y.tobytes()


def chunk(data: bytes, size: int) -> list[bytes]:
    return [data[i : i + size] for i in range(0, len(data), size)]


class EnergyVAD:
    """Tiny voice-activity detector used for barge-in when no streaming STT partials are available."""

    def __init__(self, threshold: float = 700.0, min_speech_ms: int = 160, rate: int = 8000):
        self.threshold = threshold
        self.min_speech_ms = min_speech_ms
        self.rate = rate
        self._speech_ms = 0.0

    def feed(self, pcm: bytes) -> bool:
        """Returns True once sustained speech is detected."""
        ms = len(pcm) / 2 / self.rate * 1000
        if rms(pcm) > self.threshold:
            self._speech_ms += ms
        else:
            self._speech_ms = max(0.0, self._speech_ms - ms)
        return self._speech_ms >= self.min_speech_ms

    def reset(self) -> None:
        self._speech_ms = 0.0
