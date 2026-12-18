"""First Sarvam AI call: text to speech (Bulbul v3) in Telugu, saved as a WAV file.

Run from the project folder:  python scripts/sarvam_first_call.py
Reads SARVAM_API_KEY from .env / the environment. The key is never printed.
"""
import base64
import io
import os
import sys
import wave
from pathlib import Path

from dotenv import load_dotenv
from sarvamai import SarvamAI

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
key = os.environ.get("SARVAM_API_KEY")
if not key:
    sys.exit("SARVAM_API_KEY is not set. Add it to .env in the project folder.")

client = SarvamAI(api_subscription_key=key)
text = "నమస్తే! నేను ప్రియ, NestWeb Demo Co. నుండి AI అసిస్టెంట్‌ని. మీతో రెండు నిమిషాలు మాట్లాడవచ్చా?"

response = client.text_to_speech.convert(
    text=text,
    language_code="te-IN",
    model="bulbul:v3",
    speaker="priya",
    speech_sample_rate=16000,
)

audio = base64.b64decode(response.audios[0])
out = ROOT / "sarvam_first_call_te.wav"
out.write_bytes(audio)
with wave.open(io.BytesIO(audio)) as w:
    seconds = w.getnframes() / w.getframerate()
    rate = w.getframerate()
print(f"OK  request_id={response.request_id}")
print(f"Saved {out.name}: {len(audio):,} bytes, {seconds:.1f} s of audio at {rate} Hz")
