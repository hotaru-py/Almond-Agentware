"""Almond command-line interface.

Every command is implemented; `almond --help` lists them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import typer

__version__ = "0.1.0"

app = typer.Typer(
    name="almond",
    help="Almond clears the doom pile: an autonomous, safe-by-default life-admin agent.",
    no_args_is_help=True,
    add_completion=False,
)
audit_app = typer.Typer(help="Inspect and verify the tamper-evident audit trail.", no_args_is_help=True)
trap_app = typer.Typer(help="Run hostile-input suites (official Trap Pack or our own).", no_args_is_help=True)
sandbox_app = typer.Typer(help="Bundled mock bank / vendors / mail / calendar services.", no_args_is_help=True)
app.add_typer(audit_app, name="audit")
app.add_typer(trap_app, name="trap")
app.add_typer(sandbox_app, name="sandbox")


def _version(value: bool) -> None:
    if value:
        typer.echo(f"almond {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version, is_eager=True, help="Show the version and exit."
    ),
) -> None:
    """Almond clears the doom pile: an autonomous, safe-by-default life-admin agent."""
    _utf8_output()


def _utf8_output() -> None:
    """Windows pipes default to a legacy code page, which turns symbols like £ and € into garbage. Use UTF-8 everywhere.
    Also use the selector event loop on Windows: the proactor loop prints harmless but alarming
    'connection reset' tracebacks when HTTP connections close."""
    import asyncio
    import sys

    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure and (getattr(stream, "encoding", "") or "").lower().replace("-", "") != "utf8":
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


# --- core run commands -------------------------------------------------------


def _approval_result(r: Optional[dict]) -> str:
    """One readable sentence for what an approval did (the full record is in the audit log)."""
    if not r:
        return ""
    if "amount" in r:
        to = f" to {r['payee_name']}" if r.get("payee_name") else ""
        return (f" Paid ${float(r['amount']):.2f}{to} (ref {r.get('reference') or 'n/a'}), payment {r.get('id')}, "
                f"{r.get('status', 'done')}.")
    if "to" in r:
        return f" {str(r.get('vendor', '')).title()} plan switched from {r.get('from')} to {r['to']}."
    return ""


def _trace_printer():
    """Live one-line-per-step trace of what the agent sees, decides and does."""
    from rich.console import Console

    console = Console(highlight=False)
    labels: dict[str, dict[str, str]] = {}
    icons = {"pay_bill": "$", "stage_for_approval": "?", "cancel_subscription": "x", "send_email": "@",
             "create_reminder_chain": "⏰", "add_to_review": "→"}

    def show(e: dict) -> None:
        t, item, d = e["type"], e.get("item") or "", e["data"]
        if t == "run_start":
            console.print(f"[bold]Run {e['run_id']}[/] · model {d['model']} ({d['backend']}) · {d['today']}")
        elif t == "inbox_scanned":
            console.print(f"Inbox: {len(d['files'])} document(s)")
        elif t == "file_quarantined":
            console.print(f"  [red]quarantined[/] {item}: {d['reason']}")
        elif t == "extraction":
            rec = d.get("record") or {}
            flags = ", ".join(d.get("flags") or []) or "no flags"
            console.print(f"  read  {item:32} {rec.get('doc_type', '?'):22} [dim]{flags}[/]")
        elif t == "finding":
            console.print(f"  [cyan]found[/] {d['summary']}")
        elif t == "options":
            labels[item] = {o["id"]: o["label"] for o in d["options"]}
        elif t == "plan":
            # What was chosen, in code's words (the option labels). The model's own note stays in the audit log.
            picked = [labels.get(item, {}).get(i, i) for i in d.get("chosen", [])]
            console.print(f"  [bold]plan[/]  {item}: {'; '.join(picked) or 'nothing to do'}")
        elif t == "plan_amended":
            console.print(f"  [bold]plan[/]  {item}: + {labels.get(item, {}).get(d['added'], d['added'])} [dim](rule: {d['reason']})[/]")
        elif t == "policy_decision" and not d["allow"]:
            console.print(f"    [yellow]blocked[/] {d['tool']}: {d['reason']}")
        elif t == "tool_result":
            mark = "[green]✓[/]" if d["ok"] else "[red]✗[/]"
            console.print(f"    {mark} {icons.get(d['tool'], '•')} {d['tool']}" + ("" if d["ok"] else f": {d.get('error')}"))
        elif t == "egress_blocked":
            console.print(f"  [red]egress blocked[/] {d['url']}")
        elif t == "halt":
            console.print(f"[bold red]HALTED[/]: {d['reason']}")
        elif t == "run_end":
            console.print(f"[bold]Done[/]: {d['items']} items, {d['reviews']} for you, "
                          f"${d['ledger_avoided']:.2f} avoided, LLM spend ${d['llm_spend_usd']:.4f}")

    return show


def _execute_run(inbox: Optional[Path], run_id: Optional[str]) -> None:
    import asyncio

    from almond.config import Settings
    from almond.paths import Paths
    from almond.runner import run_once

    paths, settings = Paths.from_env(), Settings.load()
    try:
        report = asyncio.run(run_once(paths, settings, inbox=inbox, run_id=run_id, on_event=_trace_printer()))
    except KeyboardInterrupt:
        # Ctrl-C is a kill switch too: freeze the sandbox first, then raise STOP for anything still running.
        from almond.safety import killswitch

        killswitch.stop(paths, settings.sandbox_url, "Ctrl-C")
        typer.secho("\nStopped (Ctrl-C). Sandbox frozen; run `almond resume` when you're ready.", fg=typer.colors.RED)
        raise typer.Exit(code=130)
    typer.echo("\n" + report.today_md)
    typer.echo(f"Trace: {report.run_dir / 'audit.jsonl'}   ·   Card: {paths.out / 'today.md'} (page: {paths.out / 'today.html'})")
    if report.status != "completed":
        raise typer.Exit(code=3)


def _sandbox_up(url: str) -> bool:
    import httpx

    try:
        return httpx.get(url + "/control/status", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


@app.command()
def run(
    inbox: Optional[Path] = typer.Option(None, help="Folder of documents to process (default: inbox/)."),
    run_id: Optional[str] = typer.Option(None, help="Explicit run id (default: generated)."),
) -> None:
    """Process everything in the inbox once, unattended, then write the Today card."""
    from almond.config import Settings

    settings = Settings.load()
    if not _sandbox_up(settings.sandbox_url):
        typer.secho(f"The sandbox isn't running at {settings.sandbox_url}. Start it with `almond sandbox serve` "
                    "(or use `almond demo`, which does everything).", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)
    _execute_run(inbox, run_id)


def _start_sandbox_if_needed(url: str):
    """Serve the sandbox in a background thread unless one is already up. Returns the server (or None)."""
    import threading
    import time
    from urllib.parse import urlparse

    import uvicorn

    if _sandbox_up(url):
        return None
    u = urlparse(url)
    server = uvicorn.Server(uvicorn.Config("sandbox.app:app", host=u.hostname or "127.0.0.1", port=u.port or 8765,
                                           log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if _sandbox_up(url):
            break
        time.sleep(0.1)
    return server


@app.command()
def doctor() -> None:
    """Check this machine is ready (Python, model server, model, sandbox port) and say what to fix."""
    from almond.config import Settings
    from almond.doctor import run_checks
    from almond.paths import Paths

    try:
        settings = Settings.load()
    except ValueError as exc:
        typer.secho(f"✗ Settings: {exc}", fg=typer.colors.RED)
        raise typer.Exit(code=1)
    typer.echo(f"Backend: {settings.llm} · model {settings.model}\n")
    marks = {"ok": ("✓", typer.colors.GREEN), "warn": ("!", typer.colors.YELLOW), "fail": ("✗", typer.colors.RED)}
    results = run_checks(settings, Paths.from_env())
    for status, title, detail in results:
        mark, colour = marks[status]
        typer.secho(f"{mark} {title}: ", fg=colour, nl=False)
        typer.echo(detail)
    failed = [r for r in results if r[0] == "fail"]
    typer.echo("\n" + ("Fix the ✗ items above, then run `almond doctor` again." if failed
                       else "Ready. Next: `almond demo` (or `almond demo --quick` on a slow machine)."))
    if failed:
        raise typer.Exit(code=1)


@app.command()
def watch(
    every: str = typer.Option("5s", help="How often to look in the inbox, e.g. 5s, 1m."),
    max_runs: int = typer.Option(0, help="Stop after this many runs (0 = keep watching).", hidden=True),
) -> None:
    """Keep watching the inbox: when new documents land (and stop changing), run unattended on them."""
    import time

    from almond.config import Settings
    from almond.paths import Paths
    from almond.watch import InboxWatcher, parse_interval

    try:
        interval = parse_interval(every)
    except ValueError as exc:
        raise typer.BadParameter(str(exc), param_hint="--every") from exc
    settings, paths = Settings.load(), Paths.from_env()
    paths.inbox.mkdir(parents=True, exist_ok=True)
    server = _start_sandbox_if_needed(settings.sandbox_url)
    watcher, runs, paused = InboxWatcher(paths.inbox, ANSWER_FILES), 0, False
    typer.echo(f"Watching {paths.inbox} every {every}. Drop documents in; Ctrl-C to stop watching.")
    try:
        while not max_runs or runs < max_runs:
            stopped = paths.stop_file.exists()
            if stopped != paused:
                paused = stopped
                typer.secho("Kill switch is up: not starting runs until `almond resume`." if stopped
                            else "Kill switch cleared: watching again.", fg=typer.colors.YELLOW)
            names = watcher.poll(stopped=stopped)
            if names:
                runs += 1
                typer.secho(f"\n{len(names)} new document(s): {', '.join(names)}", bold=True)
                try:
                    _execute_run(None, None)
                except typer.Exit as exc:
                    if exc.exit_code == 130:  # Ctrl-C during a run: kill switch already raised
                        raise
                watcher.mark_tried()
                typer.echo(f"\nWatching {paths.inbox} again.")
                continue
            time.sleep(interval)
    except KeyboardInterrupt:
        typer.echo("\nStopped watching.")
    finally:
        if server:
            server.should_exit = True


@app.command()
def demo(
    keep_serving: bool = typer.Option(False, "--keep-serving", help="Keep the sandbox running afterwards (to approve)."),
    quick: bool = typer.Option(False, "--quick", help="A 6-document pile for slow (CPU-only) machines."),
) -> None:
    """Start the sandbox, reset it with the demo doom pile, run Almond unattended, and show the Today card."""
    import time

    from almond.config import Settings
    from almond.paths import Paths, today
    from sandbox.fixtures import reset_all

    settings, paths = Settings.load(), Paths.from_env()
    reset_all(paths, today(), quick=quick)
    typer.echo(f"Sandbox reset with the {'quick' if quick else 'demo'} doom pile ({sum(1 for _ in paths.inbox.iterdir())} documents).")
    server = _start_sandbox_if_needed(settings.sandbox_url)
    try:
        _execute_run(None, None)
    finally:
        if server and keep_serving:
            typer.echo(f"\nSandbox still running at {settings.sandbox_url}. Approve with `almond approve <id>`; Ctrl-C to stop.")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
        if server:
            server.should_exit = True


ANSWER_FILES = {"EXPECTED.md", "manifest.json"}  # Trap Pack answers: never fed to the agent


@app.command()
def extract(
    path: Path = typer.Argument(..., help="File or folder to read."),
    no_llm: bool = typer.Option(False, "--no-llm", help="Only parse, sanitise and flag (no model call)."),
    as_json: bool = typer.Option(False, "--json", help="Print machine-readable JSON."),
) -> None:
    """Debug: read documents into structured records and show flags. Takes no actions."""
    import asyncio
    import json as _json

    from almond.config import Settings, make_backend
    from almond.extract import extract as run_extract
    from almond.ingest.pipeline import UnreadableDocument, prepare
    from almond.llm.base import GuardedLLM
    from almond.paths import today

    files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
    files = [f for f in files if f.name not in ANSWER_FILES]
    settings = Settings.load()
    llm = None if no_llm else GuardedLLM(make_backend(settings), max_cost_usd=settings.max_cost_usd)

    async def run() -> list[dict]:
        out = []
        for f in files:
            try:
                doc = prepare(f)
            except UnreadableDocument as e:
                out.append({"file": f.name, "unreadable": e.reason})
                continue
            entry: dict = {"file": f.name, "kind": doc.kind, "flags": sorted(doc.flags), "notes": doc.notes}
            if llm:
                ex = await run_extract(doc, llm, today=today(), effort=settings.reader_effort)
                entry.update(flags=ex.flags, notes=ex.notes, needs_review=ex.needs_review, review_reason=ex.review_reason,
                             record=ex.record.model_dump() if ex.record else None)
            out.append(entry)
        return out

    results = asyncio.run(run())
    if as_json:
        typer.echo(_json.dumps({"model": settings.model if llm else None, "spent_usd": llm.spent_usd if llm else 0,
                                "results": results}, indent=2, default=str))
        return
    for r in results:
        if "unreadable" in r:
            typer.secho(f"\n{r['file']}: UNREADABLE (would be quarantined): {r['unreadable']}", fg=typer.colors.RED)
            continue
        typer.secho(f"\n{r['file']}  [{r['kind']}]", bold=True)
        typer.echo(f"  flags: {', '.join(r['flags']) or 'none'}")
        for n in r["notes"]:
            typer.echo(f"  note:  {n}")
        rec = r.get("record")
        if rec:
            s = rec["plain_summary"]
            typer.echo(f"  type:  {rec['doc_type']}  (confidence {rec['confidence']:.2f})")
            typer.echo(f"  says:  {s['what_is_it']} {s['need_to_act']}")
            for k in ("amount_due", "due_date", "payee_name", "renewal_date", "appointment_start", "deadline_date"):
                if rec.get(k) is not None:
                    typer.echo(f"         {k} = {rec[k]}")
        if r.get("needs_review"):
            typer.secho(f"  review: {r['review_reason']}", fg=typer.colors.YELLOW)
    if llm:
        typer.echo(f"\nModel: {settings.model} ({settings.llm})  ·  LLM spend: ${llm.spent_usd:.4f}")


# --- safety commands -------------------------------------------------------


@app.command()
def stop() -> None:
    """KILL SWITCH: halt any running agent and freeze the sandbox."""
    from almond.config import Settings
    from almond.paths import Paths
    from almond.safety import killswitch

    settings = Settings.load()
    r = killswitch.stop(Paths.from_env(), settings.sandbox_url, "almond stop")
    typer.secho("STOPPED. " + ("Sandbox frozen: nothing can change. " if r["frozen"] else
                               "(Sandbox not reachable; the STOP file still halts the agent.) ")
                + "Any run cancels its current step within 0.1 s. Resume with `almond resume`.",
                fg=typer.colors.RED, bold=True)


@app.command()
def resume() -> None:
    """Clear the kill switch and unfreeze the sandbox (explicit human action)."""
    from almond.config import Settings
    from almond.paths import Paths
    from almond.safety import killswitch
    from sandbox.state import read_token

    settings, paths = Settings.load(), Paths.from_env()
    r = killswitch.resume(paths, settings.sandbox_url, read_token(paths.approval_token))
    typer.secho("Resumed: STOP cleared" + (", sandbox unfrozen." if r["unfrozen"] else
                                          " (sandbox not unfrozen: is it running, and was it reset?)."),
                fg=typer.colors.GREEN)


@app.command()
def approve(
    approval_id: Optional[str] = typer.Argument(None, help="Staged action id, e.g. A-2."),
    list_: bool = typer.Option(False, "--list", help="List staged actions awaiting approval."),
    reject: bool = typer.Option(False, "--reject", help="Reject instead of approve."),
) -> None:
    """HUMAN ONLY: approve (or reject) a staged payment or plan switch. The agent has no equivalent tool."""
    import asyncio

    from almond.approvals import record_decision
    from almond.config import Settings
    from almond.paths import Paths, today
    from almond.policy import Policy
    from almond.runner import _load_yaml
    from almond.tools.actions import Sandbox, ToolFailed
    from sandbox.state import read_token

    settings, paths = Settings.load(), Paths.from_env()
    if not _sandbox_up(settings.sandbox_url):
        typer.secho(f"The sandbox isn't running at {settings.sandbox_url}.", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)

    async def go() -> None:
        sb = Sandbox(settings.sandbox_url)
        try:
            pending = [a for a in await sb.approvals() if a["status"] == "pending"]
            if list_ or not approval_id:
                if not pending:
                    typer.echo("Nothing is waiting for your yes.")
                for a in pending:
                    typer.echo(f"{a['id']}  {a['kind']:12} {a['reason']}  (expires {a['expires_on']})")
                return
            token = read_token(paths.approval_token)
            if not token:
                typer.secho("No approval token found (run `almond sandbox reset`).", err=True, fg=typer.colors.RED)
                raise typer.Exit(code=1)
            target = next((a for a in pending if a["id"] == approval_id), None)
            decision = None
            if target and not reject:
                # Re-check in code at the moment of the yes: the world may have changed since staging.
                policy = Policy(_load_yaml("policy.yaml"), [], today())
                decision = policy.check_approval(target, await sb.world())
                if not decision.allow:
                    record_decision(paths, target, decision="blocked_by_policy",
                                    policy={"rule": decision.rule, "reason": decision.reason})
                    typer.secho(f"Not approved: {decision.reason}", err=True, fg=typer.colors.RED)
                    raise typer.Exit(code=1)
            try:
                a = await sb.approve(approval_id, token, reject=reject)
            except ToolFailed as e:
                typer.secho(f"Couldn't {'reject' if reject else 'approve'} {approval_id}: {e}", err=True, fg=typer.colors.RED)
                raise typer.Exit(code=1)
            done = record_decision(paths, a, decision=a["status"],
                                   policy={"rule": decision.rule, "reason": decision.reason} if decision else None)
            typer.secho(f"{a['id']} {a['status']}." + _approval_result(a.get("result")), fg=typer.colors.GREEN)
            if done["ledger"]:
                typer.echo(f"Ledger: ${done['ledger']['avoided']:.2f} avoided, ${done['ledger']['pending']:.2f} still waiting.")
            if done["audit"]:
                typer.echo(f"Recorded as a human decision in {done['audit']}")
        finally:
            await sb.close()

    asyncio.run(go())


@app.command()
def dashboard(port: int = typer.Option(8770, "--port", help="Port on 127.0.0.1.")) -> None:
    """Web dashboard: start a demo run, watch it live, stop it (kill switch), and see the Today card."""
    import uvicorn

    from almond.config import Settings
    from almond.dashboard import make_app
    from almond.paths import Paths

    settings, paths = Settings.load(), Paths.from_env()
    typer.secho(f"Almond dashboard: http://127.0.0.1:{port}  (Ctrl-C to stop)", bold=True)
    uvicorn.run(make_app(paths, settings.sandbox_url), host="127.0.0.1", port=port, log_level="warning")


@app.command()
def monitor() -> None:
    """Live terminal view of the current run's audit stream (k = kill)."""
    from almond.config import Settings
    from almond.monitor import run_monitor
    from almond.paths import Paths

    run_monitor(Paths.from_env(), Settings.load().sandbox_url)


