"""Claude via the official Anthropic SDK (Messages API, async).

- Structured outputs (`output_config.format`) for JSON; strict tools for the actor. Forced tool_choice
  is not used (current models reject it).
- Thinking is left at the model default (adaptive); depth is set with `output_config.effort`.
- Server-side refusal fallbacks are enabled on models that support them; a final refusal raises LLMRefusal.
- SDK retries are off: GuardedLLM owns retries so the kill switch is checked between attempts.
"""

from __future__ import annotations

import json
import os
from typing import Any, Optional

import anthropic

from almond.llm.base import (
    LLMError, LLMRefusal, LLMResponse, LLMRetryable, LLMTruncated, ToolCall, ToolSpec, Usage,
    estimate_cost, strict_schema,
)

# Models that accept the server-side refusal fallback (`fallbacks: "default"`).
FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def to_anthropic_messages(messages: list[dict]) -> list[dict]:
    out: list[dict] = []
    for m in messages:
        role = m["role"]
        if role == "user":
            out.append({"role": "user", "content": m["content"]})
        elif role == "assistant":
            if m.get("native") is not None:
                out.append({"role": "assistant", "content": m["native"]})  # replay unchanged
                continue
            blocks: list[dict] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            for tc in m.get("tool_calls") or []:
                blocks.append({"type": "tool_use", "id": tc.id, "name": tc.name, "input": tc.args})
            out.append({"role": "assistant", "content": blocks})
        elif role == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if m.get("is_error"):
                block["is_error"] = True
            # All results for one assistant turn go back in a single user message.
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list) \
                    and out[-1]["content"] and out[-1]["content"][0].get("type") == "tool_result":
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        else:
            raise LLMError(f"Unsupported message role {role!r}")
    return out


def to_anthropic_tools(tools: list[ToolSpec]) -> list[dict]:
    return [{"name": t.name, "description": t.description, "input_schema": strict_schema(t.input_schema), "strict": True}
            for t in tools]


class AnthropicBackend:
    name = "anthropic"

    def __init__(self, model: str, api_key: Optional[str] = None, timeout_s: float = 120.0,
                 use_fallbacks: Optional[bool] = None):
        self.model = model
        self.client = anthropic.AsyncAnthropic(api_key=api_key or None, max_retries=0, timeout=timeout_s)
        if use_fallbacks is None:
            use_fallbacks = os.environ.get("ALMOND_ANTHROPIC_FALLBACKS", "1") != "0"
        self.use_fallbacks = use_fallbacks and model in FALLBACK_MODELS

    def build_request(self, *, system: str, messages: list[dict], tools: Optional[list[ToolSpec]],
                      json_schema: Optional[dict], max_tokens: int, effort: Optional[str]) -> dict[str, Any]:
        req: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": to_anthropic_messages(messages),
        }
        output_config: dict[str, Any] = {}
        if effort:
            output_config["effort"] = effort
        if json_schema:
            output_config["format"] = {"type": "json_schema", "schema": strict_schema(json_schema)}
        if output_config:
            req["output_config"] = output_config
        if tools:
            req["tools"] = to_anthropic_tools(tools)
        if self.use_fallbacks:
            req["betas"] = [FALLBACK_BETA]
            req["fallbacks"] = "default"
        return req

    async def complete(self, *, system: str, messages: list[dict], tools: Optional[list[ToolSpec]] = None,
                       json_schema: Optional[dict] = None, max_tokens: int = 16000,
                       effort: Optional[str] = None, meta: Optional[dict] = None) -> LLMResponse:
        req = self.build_request(system=system, messages=messages, tools=tools, json_schema=json_schema,
                                 max_tokens=max_tokens, effort=effort)
        try:
            resp = await self.client.beta.messages.create(**req)
        except anthropic.RateLimitError as e:
            raise LLMRetryable(f"rate limited: {e.message}") from e
        except anthropic.APITimeoutError as e:
            raise LLMRetryable("request timed out") from e
        except anthropic.APIConnectionError as e:
            raise LLMRetryable(f"connection error: {e}") from e
        except anthropic.APIStatusError as e:
            if e.status_code >= 500 or e.status_code in (408, 409, 529):
                raise LLMRetryable(f"server error {e.status_code}") from e
            raise LLMError(f"API error {e.status_code}: {e.message}") from e

        usage = Usage(resp.usage.input_tokens or 0, resp.usage.output_tokens or 0)
        if resp.stop_reason == "refusal":
            category = getattr(getattr(resp, "stop_details", None), "category", None)
            raise LLMRefusal(f"model declined (category: {category})")
        if resp.stop_reason == "max_tokens":
            raise LLMTruncated("response hit max_tokens")

        texts = [b.text for b in resp.content if b.type == "text"]
        calls = [ToolCall(id=b.id, name=b.name, args=b.input if isinstance(b.input, dict) else json.loads(b.input))
                 for b in resp.content if b.type == "tool_use"]
        return LLMResponse(
            text="".join(texts) if texts else None,
            tool_calls=calls,
            usage=usage,
            model=resp.model,
            stop_reason=resp.stop_reason or "end_turn",
            cost_usd=estimate_cost(self.model, usage),
            native=resp.content,  # SDK block objects, replayed as-is (thinking blocks must stay unchanged)
        )
