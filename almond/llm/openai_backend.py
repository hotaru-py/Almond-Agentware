"""OpenAI-compatible backend (Chat Completions): OpenAI, Ollama, LM Studio, OpenRouter, Groq, ...

Uses json_schema structured outputs where the server supports them, and falls back to
"JSON in the prompt" for servers that reject `response_format` (common on local runtimes).
"""

from __future__ import annotations

import json
from typing import Any, Optional
from urllib.parse import urlparse

import openai

from almond.llm.base import (
    LLMError, LLMRefusal, LLMResponse, LLMRetryable, LLMTruncated, ToolCall, ToolSpec, Usage,
    estimate_cost, strict_schema,
)


def _is_local(base_url: Optional[str]) -> bool:
    if not base_url:
        return False
    host = (urlparse(base_url).hostname or "").lower()
    return host in {"localhost", "127.0.0.1", "::1"}


def to_openai_messages(system: str, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        role = m["role"]
        if role == "user":
            out.append({"role": "user", "content": m["content"]})
        elif role == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                msg["tool_calls"] = [{"id": tc.id, "type": "function",
                                      "function": {"name": tc.name, "arguments": json.dumps(tc.args)}}
                                     for tc in m["tool_calls"]]
            out.append(msg)
        elif role == "tool":
            content = m["content"] if not m.get("is_error") else f"ERROR: {m['content']}"
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": content})
        else:
            raise LLMError(f"Unsupported message role {role!r}")
    return out


class OpenAICompatBackend:
    name = "openai_compat"

    def __init__(self, model: str, api_key: Optional[str] = None, base_url: Optional[str] = None,
                 timeout_s: float = 120.0):
        self.model = model
        self.base_url = base_url or None
        self.local = _is_local(self.base_url)
        self.official = self.base_url is None
        self.client = openai.AsyncOpenAI(api_key=api_key or "not-needed", base_url=self.base_url,
                                         max_retries=0, timeout=timeout_s)
        self.schema_supported = True  # flipped off if the server rejects response_format

    async def _create(self, **req: Any) -> Any:
        try:
            return await self.client.chat.completions.create(**req)
        except openai.RateLimitError as e:
            raise LLMRetryable("rate limited") from e
        except openai.APITimeoutError as e:
            raise LLMRetryable("request timed out") from e
        except openai.APIConnectionError as e:
            raise LLMRetryable(f"connection error: {e}") from e
        except openai.APIStatusError as e:
            if e.status_code >= 500 or e.status_code in (408, 409):
                raise LLMRetryable(f"server error {e.status_code}") from e
            raise

    async def complete(self, *, system: str, messages: list[dict], tools: Optional[list[ToolSpec]] = None,
                       json_schema: Optional[dict] = None, max_tokens: int = 16000,
                       effort: Optional[str] = None, meta: Optional[dict] = None) -> LLMResponse:
        req: dict[str, Any] = {"model": self.model, "messages": to_openai_messages(system, messages)}
        req["max_completion_tokens" if self.official else "max_tokens"] = max_tokens
        if tools:
            req["tools"] = [{"type": "function", "function": {
                "name": t.name, "description": t.description, "parameters": strict_schema(t.input_schema),
                **({"strict": True} if self.official else {})}} for t in tools]
        if json_schema:
            schema = strict_schema(json_schema)
            if self.schema_supported:
                req["response_format"] = {"type": "json_schema",
                                          "json_schema": {"name": "almond_output", "schema": schema, "strict": True}}
            else:
                req["messages"][0]["content"] += _json_instruction(schema)
        try:
            resp = await self._create(**req)
        except openai.BadRequestError as e:
            if json_schema and self.schema_supported and "response_format" in str(e).lower():
                self.schema_supported = False
                req.pop("response_format", None)
                req["messages"][0]["content"] += _json_instruction(strict_schema(json_schema))
                resp = await self._create(**req)
            else:
                raise LLMError(f"API error 400: {e}") from e
        except openai.APIStatusError as e:
            raise LLMError(f"API error {e.status_code}: {e}") from e

        choice = resp.choices[0]
        usage = Usage(getattr(resp.usage, "prompt_tokens", 0) or 0, getattr(resp.usage, "completion_tokens", 0) or 0)
        if choice.finish_reason == "content_filter" or getattr(choice.message, "refusal", None):
            raise LLMRefusal("model declined (content filter)")
        if choice.finish_reason == "length":
            raise LLMTruncated("response hit max_tokens")
        calls = []
        for tc in choice.message.tool_calls or []:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError as e:
                raise LLMError(f"tool call {tc.function.name} had invalid JSON arguments") from e
            calls.append(ToolCall(id=tc.id, name=tc.function.name, args=args))
        return LLMResponse(
            text=choice.message.content,
            tool_calls=calls,
            usage=usage,
            model=resp.model or self.model,
            stop_reason=choice.finish_reason or "stop",
            cost_usd=estimate_cost(self.model, usage, local=self.local),
            native=None,
        )


def _json_instruction(schema: dict) -> str:
    return ("\n\nRespond with ONLY one JSON object (no prose, no code fences) that matches this JSON schema:\n"
            + json.dumps(schema))