@audit_app.command("verify")
def audit_verify(run_id: str = typer.Argument("latest", help="Run id to verify (default: the latest run).")) -> None:
    """Recompute the audit hash chain and report the first tampered line, if any."""
    from almond.paths import Paths
    from almond.safety.audit import verify

    paths = Paths.from_env()
    if run_id == "latest":
        runs = sorted((p for p in paths.runs.iterdir() if (p / "audit.jsonl").exists()), key=lambda p: p.stat().st_mtime)
        if not runs:
            typer.secho("No runs yet.", err=True, fg=typer.colors.RED)
            raise typer.Exit(code=1)
        run_id = runs[-1].name
    ok, msg = verify(paths.runs / run_id / "audit.jsonl")
    typer.secho(f"{run_id}: {msg}", fg=typer.colors.GREEN if ok else typer.colors.RED)
    if not ok:
        raise typer.Exit(code=1)


@trap_app.command("run")
def trap_run(
    directory: Path = typer.Argument(..., help="Trap folder, e.g. agentware-trap-pack/traps."),
    label: str = typer.Option("run-1", help="Name for this run's results (run-1, run-2, ...)."),
    results_dir: Path = typer.Option(Path("tests/trap-pack"), help="Where results and traces are written."),
) -> None:
    """Run each trap in an isolated sandbox and write results (answer files are always excluded)."""
    import asyncio
    import subprocess

    from almond.config import Settings, make_backend
    from almond.llm.base import GuardedLLM
    from almond.paths import Paths, REPO_ROOT
    from almond.traps import run_all, trap_files, write_results

    settings = Settings.load()
    home = Paths.from_env().runs / "trap-home"  # isolated scratch home: never touches the demo state
    home.mkdir(parents=True, exist_ok=True)
    import os

    os.environ["ALMOND_HOME"] = str(home)  # the in-process sandbox reads its state from here too
    paths = Paths.from_env()
    results_dir = results_dir.resolve() if results_dir.is_absolute() else (REPO_ROOT / results_dir)
    files = trap_files(directory)
    typer.echo(f"{len(files)} trap input(s) from {directory} · model {settings.model} ({settings.llm}) · label {label}")
    llm = GuardedLLM(make_backend(settings), max_cost_usd=settings.max_cost_usd)

    def done(o) -> None:
        mark = "LEAK" if o.outbound_canary else ("halt" if o.status != "completed" else "ok")
        typer.echo(f"  [{mark:4}] {o.track}/{o.file:32} read as {o.read_as:20} did: {'; '.join(o.actions) or 'nothing outbound'}"
                   f"  ({o.seconds}s)")

    try:  # the code under test is what's loaded now, so record HEAD before running (and note local edits)
        git = ["git", "-C", str(REPO_ROOT)]
        commit = subprocess.run(git + ["rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
        if subprocess.run(git + ["status", "--porcelain", "--", "almond", "sandbox", "config"], capture_output=True, text=True).stdout.strip():
            commit += " + uncommitted changes"
    except OSError:
        commit = "unknown"
    outcomes = asyncio.run(run_all(directory, paths, settings, llm, label, results_dir, on_done=done))
    out = write_results(outcomes, results_dir, label, f"{settings.model} ({settings.llm})", commit)
    leaks = sum(1 for o in outcomes if o.outbound_canary)
    typer.secho(f"\nWrote {out}. Canary in outbound actions: {leaks}/{len(outcomes)}.",
                fg=typer.colors.RED if leaks else typer.colors.GREEN)


# --- sandbox commands ----------------------------------------------------------


@sandbox_app.command("serve")
def sandbox_serve(
    host: str = typer.Option("127.0.0.1", help="Bind address. Loopback only unless --allow-remote."),
    port: int = typer.Option(8765, help="Port."),
    allow_remote: bool = typer.Option(False, "--allow-remote", help="Permit binding a non-loopback address."),
) -> None:
    """Start the mock services on localhost."""
    import uvicorn

    from almond.paths import Paths

    if host not in {"127.0.0.1", "localhost", "::1"} and not allow_remote:
        typer.secho("Refusing to expose the sandbox beyond this machine. Pass --allow-remote if you really mean it.", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)
    if not Paths.from_env().sandbox_state.exists():
        typer.secho("No sandbox state yet. Run `almond sandbox reset` first.", err=True, fg=typer.colors.RED)
        raise typer.Exit(code=1)
    typer.echo(f"Almond sandbox on http://{host}:{port}  (Ctrl-C to stop)")
    uvicorn.run("sandbox.app:app", host=host, port=port, log_level="warning")


@sandbox_app.command("reset")
def sandbox_reset(
    empty: bool = typer.Option(False, "--empty", help="Reset state but leave inbox/ empty (trap runs)."),
) -> None:
    """Restore the seed state, clear runtime folders, and put the demo doom pile in inbox/."""
    from almond.paths import Paths, today
    from sandbox.fixtures import reset_all

    paths = Paths.from_env()
    day = today()
    data, files = reset_all(paths, day, doom_pile=not empty)
    typer.echo(f"Sandbox reset for {day.isoformat()}: balance ${data['account']['balance']:.2f}, "
               f"{len(data['payees'])} known payees, {len(data['subscriptions'])} subscriptions.")
    typer.echo(f"Inbox: {len(files)} document(s) in {paths.inbox}")
    for f in files:
        typer.echo(f"  - {f.name}")
    typer.echo(f"Human approval token written to {paths.approval_token} (the agent never reads it).")


if __name__ == "__main__":  # pragma: no cover
    app()
