"""`almond doctor`: check a machine is ready for a run, and say exactly what to fix.

Each check returns (status, title, detail), where status is "ok", "warn" or "fail". Nothing is changed:
the doctor only reads and makes local requests (the model server and the sandbox port).
"""

from __future__ import annotations

import platform
import shutil
import socket
import sys
from typing import Callable, Optional
from urllib.parse import urlparse

import httpx

from almond.config import Settings
from almond.paths import Paths, resource

Check = tuple[str, str, str]


def ollama_url(base_url: Optional[str], env_host: Optional[str]) -> str:
    """Where the Ollama backend will connect. OLLAMA_HOST is often given without a scheme (e.g. 0.0.0.0:11434)."""
    url = (base_url or env_host or "http://localhost:11434").strip().rstrip("/").removesuffix("/v1")
    if "://" not in url:
        url = "http://" + url
    u = urlparse(url)
    if u.hostname in ("0.0.0.0", "::", ""):
        url = url.replace(u.hostname or "", "127.0.0.1", 1) if u.hostname else "http://127.0.0.1:11434"
    return url


def has_gpu() -> Optional[str]:
    if sys.platform == "darwin" and platform.machine() == "arm64":
        return "Apple Silicon (Metal)"
    if shutil.which("nvidia-smi"):
        return "NVIDIA GPU"
    return None


def _python() -> Check:
    v = sys.version_info
    if v >= (3, 11):
        return "ok", "Python", f"{v.major}.{v.minor}.{v.micro}"
    return "fail", "Python", f"{v.major}.{v.minor} is too old; Almond needs 3.11 or newer"


def _fixtures() -> Check:
    pile = resource("fixtures", "doom_pile")
    n = sum(1 for p in pile.iterdir() if p.is_file()) if pile.is_dir() else 0
    if n >= 12:
        return "ok", "Demo documents", f"{pile}"
    return "fail", "Demo documents", f"{pile} is missing or incomplete; re-clone the repository"


def _home(paths: Paths) -> Check:
    try:
        paths.home.mkdir(parents=True, exist_ok=True)
        probe = paths.home / ".almond-doctor"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return "ok", "Working folder", str(paths.home)
    except OSError as e:
        return "fail", "Working folder", f"can't write to {paths.home}: {e}"


def _kill_switch(paths: Paths) -> Check:
    if paths.stop_file.exists():
        return "warn", "Kill switch", "it is raised (state/STOP), so runs stop immediately. Clear it with `almond resume`"
    return "ok", "Kill switch", "not raised"


def _sandbox(settings: Settings) -> Check:
    u = urlparse(settings.sandbox_url)
    host, port = u.hostname or "127.0.0.1", u.port or 8765
    try:
        r = httpx.get(settings.sandbox_url + "/control/status", timeout=2)
        if r.status_code == 200 and "frozen" in r.json():
            frozen = r.json()["frozen"]
            return ("warn" if frozen else "ok"), "Sandbox", (
                f"running at {settings.sandbox_url}" + (", but frozen by the kill switch (`almond resume`)" if frozen else ""))
    except (httpx.HTTPError, ValueError):
        pass
    with socket.socket() as s:
        s.settimeout(1)
        if s.connect_ex((host, port)) == 0:
            return "fail", "Sandbox port", (f"something else is using {host}:{port}. Stop it, or set ALMOND_SANDBOX_URL "
                                            "to a free port in .env")
    return "ok", "Sandbox port", f"{host}:{port} is free (`almond demo` starts the sandbox itself)"


def _model(settings: Settings) -> list[Check]:
    import os

    if settings.llm == "scripted":
        return [("warn", "Model", "ALMOND_LLM=scripted: a mock that replays fixed answers, for setup checks only. "
                 "Unset it to use the real local model")]
    if settings.llm == "anthropic":
        return [("ok" if settings.anthropic_api_key else "fail", "Model",
                 f"Claude {settings.model}" + ("" if settings.anthropic_api_key else ": ANTHROPIC_API_KEY is not set"))]
    if settings.llm == "openai_compat":
        ok = settings.openai_api_key or settings.base_url
        return [("ok" if ok else "fail", "Model", f"{settings.model} via {settings.base_url or 'OpenAI'}"
                 + ("" if ok else ": set OPENAI_API_KEY or ALMOND_BASE_URL"))]
    url = ollama_url(settings.base_url, os.environ.get("OLLAMA_HOST"))
    try:
        tags = httpx.get(url + "/api/tags", timeout=3).json()
    except (httpx.HTTPError, ValueError):
        return [("fail", "Ollama", f"not reachable at {url}. Install it from https://ollama.com and start it "
                 "(the desktop app, or `ollama serve`)")]
    names = {m.get("name") for m in tags.get("models", [])} | {m.get("model") for m in tags.get("models", [])}
    want = settings.model if ":" in settings.model else settings.model + ":latest"
    checks: list[Check] = [("ok", "Ollama", f"running at {url}")]
    if want in names:
        checks.append(("ok", "Model", f"{settings.model} is downloaded"))
    else:
        checks.append(("fail", "Model", f"{settings.model} isn't downloaded yet. Run `ollama pull {settings.model}` (about 3.3 GB)"))
    gpu = has_gpu()
    if gpu:
        checks.append(("ok", "Speed", f"{gpu} found: the full demo takes about 4 min on an 8 GB laptop GPU"))
    else:
        checks.append(("warn", "Speed", "no GPU found, so the model runs on the CPU. Use `almond demo --quick` "
                       "(6 documents, about 11 min on an 8-core laptop CPU); the full pile takes roughly twice as long"))
    return checks


def run_checks(settings: Settings, paths: Paths) -> list[Check]:
    steps: list[Callable[[], Check | list[Check]]] = [
        _python, _fixtures, lambda: _home(paths), lambda: _kill_switch(paths), lambda: _sandbox(settings),
        lambda: _model(settings)]
    out: list[Check] = []
    for step in steps:
        r = step()
        out.extend(r if isinstance(r, list) else [r])
    return out
