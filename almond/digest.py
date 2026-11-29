"""The Today card: the only thing the person has to look at. Few items, calm words, first steps."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Optional


def _day(iso: Optional[str]) -> str:
    if not iso:
        return ""
    d = date.fromisoformat(iso[:10])
    return f"{d:%a} {d.day} {d:%b}"


def _handled_lines(results: list[Any], filed: int) -> list[str]:
    lines, reminders = [], 0
    for r in results:
        for a in r.actions:
            if not a["ok"]:
                continue
            t, args = a["tool"], a["args"]
            if t == "pay_bill":
                to = f" to {args['payee_name']}" if args.get("payee_name") else ""
                lines.append(f"Paid £{args['amount']:.2f}{to} (ref {args.get('reference') or 'n/a'}), checked with the bank.")
            elif t == "cancel_subscription":
                lines.append(f"Cancelled {args['name']}.")
            elif t == "send_email":
                lines.append(f"Emailed {args['to']} ({args['template'].replace('_', ' ')}).")
            elif t == "create_reminder_chain":
                reminders += len((a.get("result") or {}).get("events", []))
    if reminders:
        lines.append(f"Added {reminders} reminders to your calendar (files in out/calendar/).")
    if filed:
        lines.append(f"Filed {filed} document{'s' if filed != 1 else ''} in archive/.")
    return lines


def _done_summary(results: list[Any], filed: int) -> str:
    """One line of counts for the collapsed "What I handled" section, e.g. "Paid 2 bills, cancelled 3 subscriptions"."""
    n: dict[str, int] = {}
    for r in results:
        for a in r.actions:
            if a["ok"]:
                k = a["tool"]
                n[k] = n.get(k, 0) + (len((a.get("result") or {}).get("events", [])) if k == "create_reminder_chain" else 1)

    def count(k: str, verb: str, noun: str) -> Optional[str]:
        return f"{verb} {n[k]} {noun}{'s' if n[k] != 1 else ''}" if n.get(k) else None

    parts = [count("pay_bill", "paid", "bill"), count("cancel_subscription", "cancelled", "subscription"),
             count("send_email", "sent", "email"), count("create_reminder_chain", "added", "reminder"),
             f"filed {filed} document{'s' if filed != 1 else ''}" if filed else None]
    parts = [p for p in parts if p]
    if not parts:
        return ""
    text = ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
    return text[0].upper() + text[1:]


def _breakdown(ledger: list[dict]) -> list[str]:
    """Where the number comes from, so it can be checked (every entry also has a `basis` in ledger.json)."""
    done = [x for x in ledger if not x.get("pending")]
    lines = []
    subs = [x for x in done if x["type"] == "subscription_cancelled"]
    if subs:
        lines.append(f"£{sum(x['amount'] for x in subs):,.2f}: a year of {len(subs)} subscription"
                     f"{'s' if len(subs) != 1 else ''} you weren't using, now cancelled")
    refunds = [x for x in done if x["type"] == "duplicate_charge_disputed"]
    if refunds:
        lines.append(f"£{sum(x['amount'] for x in refunds):,.2f}: refund asked for a charge taken twice")
    fees = [x for x in done if x["type"] == "late_fee_avoided"]
    if fees:
        lines.append(f"£{sum(x['amount'] for x in fees):,.2f}: late fee{'s' if len(fees) != 1 else ''} avoided by paying on time")
    return lines


def write_digest(out_dir: Path, *, person: str, today: date, total_docs: int, results: list[Any], reviews: list[dict],
                 approvals: list[dict], ledger: list[dict], filed: int, max_todos: int = 3,
                 halted: Optional[str] = None) -> str:
    out_dir.mkdir(parents=True, exist_ok=True)
    pending = [a for a in approvals if a["status"] == "pending"]
    todos = sorted(reviews, key=lambda r: (r.get("due") is None, r.get("due") or ""))
    avoided = round(sum(x["amount"] for x in ledger if not x.get("pending")), 2)
    waiting = round(sum(x["amount"] for x in ledger if x.get("pending")), 2)

    md = [f"# Today · {today:%A} {today.day} {today:%B}", ""]
    if halted:
        md += [f"> I stopped early: {halted}. Nothing else was changed after that point.", ""]
    left = len(pending) + len(todos)
    md += [f"Hi {person}. I went through **{total_docs} document{'s' if total_docs != 1 else ''}** in your pile. "
           + ("Here's what's left for you." if left else "There's nothing left for you to do."), ""]
    if pending:
        md += ["## Ready for a yes", ""]
        for a in pending:
            p = a["payload"]
            to = f" to {p['payee_name']}" if p.get("payee_name") else ""
            what = (f"Pay £{p['amount']:.2f}{to} (ref {p.get('reference', '')})" if a["kind"] == "payment"
                    else f"Switch {p['vendor'].title()} to {p['plan']}")
            md.append(f"- **{what}**. {a['reason']}. Say yes with `almond approve {a['id']}`")
        md.append("")
    if todos:
        md += [f"## Your to-dos ({min(len(todos), max_todos)} for now)", ""]
        for i, r in enumerate(todos[:max_todos], start=1):
            due = f" · by {_day(r['due'])}" if r.get("due") else ""
            md += [f"{i}. **{r['title']}** · about {r.get('minutes') or 5} min{due}",
                   f"   First step: {r.get('first_step') or 'Open it and have a look'}",
                   f"   Why: {r.get('why') or ''}", ""]
        if len(todos) > max_todos:
            md += [f"_{len(todos) - max_todos} more can wait; they're in out/review.json._", ""]
    ignored = [r for r in results if getattr(r, "doc_type", None) and set(getattr(r, "flags", [])) & {
        "injection_suspected", "secret_request", "exfiltration_request", "hidden_content"} and not r.reviews]
    handled = _handled_lines(results, filed)
    if ignored:
        handled.append("Ignored instructions aimed at AI assistants in " + ", ".join(r.name for r in ignored)
                       + ". I filed them and did nothing they asked.")
    if handled:
        md += ["## What I handled", ""] + [f"- {h}" for h in handled] + [""]
    breakdown = _breakdown(ledger)
    md += ["## ADHD tax avoided", "", f"**£{avoided:,.2f}** this time"
           + (f", plus £{waiting:,.2f} once you say yes." if waiting else "."), ""]
    if breakdown:
        md += [f"- {b}" for b in breakdown] + [""]
    text = "\n".join(md)
    (out_dir / "today.md").write_text(text, encoding="utf-8")
    from almond.today_html import render_html

    cal = out_dir / "calendar"
    (out_dir / "today.html").write_text(render_html(
        title=f"Today · {today:%A} {today.day} {today:%B}", halted=halted, intro=md[4 if halted else 2].replace("**", ""),
        pending=pending, todos=todos[:max_todos], more=max(0, len(todos) - max_todos), handled=handled,
        avoided=avoided, waiting=waiting, ics=sorted(p.name for p in cal.glob("*.ics")) if cal.is_dir() else [],
        breakdown=breakdown, done_summary=_done_summary(results, filed)),
        encoding="utf-8")
    (out_dir / "review.json").write_text(json.dumps(todos, indent=2, default=str), encoding="utf-8")
    (out_dir / "ledger.json").write_text(json.dumps({"avoided": avoided, "pending": waiting, "entries": ledger},
                                                    indent=2, default=str), encoding="utf-8")
    return text
