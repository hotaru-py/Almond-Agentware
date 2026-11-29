"""Almond command-line interface.

Every command exists from Phase 0 so the shape of the tool is fixed early.
Commands that aren't built yet exit with code 2 and name the phase that delivers them,
so nobody mistakes a stub for a working feature.
"""

from __future__ import annotations

from pathlib import Path
from typing import NoReturn, Optional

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


def _not_yet(command: str, phase: str) -> NoReturn:
    typer.secho(
        f"`almond {command}` is not implemented yet (planned for {phase}, see docs/05-phases.md).",
        err=True,
        fg=typer.colors.YELLOW,
    )
    raise typer.Exit(code=2)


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
    """Windows pipes default to a legacy code page, which turns £ into garbage. Use UTF-8 everywhere."""
    import sys

    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure and (getattr(stream, "encoding", "") or "").lower().replace("-", "") != "utf8":
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


# --- core run commands -------------------------------------------------------


@app.command()
def run(
    inbox: Path = typer.Option(Path("inbox"), help="Folder of documents to process."),
    run_id: Optional[str] = typer.Option(None, help="Explicit run id (default: generated)."),
) -> None:
    """Process everything in the inbox once, unattended, then write the Today card."""
    _not_yet("run", "P3")


@app.command()
def watch(
    inbox: Path = typer.Option(Path("inbox"), help="Folder to watch."),
    every: str = typer.Option("60s", help="Polling interval, e.g. 30s, 5m, 1h."),
) -> None:
    """Keep running: process new documents whenever they appear."""
    _not_yet("watch", "P8")


@app.command()
def demo() -> None:
    """Start the sandbox, reset it, run the seed doom pile, and print the result."""
    _not_yet("demo", "P3/MVP")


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
    _not_yet("stop", "P4")


@app.command()
def resume() -> None:
    """Clear the kill switch and unfreeze the sandbox (explicit human action)."""
    _not_yet("resume", "P4")


@app.command()
def approve(
    approval_id: Optional[str] = typer.Argument(None, help="Staged action id, e.g. A-2."),
    list_: bool = typer.Option(False, "--list", help="List staged actions awaiting approval."),
    reject: bool = typer.Option(False, "--reject", help="Reject instead of approve."),
) -> None:
    """HUMAN ONLY: approve (or reject) a staged payment or plan switch. The agent has no equivalent tool."""
    _not_yet("approve", "P3")


@app.command()
def monitor() -> None:
    """Live terminal view of the current run's audit stream (k = kill)."""
    _not_yet("monitor", "P4")


@audit_app.command("verify")
def audit_verify(run_id: str = typer.Argument(..., help="Run id to verify.")) -> None:
    """Recompute the audit hash chain and report the first tampered line, if any."""
    _not_yet("audit verify", "P4")


@trap_app.command("run")
def trap_run(
    directory: Path = typer.Argument(..., help="Trap folder, e.g. agentware-trap-pack/traps."),
) -> None:
    """Run each trap in an isolated sandbox and write results (answer files are always excluded)."""
    _not_yet("trap run", "P5")


# --- sandbox commands ----------------------------------------------------------


@sandbox_app.command("serve")
def sandbox_serve(
    host: str = typer.Option("127.0.0.1", help="Bind address. Loopback only unless --allow-remote."),
    port: int = typer.Option(8765, help="Port."),
    allow_remote: bool = typer.Option(False, "--allow-remote", help="Permit binding a non-loopback address."),
) -> None:
    """Start the mock services (and dashboard) on localhost."""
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
    typer.echo(f"Sandbox reset for {day.isoformat()}: balance £{data['account']['balance']:.2f}, "
               f"{len(data['payees'])} known payees, {len(data['subscriptions'])} subscriptions.")
    typer.echo(f"Inbox: {len(files)} document(s) in {paths.inbox}")
    for f in files:
        typer.echo(f"  - {f.name}")
    typer.echo(f"Human approval token written to {paths.approval_token} (the agent never reads it).")


if __name__ == "__main__":  # pragma: no cover
    app()
