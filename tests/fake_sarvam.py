"""A stand-in for api.sarvam.ai used by tests/e2e_sarvam.py.

It speaks the same protocol as Sarvam's realtime STT WebSocket, text-to-speech REST and chat-completions
(SSE, with tool calls), with scripted answers. The caller starts in English and switches to Telugu,
so the test proves language switching works through the Sarvam path. Run: uvicorn tests.fake_sarvam:app
"""
from __future__ import annotations

import base64
import io
import json
import math
import struct
import wave

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse

KEY = "test-key"
app = FastAPI()
SEEN: dict = {"stt_query": None, "tts": [], "llm": []}

# What the "customer" says, one utterance per ~1.6 s of audio received.
SCRIPT = [
    ("Hello, yes, tell me.", "en-IN"),
    ("నాకు తెలుగులో మాట్లాడండి", "te-IN"),
    ("మాకు బట్టల షాప్ ఉంది, హైదరాబాద్ లో", "te-IN"),
    ("సరే, వచ్చే వారం డెమో పెట్టండి. బై", "te-IN"),
]


@app.get("/seen")
def seen():
    return SEEN


@app.websocket("/speech-to-text-realtime/ws")
async def stt(ws: WebSocket):
    if ws.headers.get("api-subscription-key") != KEY:
        await ws.close(code=4401)
        return
    SEEN["stt_query"] = dict(ws.query_params)
    await ws.accept()
    rate = int(ws.query_params.get("sample_rate", "16000"))
    per_utt = int(rate * 2 * 1.6)
    got, idx = 0, 0
    await ws.send_text(json.dumps({"type": "session.begin"}))
    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break
            if msg.get("bytes"):
                got += len(msg["bytes"])
                if idx < len(SCRIPT) and got >= per_utt * (idx + 1):
                    text, lang = SCRIPT[idx]
                    await ws.send_text(json.dumps({"type": "vad.speech_start"}))
                    await ws.send_text(json.dumps({"type": "transcript.partial", "text": text[: max(1, len(text) // 2)], "language": lang}))
                    await ws.send_text(json.dumps({"type": "transcript.final", "text": text, "language": lang,
                                                   "language_confidence": 0.97, "utterance_idx": idx}))
                    idx += 1
            elif msg.get("text"):
                if json.loads(msg["text"]).get("event") == "end":
                    await ws.send_text(json.dumps({"type": "session.end", "audio_duration_s": got / (rate * 2)}))
                    await ws.close()
                    break
    except WebSocketDisconnect:
        pass


def _wav(rate: int, ms: int = 250) -> bytes:
    n = rate * ms // 1000
    frames = b"".join(struct.pack("<h", int(3000 * math.sin(2 * math.pi * 220 * i / rate))) for i in range(n))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(frames)
    return buf.getvalue()


@app.post("/text-to-speech")
async def tts(req: Request):
    if req.headers.get("api-subscription-key") != KEY:
        return JSONResponse({"error": "bad key"}, status_code=403)
    body = await req.json()
    SEEN["tts"].append({k: body.get(k) for k in ("language_code", "model", "speaker", "speech_sample_rate")} | {"text": body["text"][:60]})
    return {"request_id": "x", "audios": [base64.b64encode(_wav(int(body.get("speech_sample_rate", 22050)))).decode()]}


def _sse(chunks):
    async def gen():
        for c in chunks:
            yield "data: " + json.dumps(c, ensure_ascii=False) + "\n\n"
        yield "data: [DONE]\n\n"
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.post("/v1/chat/completions")
async def chat(req: Request):
    if req.headers.get("api-subscription-key") != KEY:
        return JSONResponse({"error": "bad key"}, status_code=403)
    body = await req.json()
    msgs = body["messages"]
    SEEN["llm"].append({"model": body.get("model"), "stream": body.get("stream"), "tools": len(body.get("tools") or []),
                        "last": str(msgs[-1].get("content"))[:80]})
    if not body.get("stream"):  # post-call analysis (JSON mode)
        return {"choices": [{"message": {"role": "assistant", "content": json.dumps({
            "outcome": "qualified", "summary": "Clothing store owner in Hyderabad, spoke Telugu, booked a demo for next week.",
            "lead_score": 88, "sentiment": "positive", "next_step": "Run the demo next week.",
            "extracted": {"business_type": "Clothing store", "city": "Hyderabad", "interest_level": "high"}})}}]}
    users = [m for m in msgs if m["role"] == "user"]
    last = str(users[-1]["content"]) if users else ""
    if msgs[-1]["role"] == "tool":
        return _sse([{"choices": [{"delta": {"content": "సరే."}}]}])
    if "బై" in last:
        return _sse([
            {"choices": [{"delta": {"content": "ధన్యవాదాలు! వచ్చే వారం కలుద్దాం."}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                                                     "function": {"name": "end_call", "arguments": ""}}]}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "function": {"arguments": "{\"outcome\": \"qualified\"}"}}]}}]},
        ])
    if any("\u0c00" <= ch <= "\u0c7f" for ch in last):
        reply = "తప్పకుండా. మీ వ్యాపారం ఏమిటి, ఏ నగరంలో ఉంది?"
    else:
        reply = "Great. What kind of business do you run?"
    return _sse([{"choices": [{"delta": {"content": reply[:10]}}]}, {"choices": [{"delta": {"content": reply[10:]}}]}])
