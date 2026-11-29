"""Provider-agnostic LLM interface + the guarded wrapper every call goes through.

Neutral message format (backends convert to their own):
    {"role": "user", "content": str}
    {"role": "assistant", "content": str | None, "tool_calls": [ToolCall], "native": <provider blocks>}
    {"role": "tool", "tool_call_id": str, "content": str, "is_error": bool}

`native` carries the provider's own assistant content (e.g. Claude thinking blocks) so it can be
replayed unchanged. History is append-only; we never edit earlier turns.
"""

from __future__ import annotations

import asyncio
import json
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional, Protocol


# --- data types ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class LLMResponse:
    text: Optional[str]
    tool_calls: list[ToolCall]
    usage: Usage
    model: str
    stop_reason: str
    cost_usd: float = 0.0
    native: Any = None  # provider assistant content, replayed verbatim in later turns
    latency_s: float = 0.0

    def assistant_message(self) -> dict:
        return {"role": "assistant", "content": self.text, "tool_calls": list(self.tool_calls), "native": self.native}

    def json(self) -> Any:
        """Parse the JSON answer of a structured-output call."""
        return parse_json_text(self.text or "")


# --- errors -------------------------------------------------------------------------------------


class LLMError(Exception):
    """Non-retryable failure (bad request, auth, invalid output)."""


class LLMRetryable(LLMError):
    """Transient failure: rate limit, 5xx, timeout, connection."""


class LLMRefusal(LLMError):
    """The model declined. The item goes to human review, never retried blindly."""


class LLMTruncated(LLMError):
    """Hit max_tokens before finishing."""


class BudgetExceeded(LLMError):
    """The run's LLM spend cap was reached (tripwire)."""


class ScriptMissing(LLMError):
    """Scripted backend has no response for this request."""


# --- backend protocol ---------------------------------------------------------------------------


class Backend(Protocol):
    name: str
    model: str

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict],
        tools: Optional[list[ToolSpec]] = None,
        json_schema: Optional[dict] = None,
        max_tokens: int = 16000,
        effort: Optional[str] = None,
        meta: Optional[dict] = None,
    ) -> LLMResponse: ...


# --- pricing ------------------------------------------------------------------------------------

# USD per 1M tokens (input, output). Unknown hosted models fall back to a conservative price so the
# spend cap still bites; local endpoints cost nothing.
PRICES: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-fable-5-2": (8.00, 40.00),
    "claude-opus-5": (5.00, 25.00),
    "claude-sonnet-5": (2.00, 10.00),
    "claude-opus-4-8": (5.00, 25.00),
}
FALLBACK_PRICE = (5.00, 25.00)


def estimate_cost(model: str, usage: Usage, local: bool = False) -> float:
    if local:
        return 0.0
    pin, pout = PRICES.get(model, FALLBACK_PRICE)
    return round((usage.input_tokens * pin + usage.output_tokens * pout) / 1_000_000, 6)


# --- JSON helpers -------------------------------------------------------------------------------


def parse_json_text(text: str) -> Any:
    """Parse a JSON answer; tolerate code fences or prose around one JSON object (non-schema backends)."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    candidate = fenced.group(1) if fenced else text[text.find("{"): text.rfind("}") + 1]
    try:
        return json.loads(candidate)
    except json.JSONDecodeError as e:
        raise LLMError(f"Model did not return valid JSON: {e}") from e


_DROP_KEYS = {"title", "default", "examples", "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
              "minLength", "maxLength", "pattern", "format", "minItems", "maxItems"}


def strict_schema(schema: dict) -> dict:
    """Make a Pydantic JSON schema acceptable to strict structured outputs on every provider:
    inline $refs, every object closed (additionalProperties: false) with all properties required,
    and keywords some providers reject removed (Pydantic re-validates them afterwards anyway)."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return walk(defs[node["$ref"].split("/")[-1]])
        out = {k: walk(v) for k, v in node.items() if k not in _DROP_KEYS and k != "$defs"}
        if out.get("type") == "object" or "properties" in out:
            out["type"] = "object"
            out.setdefault("properties", {})
            out["required"] = list(out["properties"].keys())
            out["additionalProperties"] = False
        return out

    return walk(schema)


# --- guarded wrapper ------------------------------------------------------------------------------


@dataclass
class CallRecord:
    stage: str
    item: Optional[str]
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd: float
    latency_s: float
    attempts: int
    stop_reason: str
    error: Optional[str] = None


@dataclass
class GuardedLLM:
    """Every LLM call goes through here: kill-switch check, spend cap, retries with backoff, accounting.

    `kill_check` raises (e.g. Halted) if the kill switch is set; it runs before every attempt.
    `on_call` receives a CallRecord after each call (wired to the audit log in P4).
    """

    backend: Backend
    max_cost_usd: float = 1.00
    max_attempts: int = 3
    base_delay_s: float = 1.0
    kill_check: Optional[Callable[[], None]] = None
    on_call: Optional[Callable[[CallRecord], Any]] = None
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
    spent_usd: float = 0.0
    calls: list[CallRecord] = field(default_factory=list)

    @property
    def model(self) -> str:
        return self.backend.model

    def remaining_usd(self) -> float:
        return max(0.0, self.max_cost_usd - self.spent_usd)

    async def complete(self, **kwargs: Any) -> LLMResponse:
        meta = kwargs.get("meta") or {}
        stage, item = meta.get("stage", "?"), meta.get("item")
        last_exc: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            if self.kill_check:
                self.kill_check()
            if self.spent_usd >= self.max_cost_usd:
                raise BudgetExceeded(f"LLM spend cap reached (${self.spent_usd:.4f} of ${self.max_cost_usd:.2f}).")
            t0 = time.perf_counter()
            try:
                resp = await self.backend.complete(**kwargs)
            except LLMRetryable as e:
                last_exc = e
                if attempt == self.max_attempts:
                    break
                await self.sleep(min(self.base_delay_s * 2 ** (attempt - 1) + random.uniform(0, 0.25), 20))
                continue
            except LLMError as e:
                self._record(stage, item, None, attempt, time.perf_counter() - t0, error=f"{type(e).__name__}: {e}")
                raise
            resp.latency_s = time.perf_counter() - t0
            self.spent_usd = round(self.spent_usd + resp.cost_usd, 6)
            self._record(stage, item, resp, attempt, resp.latency_s)
            return resp
        self._record(stage, item, None, self.max_attempts, 0.0, error=f"gave up after retries: {last_exc}")
        raise LLMRetryable(f"LLM unavailable after {self.max_attempts} attempts: {last_exc}") from last_exc

    def _record(self, stage: str, item: Optional[str], resp: Optional[LLMResponse], attempts: int,
                latency: float, error: Optional[str] = None) -> None:
        rec = CallRecord(
            stage=stage, item=item, model=self.backend.model,
            input_tokens=resp.usage.input_tokens if resp else 0,
            output_tokens=resp.usage.output_tokens if resp else 0,
            cost_usd=resp.cost_usd if resp else 0.0,
            latency_s=round(latency, 3), attempts=attempts,
            stop_reason=resp.stop_reason if resp else "error", error=error,
        )
        self.calls.append(rec)
        if self.on_call:
            self.on_call(rec)
