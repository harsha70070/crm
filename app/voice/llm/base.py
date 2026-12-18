"""LLM abstraction with streaming + tool calling.

Neutral message format used across the app:
  {"role": "user", "content": "..."}
  {"role": "assistant", "content": "...", "tool_calls": [{"id", "name", "arguments": {...}}]}
  {"role": "tool", "tool_call_id": "...", "name": "...", "content": "..."}

Stream events yielded by providers:
  {"type": "text", "text": "..."}
  {"type": "tool_call", "id": "...", "name": "...", "arguments": {...}}
"""
from __future__ import annotations

import json
import re
from typing import AsyncIterator, Protocol

LLMEvent = dict


class LLM(Protocol):
    name: str

    def stream(self, system: str, messages: list[dict], tools: list[dict],
               context: dict | None = None) -> AsyncIterator[LLMEvent]: ...

    async def complete_json(self, system: str, prompt: str, context: dict | None = None) -> dict: ...


def create_llm() -> "LLM":
    from app.config import settings

    p = settings.resolved_llm_provider
    if p in ("azure_openai", "openai", "sarvam"):
        from app.voice.llm.openai_llm import OpenAICompatibleLLM

        return OpenAICompatibleLLM(azure=(p == "azure_openai"), sarvam=(p == "sarvam"))
    if p == "anthropic":
        from app.voice.llm.anthropic_llm import AnthropicLLM

        return AnthropicLLM()
    from app.voice.llm.mock_llm import MockLLM

    return MockLLM()


def parse_json_loose(text: str) -> dict:
    """Extract the first JSON object from a model response."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.S)
    if fence:
        text = fence.group(1)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        return {}
    try:
        return json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return {}
