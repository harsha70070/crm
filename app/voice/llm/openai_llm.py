"""OpenAI-compatible chat completions (Azure OpenAI, OpenAI or Sarvam), streamed over SSE."""
from __future__ import annotations

import json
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
                if delta.get("content"):
                    yield {"type": "text", "text": delta["content"]}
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
        return parse_json_loose(r.json()["choices"][0]["message"]["content"] or "")
