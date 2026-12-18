"""Anthropic Claude Messages API, streamed over SSE."""
from __future__ import annotations

import json
from typing import AsyncIterator

import httpx

from app.config import settings
from app.voice.llm.base import parse_json_loose

API_URL = "https://api.anthropic.com/v1/messages"


def to_anthropic_messages(messages: list[dict]) -> list[dict]:
    """Anthropic wants tool results inside a *user* turn and strictly alternating roles."""
    out: list[dict] = []

    def add(role: str, block: dict) -> None:
        if out and out[-1]["role"] == role:
            out[-1]["content"].append(block)
        else:
            out.append({"role": role, "content": [block]})

    for m in messages:
        if m["role"] == "tool":
            add("user", {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]})
        elif m["role"] == "assistant":
            if m.get("content"):
                add("assistant", {"type": "text", "text": m["content"]})
            for tc in m.get("tool_calls") or []:
                add("assistant", {"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc["arguments"]})
        else:
            add("user", {"type": "text", "text": m.get("content") or "..."})
    if out and out[0]["role"] != "user":
        out.insert(0, {"role": "user", "content": [{"type": "text", "text": "(call connected)"}]})
    return out


class AnthropicLLM:
    name = "anthropic"

    def __init__(self):
        self.headers = {"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01",
                        "content-type": "application/json"}
        self.model = settings.anthropic_model
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5))

    async def stream(self, system: str, messages: list[dict], tools: list[dict],
                     context: dict | None = None) -> AsyncIterator[dict]:
        body = {"model": self.model, "system": system, "max_tokens": 300, "temperature": 0.6, "stream": True,
                "messages": to_anthropic_messages(messages)}
        if tools:
            body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                             for t in tools]
        blocks: dict[int, dict] = {}
        async with self.client.stream("POST", API_URL, headers=self.headers, json=body) as r:
            if r.status_code >= 400:
                detail = (await r.aread()).decode(errors="ignore")[:500]
                raise RuntimeError(f"LLM error {r.status_code}: {detail}")
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                try:
                    ev = json.loads(line[5:].strip())
                except json.JSONDecodeError:
                    continue
                t = ev.get("type")
                if t == "content_block_start":
                    cb = ev["content_block"]
                    blocks[ev["index"]] = {"type": cb["type"], "id": cb.get("id"), "name": cb.get("name"), "json": ""}
                elif t == "content_block_delta":
                    d = ev["delta"]
                    if d.get("type") == "text_delta":
                        yield {"type": "text", "text": d["text"]}
                    elif d.get("type") == "input_json_delta":
                        blocks[ev["index"]]["json"] += d.get("partial_json", "")
                elif t == "content_block_stop":
                    b = blocks.get(ev["index"])
                    if b and b["type"] == "tool_use":
                        try:
                            args = json.loads(b["json"] or "{}")
                        except json.JSONDecodeError:
                            args = {}
                        yield {"type": "tool_call", "id": b["id"], "name": b["name"], "arguments": args}

    async def complete_json(self, system: str, prompt: str, context: dict | None = None) -> dict:
        body = {"model": self.model, "system": system, "max_tokens": 1000, "temperature": 0.1,
                "messages": [{"role": "user", "content": prompt}]}
        r = await self.client.post(API_URL, headers=self.headers, json=body)
        r.raise_for_status()
        text = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
        return parse_json_loose(text)
