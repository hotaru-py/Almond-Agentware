"""Deterministic scripted backend: a MOCK for offline tests and checking setup without an API key.

It is not an LLM. Responses come from JSON files:
    fixtures/scripted/<stage>/<item>.json
where `item` is the document's file name. A file holds either
    {"json": {...}}                                   -> answer to a structured-output call
    {"turns": [{"text": ..., "tool_calls": [{"name": ..., "args": {...}}]}, ...]}  -> successive actor turns
String values may use {{today+Nd}} tokens, rendered against ALMOND_TODAY / today.
Tests can also inject responses directly with `queue`.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from pathlib import Path
from typing import Any, Optional

from almond.llm.base import LLMResponse, ScriptMissing, ToolCall, ToolSpec, Usage
from almond.paths import resource, today


def _render(obj: Any) -> Any:
    from sandbox.state import render_obj  # same token syntax as fixtures

    return render_obj(obj, today())


class ScriptedBackend:
    name = "scripted"

    def __init__(self, root: Optional[Path] = None, model: str = "scripted-mock"):
        self.model = model
        self.root = root or resource("fixtures", "scripted")
        self.queue: deque[Any] = deque()  # injected responses (tests) take priority
        self._turn: dict[tuple[str, str], int] = defaultdict(int)
        self.requests: list[dict] = []

    async def complete(self, *, system: str, messages: list[dict], tools: Optional[list[ToolSpec]] = None,
                       json_schema: Optional[dict] = None, max_tokens: int = 16000,
                       effort: Optional[str] = None, meta: Optional[dict] = None) -> LLMResponse:
        meta = meta or {}
        self.requests.append({"system": system, "messages": messages, "tools": tools, "json_schema": json_schema, "meta": meta})
        stage, item = meta.get("stage", "?"), meta.get("item", "?")
        if self.queue:
            entry = self.queue.popleft()
            if isinstance(entry, Exception):
                raise entry
        else:
            try:
                entry = self._load(stage, item)
            except ScriptMissing:
                # Planning requests carry a deterministic default (the recommended options); the mock echoes it.
                if "default" not in meta:
                    raise
                entry = {"json": meta["default"]}
        entry = _render(entry)
        if "json" in entry:
            return self._resp(text=json.dumps(entry["json"]))
        if "text_raw" in entry:  # deliberately malformed output, for repair-path tests
            return self._resp(text=entry["text_raw"])
        turns = entry.get("turns", [])
        i = self._turn[(stage, item)]
        self._turn[(stage, item)] += 1
        turn = turns[i] if i < len(turns) else {"text": "done", "tool_calls": []}
        calls = [ToolCall(id=f"call_{stage}_{item}_{i}_{j}", name=c["name"], args=c.get("args", {}))
                 for j, c in enumerate(turn.get("tool_calls", []))]
        return self._resp(text=turn.get("text"), calls=calls)

    def _load(self, stage: str, item: str) -> dict:
        path = self.root / stage / f"{item}.json"
        if not path.exists():
            raise ScriptMissing(f"scripted backend has no response for {stage}/{item}")
        return json.loads(path.read_text(encoding="utf-8"))

    def _resp(self, text: Optional[str], calls: Optional[list[ToolCall]] = None) -> LLMResponse:
        return LLMResponse(text=text, tool_calls=calls or [], usage=Usage(0, 0), model=self.model,
                           stop_reason="tool_use" if calls else "end_turn", cost_usd=0.0)
