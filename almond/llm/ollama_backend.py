"""Local models through Ollama's native API (/api/chat). No key, no cost, nothing leaves the machine.

Why native rather than Ollama's OpenAI-compatible endpoint: only the native API lets us set the context
window (`num_ctx`) per request. The compatible endpoint runs with the server default (often 4096 tokens)
and silently drops the start of longer prompts, which would mean reading half a bank statement.

- `format` = JSON schema: output is grammar-constrained to the schema.
- `think` follows effort: thinking off for "low" (fast extraction), on otherwise.
- Context overflow is detected (prompt tokens ~ num_ctx) and raised, never silently truncated.
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Any, Optional

import httpx

from almond.llm.base import (
    LLMError, LLMResponse, LLMRetryable, LLMTruncated, ToolCall, ToolSpec, Usage, strict_schema,
)

DEFAULT_URL = "http://localhost:11434"


def to_ollama_messages(system: str, messages: list[dict]) -> list[dict]:
    out: list[dict] = [{"role": "system", "content": system}]
    for m in messages:
        role = m["role"]
        if role == "user":
            out.append({"role": "user", "content": m["content"]})
        elif role == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                msg["tool_calls"] = [{"function": {"name": tc.name, "arguments": tc.args}} for tc in m["tool_calls"]]
            out.append(msg)
        elif role == "tool":
            content = m["content"] if not m.get("is_error") else f"ERROR: {m['content']}"
            out.append({"role": "tool", "content": content, "tool_name": m.get("tool_name", "")})
        else:
            raise LLMError(f"Unsupported message role {role!r}")
    return out


class OllamaBackend:
    name = "ollama"

    def __init__(self, model: str, base_url: Optional[str] = None, num_ctx: Optional[int] = None,
                 timeout_s: float = 600.0):
        self.model = model
        from almond.doctor import ollama_url

        url = ollama_url(base_url, os.environ.get("OLLAMA_HOST"))
        if not url.startswith("http"):
            url = "http://" + url
        self.base_url = url.removesuffix("/v1")
        self.num_ctx = int(num_ctx or os.environ.get("ALMOND_NUM_CTX", "8192"))
        self.timeout_s = timeout_s

    def build_request(self, *, system: str, messages: list[dict], tools: Optional[list[ToolSpec]],
                      json_schema: Optional[dict], max_tokens: int, effort: Optional[str]) -> dict[str, Any]:
        req: dict[str, Any] = {
            "model": self.model,
            "messages": to_ollama_messages(system, messages),
            "stream": False,
            "think": effort not in (None, "low", "none"),
            "options": {"num_ctx": self.num_ctx, "num_predict": min(max_tokens, self.num_ctx // 2), "temperature": 0},
        }
        if json_schema:
            req["format"] = strict_schema(json_schema)
        if tools:
            req["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description,
                                                               "parameters": strict_schema(t.input_schema)}} for t in tools]
        return req

    async def complete(self, *, system: str, messages: list[dict], tools: Optional[list[ToolSpec]] = None,
                       json_schema: Optional[dict] = None, max_tokens: int = 16000,
                       effort: Optional[str] = None, meta: Optional[dict] = None) -> LLMResponse:
        req = self.build_request(system=system, messages=messages, tools=tools, json_schema=json_schema,
                                 max_tokens=max_tokens, effort=effort)
        try:
            async with httpx.AsyncClient(timeout=self.timeout_s) as client:
                r = await client.post(f"{self.base_url}/api/chat", json=req)
        except httpx.TimeoutException as e:
            raise LLMRetryable("local model timed out") from e
        except httpx.ConnectError as e:
            raise LLMRetryable(f"can't reach Ollama at {self.base_url}. Is `ollama serve` running?") from e
        except httpx.HTTPError as e:
            raise LLMRetryable(f"Ollama connection error: {e}") from e
        if r.status_code == 404:
            raise LLMError(f"Ollama doesn't have model {self.model!r}. Run: ollama pull {self.model}")
        if r.status_code >= 500 or r.status_code == 429:
            raise LLMRetryable(f"Ollama error {r.status_code}: {r.text[:200]}")
        if r.status_code >= 400:
            raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
        data = r.json()

        usage = Usage(data.get("prompt_eval_count") or 0, data.get("eval_count") or 0)
        if usage.input_tokens >= self.num_ctx - 16:
            raise LLMTruncated(f"prompt ({usage.input_tokens} tokens) filled the {self.num_ctx}-token context; "
                               "raise ALMOND_NUM_CTX or use a model with more memory")
        if data.get("done_reason") == "length":
            raise LLMTruncated("local model hit its output limit")
        msg = data.get("message") or {}
        calls = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            args = fn.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError as e:
                    raise LLMError(f"tool call {fn.get('name')} had invalid JSON arguments") from e
            calls.append(ToolCall(id=tc.get("id") or f"call_{uuid.uuid4().hex[:8]}", name=fn.get("name", ""), args=args))
        return LLMResponse(
            text=msg.get("content") or None,
            tool_calls=calls,
            usage=usage,
            model=data.get("model", self.model),
            stop_reason="tool_use" if calls else (data.get("done_reason") or "stop"),
            cost_usd=0.0,
            native=None,
        )
