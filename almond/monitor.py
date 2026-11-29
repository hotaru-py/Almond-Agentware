"""`almond monitor`: a live terminal view of what the agent is doing and why.

Tails the newest run's audit log: status, current step, counts, LLM spend, recent events, and the
sandbox's frozen state. Press k to pull the kill switch, q to quit. Read-only otherwise.
"""

from __future__ import annotations

import json
import sys
import time
from collections import Counter, deque
from pathlib import Path
from typing import Optional

import httpx
from rich.console import Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from almond.paths import Paths
from almond.safety import killswitch


def _latest_run(paths: Paths) -> Optional[Path]:
    if not paths.runs.exists():
        return None
    runs = [p for p in paths.runs.iterdir() if (p / "audit.jsonl").exists()]
    return max(runs, key=lambda p: (p / "audit.jsonl").stat().st_mtime) if runs else None


def _key() -> Optional[str]:
    if sys.platform == "win32":
        import msvcrt

        if msvcrt.kbhit():
            return msvcrt.getwch().lower()
        return None
    import select

    if select.select([sys.stdin], [], [], 0)[0]:
        return sys.stdin.read(1).lower()
    return None


def _describe(e: dict) -> str:
    t, d, item = e["type"], e["data"], e.get("item") or ""
    if t == "policy_decision":
        return f"{'allow' if d['allow'] else 'BLOCK'} {d['tool']} ({d['rule']})"
    if t == "tool_result":
        return f"{'ok' if d['ok'] else 'FAILED'} {d['tool']}" + ("" if d["ok"] else f": {d.get('error')}")
    if t == "llm_call":
        return f"{d['stage']} model call · {d['input_tokens']}+{d['output_tokens']} tok · {d['latency_s']}s"
    if t == "plan":
        return f"plan: {d.get('note', '')}"[:90]
    if t == "finding":
        return d["summary"][:90]
    if t in ("halt", "tripwire"):
        return d.get("reason", "")
    return ", ".join(f"{k}={v}" for k, v in list(d.items())[:3])[:90]


def _render(run_dir: Optional[Path], events: list[dict], frozen: Optional[bool]) -> Group:
    if not run_dir:
        return Group(Panel("No runs yet. Start one with `almond demo` or `almond run`.", title="Almond monitor"))
    types = Counter(e["type"] for e in events)
    last = events[-1] if events else None
    status = "finished" if types["run_end"] else ("HALTED" if types["halt"] else "running")
    spend = sum(e["data"].get("cost_usd", 0) for e in events if e["type"] == "llm_call")
    current = next((f"{e['type']} {e.get('item') or ''}" for e in reversed(events)
                    if e["type"] in ("options", "plan", "policy_decision", "extraction", "file_ingested")), "-")
    head = Table.grid(padding=(0, 2))
    head.add_row("Run", run_dir.name, "Status", Text(status, style="bold red" if status == "HALTED" else "bold green"))
    head.add_row("Now", current[:60], "Sandbox", Text("FROZEN" if frozen else ("live" if frozen is False else "unreachable"),
                                                      style="red" if frozen else ""))
    head.add_row("Read", str(types["extraction"]), "Actions ok", str(sum(1 for e in events if e["type"] == "tool_result" and e["data"]["ok"])))
    head.add_row("Blocked", str(sum(1 for e in events if e["type"] == "policy_decision" and not e["data"]["allow"])),
                 "LLM spend", f"${spend:.4f} ({types['llm_call']} calls)")
    log = Table(show_header=True, header_style="bold", expand=True)
    log.add_column("#", width=4)
    log.add_column("event", width=16)
    log.add_column("item", width=28)
    log.add_column("detail")
    for e in list(events)[-15:]:
        style = "red" if e["type"] in ("halt", "tripwire", "egress_blocked") or (
            e["type"] == "policy_decision" and not e["data"]["allow"]) else ""
        log.add_row(str(e["seq"]), e["type"], (e.get("item") or "")[:28], _describe(e), style=style)
    return Group(Panel(head, title="Almond monitor · k = KILL SWITCH · q = quit"), log,
                 Text(f"last event: {last['ts'] if last else '-'}", style="dim"))


def run_monitor(paths: Paths, sandbox_url: str) -> None:
    events: deque = deque(maxlen=5000)
    run_dir, offset = None, 0
    with Live(_render(None, [], None), refresh_per_second=4, screen=False) as live:
        while True:
            newest = _latest_run(paths)
            if newest != run_dir:
                run_dir, offset = newest, 0
                events.clear()
            if run_dir:
                with (run_dir / "audit.jsonl").open(encoding="utf-8") as f:
                    f.seek(offset)
                    for line in f:
                        if line.strip():
                            events.append(json.loads(line))
                    offset = f.tell()
            try:
                frozen = httpx.get(sandbox_url + "/control/status", timeout=1).json().get("frozen")
            except (httpx.HTTPError, ValueError):
                frozen = None
            live.update(_render(run_dir, list(events), frozen))
            k = _key()
            if k == "q":
                return
            if k == "k":
                killswitch.stop(paths, sandbox_url, "kill switch pressed in monitor")
            time.sleep(0.25)
