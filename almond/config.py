"""Runtime settings (.env + environment) and the LLM factory."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv

from almond.paths import REPO_ROOT

DEFAULT_MODELS = {
    "ollama": "qwen3.5:4b",
    "anthropic": "claude-opus-5-5",
    "openai_compat": "gpt-4.1",
    "scripted": "scripted-mock",
}


@dataclass(frozen=True)
class Settings:
    llm: str
    model: str
    base_url: Optional[str]
    max_cost_usd: float
    sandbox_url: str
    reader_effort: str
    actor_effort: str
    anthropic_api_key: Optional[str]
    openai_api_key: Optional[str]
    read_concurrency: int = 2  # documents read at once (the reader has no tools; the planner stays one at a time)

    @classmethod
    def load(cls) -> "Settings":
        load_dotenv(REPO_ROOT / ".env", override=False)
        llm = os.environ.get("ALMOND_LLM", "ollama").strip() or "ollama"
        if llm not in DEFAULT_MODELS:
            raise ValueError(f"ALMOND_LLM must be one of {sorted(DEFAULT_MODELS)}, not {llm!r}")
        return cls(
            llm=llm,
            model=os.environ.get("ALMOND_MODEL", "").strip() or DEFAULT_MODELS[llm],
            base_url=os.environ.get("ALMOND_BASE_URL", "").strip() or None,
            max_cost_usd=float(os.environ.get("ALMOND_MAX_COST_USD", "1.00") or 1.0),
            sandbox_url=os.environ.get("ALMOND_SANDBOX_URL", "http://127.0.0.1:8765").rstrip("/"),
            reader_effort=os.environ.get("ALMOND_READER_EFFORT", "low"),
            # Local models: thinking off for the planner too (it picks ids from a short list; thinking only
            # burns the output budget). Hosted models default to medium.
            actor_effort=os.environ.get("ALMOND_ACTOR_EFFORT", "low" if llm == "ollama" else "medium"),
            anthropic_api_key=os.environ.get("ANTHROPIC_API_KEY") or None,
            openai_api_key=os.environ.get("OPENAI_API_KEY") or None,
            read_concurrency=max(1, min(8, int(os.environ.get("ALMOND_READ_CONCURRENCY", "2") or 2))),
        )


def make_backend(s: Settings):
    if s.llm == "ollama":
        from almond.llm.ollama_backend import OllamaBackend

        return OllamaBackend(model=s.model, base_url=s.base_url)
    if s.llm == "anthropic":
        from almond.llm.anthropic_backend import AnthropicBackend

        return AnthropicBackend(model=s.model, api_key=s.anthropic_api_key)
    if s.llm == "openai_compat":
        from almond.llm.openai_backend import OpenAICompatBackend

        return OpenAICompatBackend(model=s.model, api_key=s.openai_api_key, base_url=s.base_url)
    from almond.llm.scripted_backend import ScriptedBackend

    return ScriptedBackend(model=s.model)
