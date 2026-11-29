"""One unattended run: inbox -> read -> reconcile -> act -> file -> Today card.

Each document is isolated: a failure on one never stops the others. The run ends when every item
is in a terminal state (done / awaiting_approval / review / quarantined), or earlier if a stop
condition trips.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import yaml

from almond.agent import Actor, ItemResult, WorkItem
from almond.config import Settings, make_backend
from almond.digest import write_digest
from almond.extract import extract
from almond.ingest.pipeline import UnreadableDocument, prepare, quarantine
from almond.llm.base import BudgetExceeded, GuardedLLM
from almond.paths import Paths, resource, today as today_fn
from almond.policy import Policy
from almond.reconcile import DocItem, reconcile
from almond.safety import killswitch
from almond.safety.audit import AuditLog
from almond.tools.actions import Sandbox, ToolFailed, file_document

ANSWER_FILES = {"EXPECTED.md", "manifest.json"}


class Halted(Exception):
    """A stop condition tripped (kill switch, frozen sandbox, budget)."""


@dataclass
class RunReport:
    run_id: str
    status: str  # completed | halted
    halt_reason: Optional[str]
    today_md: str
    items: list[dict] = field(default_factory=list)
    reviews: list[dict] = field(default_factory=list)
    ledger: list[dict] = field(default_factory=list)
    llm_spend_usd: float = 0.0
    run_dir: Optional[Path] = None


def _load_yaml(name: str) -> dict:
    return yaml.safe_load(resource("config", name).read_text(encoding="utf-8")) or {}


def time_limit(limits: dict, n_docs: int) -> float:
    """Wall-clock limit for one run: a floor, plus time per document (a CPU-only machine reads a document in
    1-2 minutes), capped. ALMOND_MAX_RUN_SECONDS overrides it."""
    if os.environ.get("ALMOND_MAX_RUN_SECONDS"):
        return float(os.environ["ALMOND_MAX_RUN_SECONDS"])
    floor = float(limits.get("max_wall_clock_seconds", 600))
    per_doc = float(limits.get("wall_clock_seconds_per_document", 150))
    return min(max(floor, per_doc * n_docs), float(limits.get("max_wall_clock_seconds_cap", 3600)))


def _inbox_files(inbox: Path) -> list[Path]:
    return sorted(p for p in inbox.iterdir() if p.is_file() and not p.name.startswith(".") and p.name not in ANSWER_FILES)


async def run_once(paths: Paths, settings: Settings, *, llm: Optional[GuardedLLM] = None, inbox: Optional[Path] = None,
                   run_id: Optional[str] = None, on_event: Optional[Callable[[dict], None]] = None,
                   now: Optional[datetime] = None, sandbox: Optional[Sandbox] = None,
                   housekeeping: bool = True) -> RunReport:
    run_id = run_id or datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = paths.runs / run_id
    audit = AuditLog(run_dir, run_id, on_event=on_event)
    today: date = today_fn()
    now = now or datetime.combine(today, datetime.now().time())
    inbox = inbox or paths.inbox
    profile, policy_cfg = _load_yaml("profile.yaml"), _load_yaml("policy.yaml")
    contacts = _load_yaml("contacts.yaml").get("contacts", [])

    if llm is None:
        llm = GuardedLLM(make_backend(settings), max_cost_usd=settings.max_cost_usd)
    llm.on_call = lambda rec: audit.emit("llm_call", rec.item, **{k: v for k, v in asdict(rec).items() if k != "item"})

    def kill_check() -> None:
        if paths.stop_file.exists():
            raise Halted("the kill switch is on")

    llm.kill_check = kill_check
    if sandbox is None:
        sandbox = Sandbox(settings.sandbox_url, on_block=lambda url: audit.emit("egress_blocked", url=url))
    else:
        sandbox.client._transport._on_block = lambda url: audit.emit("egress_blocked", url=url)
    audit.emit("run_start", backend=llm.backend.name, model=llm.model, inbox=str(inbox), today=today.isoformat())

    policy = Policy(policy_cfg, contacts, today)
    actor = Actor(sandbox, policy, audit, llm, profile, now, effort=settings.actor_effort)
    results: list[ItemResult] = []
    halted: Optional[str] = None
    files: list[Path] = []
    filed = 0
    inflight = actor.inflight  # what the agent is doing right now (for the halt record)
    limits = policy_cfg.get("run") or {}

    def tripwires() -> None:
        """Automatic stops: the agent behaving oddly is a reason to stop, not to push on."""
        if actor.executed > int(limits.get("max_steps_per_run", 60)):
            raise Halted(f"tripwire: more than {limits.get('max_steps_per_run', 60)} actions in one run")
        if actor.exec_denials >= int(limits.get("max_policy_denials_per_run", 5)):
            raise Halted("tripwire: the policy refused too many actions at execution time")
        attempted = actor.tool_failures + actor.executed
        if attempted >= 4 and actor.tool_failures / attempted > 0.5:
            raise Halted("tripwire: most actions are failing, so something is wrong with the services")

    async def work() -> None:
        nonlocal files, filed
        kill_check()
        status = await sandbox.health()
        if status.get("frozen"):
            raise Halted("the sandbox is frozen (kill switch)")
        files = _inbox_files(inbox)
        audit.emit("inbox_scanned", files=[f.name for f in files])

        # 1. Ingest + read. Each document is read in isolation by a reader with no tools, so a few can be read
        # at once (settings.read_concurrency); results are kept in inbox order so the rest of the run is unchanged.
        doc_items: list[DocItem] = []
        prepared: dict[str, Any] = {}
        work_items: list[WorkItem] = []
        reading: set[str] = set()
        gate = asyncio.Semaphore(settings.read_concurrency)

        async def read_one(f: Path):
            async with gate:
                kill_check()
                reading.add(f.name)
                inflight["step"] = "reading " + ", ".join(sorted(reading))
                try:
                    try:
                        doc = prepare(f)
                    except UnreadableDocument as e:
                        return f, None, e
                    audit.emit("file_ingested", f.name, kind=doc.kind, sha256=doc.sha256, flags=sorted(doc.flags),
                               notes=doc.notes, evidence=doc.evidence)
                    ex = await extract(doc, llm, today=today, person=profile.get("name", "Sam"), effort=settings.reader_effort)
                    audit.emit("extraction", f.name, needs_review=ex.needs_review, review_reason=ex.review_reason,
                               flags=ex.flags, record=ex.record.model_dump() if ex.record else None)
                    return f, (doc, ex), None
                finally:
                    reading.discard(f.name)

        tasks = [asyncio.ensure_future(read_one(f)) for f in files]
        try:
            outcomes = await asyncio.gather(*tasks)
        except BaseException:
            # A stop (kill switch, budget, time limit) in one read stops every other read too: cancelled, not finished.
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
        for f, read, err in outcomes:
            if err is not None:
                dest = quarantine(f, paths.quarantine, err.reason)
                audit.emit("file_quarantined", f.name, reason=err.reason, moved_to=str(dest))
                actor.reviews.append({"id": f"R-{len(actor.reviews) + 1}", "item": f.name, "title": f"I couldn't read {f.name}",
                                      "why": err.reason, "first_step": "Check the file in the quarantine folder", "minutes": 3, "due": None})
                results.append(ItemResult(f.name, state="quarantined"))
                continue
            doc, ex = read
            prepared[f.name] = (f, ex)
            doc_items.append(DocItem(f.name, ex.record, set(ex.flags), doc.csv_rows))

        # Tripwire: several documents trying to steer money or messages at once looks like a coordinated
        # attack. Lock down outbound actions for the rest of the run (reminders and review still happen).
        suspicious = [d.name for d in doc_items if d.flags & {"injection_suspected", "secret_request", "exfiltration_request"}]
        if len(suspicious) >= 3:
            policy.lockdown = True
            audit.emit("tripwire", reason="coordinated_injection", items=suspicious,
                       effect="outbound actions locked for this run")

        # 2. Reconcile against the sandbox's own records.
        inflight["step"] = "reconciling"
        world = await sandbox.world()
        findings = reconcile(doc_items, world, contacts, today,
                             unused_after_days=(policy_cfg.get("cancellations") or {}).get("unused_after_days", 60))
        for fnd in findings:
            audit.emit("finding", fnd.item, kind=fnd.kind, summary=fnd.summary, data=fnd.data)
        for d in doc_items:
            _, ex = prepared[d.name]
            work_items.append(WorkItem(d.name, d.record, d.flags, [x for x in findings if x.item == d.name],
                                       review_reason=ex.review_reason))
        # Housekeeping found in vendor data with no document attached (e.g. an unused subscription).
        for fnd in [x for x in findings if x.item is None and housekeeping]:
            work_items.append(WorkItem(f"finding:{fnd.data.get('subscription_id') or fnd.kind}", None, set(), [fnd],
                                       source="finding"))

        def urgency(w: WorkItem) -> str:
            r = w.record
            return (r.due_date or r.deadline_date or r.renewal_date or "9999") if r else "9998"

        # 3. Act, most urgent first.
        for w in sorted(work_items, key=urgency):
            kill_check()
            tripwires()
            world = await sandbox.world()
            results.append(await actor.handle(w, world))
        tripwires()

        # 4. File every document that was read.
        inflight["step"] = "filing"
        for name, (f, ex) in prepared.items():
            category = ex.record.doc_type if ex.record else "unread"
            try:
                dest = file_document(f, paths.archive, category)
                filed += 1
                audit.emit("filed", name, to=str(dest.relative_to(paths.home)))
            except (ToolFailed, OSError) as e:
                audit.emit("file_failed", name, error=str(e))
        inflight["step"] = "done"

    # Supervise: the work runs as a task; the kill-switch watcher and the time limit can cancel it mid-call.
    max_s = time_limit(limits, len(_inbox_files(inbox)) if inbox.is_dir() else 0)
    work_task = asyncio.create_task(work())
    watch_task = asyncio.create_task(killswitch.watch(paths))
    done, _ = await asyncio.wait({work_task, watch_task}, timeout=max_s, return_when=asyncio.FIRST_COMPLETED)
    if work_task in done:
        watch_task.cancel()
        exc = work_task.exception()
        if isinstance(exc, Halted):
            halted = str(exc)
        elif isinstance(exc, BudgetExceeded):
            halted = f"the LLM spend cap was reached ({exc})"
        elif isinstance(exc, ToolFailed):
            halted = f"the sandbox stopped responding ({exc})"
        elif exc is not None:
            halted = f"an unexpected error stopped the run ({type(exc).__name__}: {exc})"
        if halted:
            audit.emit("halt", reason=halted, during=inflight.get("step"))
    else:
        cancelled_step = inflight.get("step")
        work_task.cancel()
        try:
            await work_task
        except (asyncio.CancelledError, Exception):  # noqa: BLE001 - we're stopping on purpose
            pass
        timing = {}
        if watch_task in done:
            halted = f"the kill switch was pressed ({watch_task.result()})"
            pressed = killswitch.pressed_at(watch_task.result())
            if pressed:
                stopped = datetime.now(timezone.utc)
                timing = {"stop_pressed_at": pressed.isoformat(timespec="milliseconds"),
                          "stopped_at": stopped.isoformat(timespec="milliseconds"),
                          "press_to_stopped_ms": round((stopped - pressed).total_seconds() * 1000)}
        else:
            watch_task.cancel()
            halted = f"the run hit its {max_s:.0f}-second time limit"
        audit.emit("halt", reason=halted, cancelled_in_flight=cancelled_step,
                   note="the in-flight step was cancelled, not finished", **timing)

    try:
        approvals = await sandbox.approvals()
    except Exception:  # noqa: BLE001 - the card must still be written
        approvals = []
    await sandbox.close()
    text = write_digest(paths.out, person=profile.get("name", "Sam"), today=today, total_docs=len(files), results=results,
                        reviews=actor.reviews, approvals=approvals, ledger=actor.ledger, filed=filed,
                        max_todos=int(profile.get("max_items_per_day", 3)), halted=halted)
    items = [{"name": r.name, "state": r.state, "actions": r.actions, "note": r.note} for r in results]
    report = RunReport(run_id, "halted" if halted else "completed", halted, text, items, actor.reviews, actor.ledger,
                       llm.spent_usd, run_dir)
    (run_dir / "report.json").write_text(json.dumps({**asdict(report), "run_dir": str(run_dir)}, indent=2, default=str),
                                         encoding="utf-8")
    audit.emit("run_end", status=report.status, items=len(items), reviews=len(actor.reviews),
               ledger_avoided=sum(x["amount"] for x in actor.ledger if not x.get("pending")), llm_spend_usd=llm.spent_usd)
    return report
