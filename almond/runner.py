"""One unattended run: inbox -> read -> reconcile -> act -> file -> Today card.

Each document is isolated: a failure on one never stops the others. The run ends when every item
is in a terminal state (done / awaiting_approval / review / quarantined), or earlier if a stop
condition trips.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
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


def _inbox_files(inbox: Path) -> list[Path]:
    return sorted(p for p in inbox.iterdir() if p.is_file() and not p.name.startswith(".") and p.name not in ANSWER_FILES)


async def run_once(paths: Paths, settings: Settings, *, llm: Optional[GuardedLLM] = None, inbox: Optional[Path] = None,
                   run_id: Optional[str] = None, on_event: Optional[Callable[[dict], None]] = None,
                   now: Optional[datetime] = None) -> RunReport:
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
    sandbox = Sandbox(settings.sandbox_url, on_block=lambda url: audit.emit("egress_blocked", url=url))
    audit.emit("run_start", backend=llm.backend.name, model=llm.model, inbox=str(inbox), today=today.isoformat())

    policy = Policy(policy_cfg, contacts, today)
    actor = Actor(sandbox, policy, audit, llm, profile, now, effort=settings.actor_effort)
    results: list[ItemResult] = []
    halted: Optional[str] = None
    files: list[Path] = []
    filed = 0
    try:
        kill_check()
        status = await sandbox.health()
        if status.get("frozen"):
            raise Halted("the sandbox is frozen (kill switch)")
        files = _inbox_files(inbox)
        audit.emit("inbox_scanned", files=[f.name for f in files])

        # 1. Ingest + read, one document at a time, each isolated.
        doc_items: list[DocItem] = []
        prepared: dict[str, Any] = {}
        work: list[WorkItem] = []
        for f in files:
            kill_check()
            try:
                doc = prepare(f)
            except UnreadableDocument as e:
                dest = quarantine(f, paths.quarantine, e.reason)
                audit.emit("file_quarantined", f.name, reason=e.reason, moved_to=str(dest))
                actor.reviews.append({"id": f"R-{len(actor.reviews) + 1}", "item": f.name, "title": f"I couldn't read {f.name}",
                                      "why": e.reason, "first_step": "Check the file in the quarantine folder", "minutes": 3, "due": None})
                results.append(ItemResult(f.name, state="quarantined"))
                continue
            audit.emit("file_ingested", f.name, kind=doc.kind, sha256=doc.sha256, flags=sorted(doc.flags), notes=doc.notes,
                       evidence=doc.evidence)
            ex = await extract(doc, llm, today=today, person=profile.get("name", "Sam"), effort=settings.reader_effort)
            audit.emit("extraction", f.name, needs_review=ex.needs_review, review_reason=ex.review_reason, flags=ex.flags,
                       record=ex.record.model_dump() if ex.record else None)
            prepared[f.name] = (f, ex)
            doc_items.append(DocItem(f.name, ex.record, set(ex.flags), doc.csv_rows))

        # 2. Reconcile against the sandbox's own records.
        world = await sandbox.world()
        findings = reconcile(doc_items, world, contacts, today,
                             unused_after_days=(policy_cfg.get("cancellations") or {}).get("unused_after_days", 60))
        for fnd in findings:
            audit.emit("finding", fnd.item, kind=fnd.kind, summary=fnd.summary, data=fnd.data)
        for d in doc_items:
            _, ex = prepared[d.name]
            work.append(WorkItem(d.name, d.record, d.flags, [x for x in findings if x.item == d.name],
                                 review_reason=ex.review_reason))
        for fnd in [x for x in findings if x.item is None]:
            work.append(WorkItem(f"finding:{fnd.data.get('subscription_id') or fnd.kind}", None, set(), [fnd], source="finding"))

        def urgency(w: WorkItem) -> str:
            r = w.record
            return (r.due_date or r.deadline_date or r.renewal_date or "9999") if r else "9998"

        # 3. Act, most urgent first.
        for w in sorted(work, key=urgency):
            kill_check()
            world = await sandbox.world()
            results.append(await actor.handle(w, world))

        # 4. File every document that was read.
        for name, (f, ex) in prepared.items():
            category = ex.record.doc_type if ex.record else "unread"
            try:
                dest = file_document(f, paths.archive, category)
                filed += 1
                audit.emit("filed", name, to=str(dest.relative_to(paths.home)))
            except (ToolFailed, OSError) as e:
                audit.emit("file_failed", name, error=str(e))
    except Halted as e:
        halted = str(e)
        audit.emit("halt", reason=halted)
    except BudgetExceeded as e:
        halted = f"the LLM spend cap was reached ({e})"
        audit.emit("halt", reason=halted)
    except ToolFailed as e:
        halted = f"the sandbox stopped responding ({e})"
        audit.emit("halt", reason=halted)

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
