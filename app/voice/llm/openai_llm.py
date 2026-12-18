"""OpenAI-compatible chat completions (Azure OpenAI, OpenAI or Sarvam), streamed over SSE."""
from __future__ import annotations

import json
import re
import logging
from typing import AsyncIterator

import httpx

from app.config import settings
from app.voice.llm.base import parse_json_loose

log = logging.getLogger("nestweb.llm.openai")


def to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        if m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        elif m["role"] == "assistant" and m.get("tool_calls"):
            out.append({
                "role": "assistant",
                "content": m.get("content") or None,
                "tool_calls": [
                    {"id": tc["id"], "type": "function",
                     "function": {"name": tc["name"], "arguments": json.dumps(tc["arguments"], ensure_ascii=False)}}
                    for tc in m["tool_calls"]
                ],
            })
        else:
            out.append({"role": m["role"], "content": m.get("content", "")})
    return out


def to_openai_tools(tools: list[dict]) -> list[dict]:
    return [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                              "parameters": t["parameters"]}} for t in tools]


THINK_RE = re.compile(r"<think>.*?(</think>|$)", re.S)


def strip_think(text: str) -> str:
    return THINK_RE.sub("", text).strip()


class ThinkFilter:
    """Drops <think>...</think> blocks from streamed text, even when the tags arrive split across chunks."""

    def __init__(self):
        self.inside = False
        self.buf = ""

    def feed(self, text: str) -> str:
        self.buf += text
        out = ""
        while self.buf:
            if self.inside:
                end = self.buf.find("</think>")
                if end < 0:
                    self.buf = self.buf[-8:]
                    return out
                self.buf = self.buf[end + 8:]
                self.inside = False
            else:
                start = self.buf.find("<think>")
                if start < 0:
                    keep = 0  # hold back a possible partial "<think" at the end
                    for n in range(min(6, len(self.buf)), 0, -1):
                        if "<think>".startswith(self.buf[-n:]):
                            keep = n
                            break
                    out += self.buf[:len(self.buf) - keep]
                    self.buf = self.buf[len(self.buf) - keep:]
                    return out
                out += self.buf[:start]
                self.buf = self.buf[start + 7:]
                self.inside = True
        return out


class OpenAICompatibleLLM:
    def __init__(self, azure: bool = False, sarvam: bool = False):
        self.azure = azure
        self.sarvam = sarvam
        self.name = "azure_openai" if azure else "sarvam" if sarvam else "openai"
        if sarvam:
            # Sarvam's chat API is OpenAI-compatible, with tool calling. Docs: docs.sarvam.ai/api-reference/chat
            self.url = settings.sarvam_base_url.rstrip("/") + "/v1/chat/completions"
            self.headers = {"api-subscription-key": settings.sarvam_api_key}
            self.model = settings.sarvam_llm_model
        elif azure:
            base = settings.azure_openai_endpoint.rstrip("/")
            self.url = (f"{base}/openai/deployments/{settings.azure_openai_deployment}/chat/completions"
                        f"?api-version={settings.azure_openai_api_version}")
            self.headers = {"api-key": settings.azure_openai_key}
            self.model = None
        else:
            self.url = settings.openai_base_url.rstrip("/") + "/chat/completions"
            self.headers = {"Authorization": f"Bearer {settings.openai_api_key}"}
            self.model = settings.openai_model
        self.client = httpx.AsyncClient(timeout=httpx.Timeout(30, connect=5))

    def _body(self, **kw) -> dict:
        body = dict(kw)
        if self.model:
            body["model"] = self.model
        if self.sarvam:
            # sarvam-105b "thinks" before answering by default; on a phone call that is silence. null turns it off
            # (the -conversations model never thinks and ignores this).
            body["reasoning_effort"] = None
        return body

    async def stream(self, system: str, messages: list[dict], tools: list[dict],
                     context: dict | None = None) -> AsyncIterator[dict]:
        body = self._body(messages=to_openai_messages(system, messages), stream=True, temperature=0.6,
                          max_tokens=220)
        if tools:
            body["tools"] = to_openai_tools(tools)
            if self.sarvam:
                body["tool_choice"] = "auto"
        pending: dict[int, dict] = {}
        think = ThinkFilter()
        async with self.client.stream("POST", self.url, headers=self.headers, json=body) as r:
            if r.status_code >= 400:
                detail = (await r.aread()).decode(errors="ignore")[:500]
                raise RuntimeError(f"LLM error {r.status_code}: {detail}")
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if not chunk.get("choices"):
                    continue
                delta = chunk["choices"][0].get("delta") or {}
                if delta.get("content"):  # reasoning_content (hidden thinking) is ignored on purpose
                    text = think.feed(delta["content"])
                    if text:
                        yield {"type": "text", "text": text}
                for tc in delta.get("tool_calls") or []:
                    slot = pending.setdefault(tc.get("index", 0), {"id": "", "name": "", "args": ""})
                    if tc.get("id"):
                        slot["id"] = tc["id"]
                    fn = tc.get("function") or {}
                    if fn.get("name"):
                        slot["name"] = fn["name"]
                    if fn.get("arguments"):
                        slot["args"] += fn["arguments"]
        for slot in pending.values():
            try:
                args = json.loads(slot["args"] or "{}")
            except json.JSONDecodeError:
                args = {}
            yield {"type": "tool_call", "id": slot["id"] or f"call_{slot['name']}", "name": slot["name"],
                   "arguments": args}

    async def complete_json(self, system: str, prompt: str, context: dict | None = None) -> dict:
        body = self._body(messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
                          temperature=0.1, max_tokens=900, response_format={"type": "json_object"})
        r = await self.client.post(self.url, headers=self.headers, json=body)
        if r.status_code in (400, 422) and "response_format" in body:  # model without JSON mode: ask in the prompt only
            body.pop("response_format")
            r = await self.client.post(self.url, headers=self.headers, json=body)
        r.raise_for_status()
        return parse_json_loose(strip_think(r.json()["choices"][0]["message"]["content"] or ""))
