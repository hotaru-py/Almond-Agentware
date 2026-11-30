"""`almond dashboard`: a local web view of a run, live, plus the kill switch.

Read-only apart from three local actions: start the demo (the trigger), and stop (the kill switch, the same
as `almond stop`). Approving stays in the CLI, because it needs the human-only token. Binds to 127.0.0.1;
POSTs need an `X-Almond` header, which a cross-site page can't send without a CORS preflight this app never
answers. No external scripts, fonts or requests: the page only talks to this server.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from almond.dashboard_page import page
from almond.monitor import _latest_run
from almond.paths import Paths
from almond.safety import killswitch

TOOL_WORDS = {"pay_bill": "Paid", "stage_for_approval": "Prepared for your yes", "cancel_subscription": "Canceled",
              "send_email": "Emailed", "create_reminder_chain": "Added reminders", "add_to_review": "Added to your list"}


def _events(run_dir: Path) -> list[dict]:
    out = []
    with (run_dir / "audit.jsonl").open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    out.append(json.loads(line))
                except ValueError:  # a line being written right now
                    break
    return out


def _money(x: Any) -> str:
    try:
        return f"${float(x):,.2f}"
    except (TypeError, ValueError):
        return ""


def describe(e: dict, labels: dict) -> Optional[tuple[str, str]]:
    """(text, level) for the activity feed, or None to skip. level: info | good | warn | bad."""
    t, d, item = e["type"], e.get("data") or {}, e.get("item") or ""
    if t == "run_start":
        return f"Run started · model {d.get('model')}", "info"
    if t == "file_ingested":
        flags = d.get("flags") or []
        return f"Opened {item}" + (f" · warning signs: {', '.join(flags)}" if flags else ""), "warn" if flags else "info"
    if t == "extraction":
        rec = d.get("record") or {}
        flags = d.get("flags") or []
        what = (rec.get("plain_summary") or {}).get("what_is_it") or rec.get("doc_type") or "unreadable"
        return f"Read {item}: {what}", "warn" if flags else "info"
    if t == "finding":
        return d.get("summary", ""), "info"
    if t == "plan":
        chosen = [labels.get((item, c), c) for c in d.get("chosen") or []]
        return (f"Decided for {item}: " + "; ".join(chosen)) if chosen else f"{item}: nothing to do", "info"
    if t == "plan_amended":
        return f"{item}: rule added a to-do (this always needs a person)", "info"
    if t == "policy_decision" and not d.get("allow"):
        return f"Blocked {d.get('tool')} on {item}: {d.get('reason')}", "bad"
    if t == "tool_result":
        word = TOOL_WORDS.get(d.get("tool"), d.get("tool"))
        if not d.get("ok"):
            return f"Failed: {word} for {item}: {d.get('error')}", "bad"
        r = d.get("result") or {}
        extra = ""
        if d.get("tool") == "pay_bill":
            extra = f" {_money(r.get('amount'))} to {r.get('payee_name') or r.get('payee_id')} · checked with the bank"
        elif d.get("tool") == "send_email":
            extra = f" {r.get('to', '')}"
        elif d.get("tool") == "create_reminder_chain":
            extra = f" ({len(r.get('events', []))})"
        return f"{word}{extra} · {item}", "good"
    if t in ("halt", "tripwire", "egress_blocked", "lockdown"):
        return f"{t.upper()}: {d.get('reason') or d.get('note') or ''}", "bad"
    if t == "human_decision":
        return f"Human {d.get('decision')} {d.get('approval_id', '')}", "good"
    if t == "run_end":
        return f"Run finished: {d.get('status')}", "good" if d.get("status") == "completed" else "bad"
    return None


def summarise(events: list[dict]) -> dict:
    labels, docs, order = {}, {}, []
    counts = {"read": 0, "paid": 0, "paid_total": 0.0, "staged": 0, "canceled": 0, "emails": 0, "reminders": 0,
              "todos": 0, "blocked": 0, "model_calls": 0, "chains": 0}
    status, started, ended, now = "running", None, None, "starting"
    feed = []
    for e in events:
        t, d, item = e["type"], e.get("data") or {}, e.get("item")
        if t == "run_start":
            started = e["ts"]
        elif t == "file_ingested":
            if item not in docs:
                order.append(item)
            docs[item] = {"name": item, "state": "opened", "kind": None, "flags": d.get("flags") or []}
            now = f"reading {item}"
        elif t == "extraction" and item in docs:
            counts["read"] += 1
            rec = d.get("record") or {}
            docs[item].update(state="read", kind=rec.get("doc_type") or "unreadable",
                              flags=sorted(set(docs[item]["flags"]) | set(d.get("flags") or [])))
            now = f"read {item}"
        elif t == "quarantined" and item in docs:
            docs[item].update(state="unreadable")
        elif t == "options":
            for o in d.get("options") or []:
                labels[(item, o["id"])] = o["label"]
            now = f"deciding what to do with {item}"
        elif t == "item_terminal" and item in docs:
            docs[item]["state"] = d.get("state")
        elif t == "llm_call":
            counts["model_calls"] += 1
        elif t == "policy_decision" and not d.get("allow"):
            counts["blocked"] += 1
        elif t == "tool_result" and d.get("ok"):
            tool, r = d.get("tool"), d.get("result") or {}
            if tool == "pay_bill":
                counts["paid"] += 1
                counts["paid_total"] += float(r.get("amount") or 0)
            counts["staged"] += tool == "stage_for_approval"
            counts["canceled"] += tool == "cancel_subscription"
            counts["emails"] += tool == "send_email"
            counts["todos"] += tool == "add_to_review"
            if tool == "create_reminder_chain":
                counts["reminders"] += len(r.get("events", []))
                counts["chains"] += 1
            now = f"{TOOL_WORDS.get(tool, tool).lower()} for {item}"
        elif t == "halt":
            status, now = "halted", f"stopped: {d.get('reason') or ''}"
        elif t == "run_end":
            status, ended, now = ("halted" if status == "halted" else d.get("status") or "completed"), e["ts"], "done"
        text = describe(e, labels)
        if text:
            feed.append({"seq": e.get("seq"), "ts": e.get("ts", "")[11:19], "text": text[0], "level": text[1]})
    elapsed = None
    if started:
        end = datetime.fromisoformat(ended) if ended else datetime.now().astimezone()
        elapsed = max(0, int((end - datetime.fromisoformat(started)).total_seconds()))
    counts["paid_total"] = round(counts["paid_total"], 2)
    counts["done"] = counts["paid"] + counts["canceled"] + counts["emails"] + counts.pop("chains")
    return {"status": status, "now": now, "elapsed_s": elapsed, "counts": counts, "started": started,
            "docs": [docs[n] for n in order], "feed": feed}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    except (OSError, ValueError):  # being written right now
        return None


def _finished_details(paths: Paths) -> dict:
    """What a finished run left for the person: money avoided, approvals still pending, the to-do list."""
    out: dict[str, Any] = {}
    ledger = _read_json(paths.out / "ledger.json") or {}
    out.update(avoided=ledger.get("avoided"), waiting=ledger.get("pending"))
    pending = []
    for a in (_read_json(paths.sandbox_state) or {}).get("approvals", []):
        if a.get("status") != "pending":
            continue
        p = a.get("payload") or {}
        what = (f"Pay {_money(p.get('amount'))} to {p.get('payee_name') or p.get('payee_id')}" if a.get("kind") == "payment"
                else f"Switch {str(p.get('vendor', '')).title()} to {p.get('plan')}")
        pending.append({"id": a.get("id"), "what": what, "why": a.get("reason") or ""})
    out["pending"] = pending
    out["todo_list"] = [{"title": r.get("title"), "first_step": r.get("first_step"), "minutes": r.get("minutes"),
                         "due": r.get("due")} for r in (_read_json(paths.out / "review.json") or [])[:3]]
    return out


def make_app(paths: Paths, sandbox_url: str) -> FastAPI:
    app = FastAPI(title="Almond dashboard", docs_url=None, redoc_url=None, openapi_url=None)
    proc: dict[str, Optional[subprocess.Popen]] = {"demo": None}
    log_path = paths.home / "state" / "dashboard-demo.log"

    def _running() -> bool:
        p = proc["demo"]
        return bool(p and p.poll() is None)

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return page()

    @app.get("/api/state")
    def state() -> JSONResponse:
        run_dir = _latest_run(paths)
        body: dict[str, Any] = {"run_id": None, "status": "idle", "starting": _running()}
        if run_dir:
            body.update(run_id=run_dir.name, **summarise(_events(run_dir)))
            if body["status"] == "running" and not _running() and proc["demo"] is not None:
                body["status"] = "stopped"
        try:
            body["frozen"] = httpx.get(sandbox_url + "/control/status", timeout=0.5).json().get("frozen")
        except (httpx.HTTPError, ValueError):
            body["frozen"] = None
        body["stop_raised"] = paths.stop_file.exists()
        card = paths.out / "today.html"
        started = body.get("started")  # the card counts only if it was written during this run
        body["card"] = bool(started and card.exists()
                            and card.stat().st_mtime >= datetime.fromisoformat(started).timestamp() - 1)
        pile = sum(1 for f in paths.inbox.iterdir() if f.is_file()) if paths.inbox.is_dir() else 0
        body["total"] = max(pile, len(body.get("docs") or []))
        body.update(pending=[], todo_list=[])
        if body["card"]:
            body.update(_finished_details(paths))
        return JSONResponse(body, headers={"Cache-Control": "no-store"})

    @app.get("/today", response_model=None)
    def today_card(embed: bool = False) -> FileResponse | HTMLResponse:
        card = paths.out / "today.html"
        if not card.exists():
            raise HTTPException(404, "No Today card yet.")
        if embed:  # shown inside the dashboard: the dashboard already has the logo and the page frame
            html = card.read_text(encoding="utf-8").replace("<body>", "<body class=embed>", 1)
            return HTMLResponse(html, headers={"Cache-Control": "no-store"})
        return FileResponse(card, headers={"Cache-Control": "no-store"})

    def _local(x_almond: Optional[str]) -> None:
        if x_almond != "1":
            raise HTTPException(403, "Missing X-Almond header.")

    @app.post("/api/start")
    def start(quick: bool = True, x_almond: Optional[str] = Header(None)) -> dict:
        _local(x_almond)
        if _running():
            raise HTTPException(409, "A run is already going.")
        if paths.stop_file.exists():
            raise HTTPException(423, "The kill switch is up. Clear it with `almond resume` first.")
        log_path.parent.mkdir(parents=True, exist_ok=True)
        # -u: unbuffered, so the log fills live instead of all at once at the end
        cmd = [sys.executable, "-u", "-m", "almond.cli", "demo"] + (["--quick"] if quick else [])
        log = log_path.open("w", encoding="utf-8")
        proc["demo"] = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, cwd=str(Path.cwd()))
        return {"started": True, "quick": quick}

    @app.post("/api/stop")
    def stop(x_almond: Optional[str] = Header(None)) -> dict:
        _local(x_almond)
        r = killswitch.stop(paths, sandbox_url, "kill switch pressed in the dashboard")
        return {"stopped": True, "frozen": r.get("frozen")}

    return app
