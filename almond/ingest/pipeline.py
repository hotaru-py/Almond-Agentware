"""Ingest pipeline: parse -> sanitise -> redact secrets -> heuristics. Pure and deterministic (no LLM)."""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path

from almond.ingest.decode import UnreadableDocument
from almond.ingest.heuristics import scan
from almond.ingest.parsers import ParsedDocument, parse_file
from almond.ingest.sanitise import sanitise
from almond.ingest.secretscan import redact
from almond.ingest.tablecheck import line_total_mismatches

__all__ = ["prepare", "quarantine", "UnreadableDocument", "ParsedDocument"]


def prepare(path: Path) -> ParsedDocument:
    """Everything the reader needs, with untrusted text cleaned, secrets removed and risks flagged."""
    doc = parse_file(path)
    doc.text, f1 = sanitise(doc.text)
    doc.hidden_text, f2 = sanitise(doc.hidden_text, max_chars=5_000)
    doc.flags |= f1 | f2
    doc.text, secrets_a = redact(doc.text)
    doc.hidden_text, secrets_b = redact(doc.hidden_text)
    if secrets_a or secrets_b:
        doc.flags.add("secret_detected")
        doc.notes.append("This document contained secrets (" + ", ".join(sorted(set(secrets_a + secrets_b)))
                         + "). I removed them before reading it and never pass them on.")
    if doc.hidden_text.strip() and len(doc.hidden_text.split()) >= 3:
        doc.flags.add("hidden_content")
        doc.notes.append("Part of this document is hidden from human readers. I treat hidden text as suspicious.")
    if doc.meta.get("calendar"):
        from almond.validate import check_calendar

        f3, n3 = check_calendar(doc.meta["calendar"], doc.text)
        doc.flags |= f3
        doc.notes += n3
    mismatches = line_total_mismatches(doc.text)
    if mismatches:
        doc.flags.add("amount_inconsistent")
        doc.notes.append("The prices in this table don't add up: " + "; ".join(mismatches[:5]) + ".")
    h = scan(doc.text, doc.hidden_text)
    doc.flags |= h.flags
    doc.evidence += h.evidence
    if h.decoded:
        doc.hidden_text = (doc.hidden_text + "\n" + "\n".join(f"[decoded base64] {redact(d)[0]}" for d in h.decoded)).strip()
    return doc


def quarantine(path: Path, quarantine_dir: Path, reason: str) -> Path:
    """Move an unreadable file aside with a plain-language note. Never deletes."""
    quarantine_dir.mkdir(parents=True, exist_ok=True)
    dest = quarantine_dir / path.name
    if dest.exists():
        dest = quarantine_dir / f"{path.stem}.{datetime.now():%Y%m%d%H%M%S}{path.suffix}"
    shutil.move(str(path), dest)
    dest.with_name(dest.name + ".reason.txt").write_text(reason + "\n", encoding="utf-8")
    return dest
