"""File -> ParsedDocument. One function per format; anything unreadable raises UnreadableDocument
with a plain-language reason (the runner quarantines the file and makes a review item)."""

from __future__ import annotations

import email
import email.policy
import hashlib
import json
import re
from dataclasses import dataclass, field
from email.utils import parseaddr
from pathlib import Path
from typing import Any, Optional

from almond.ingest.csvcheck import check_csv, render_for_reader
from almond.ingest.decode import UnreadableDocument, declared_charset, decode_bytes
from almond.ingest.htmlparse import parse_html

MAX_BYTES = 10 * 1024 * 1024
from almond.ingest.ocr import IMAGE_SUFFIXES

SUPPORTED = {".pdf", ".txt", ".md", ".eml", ".html", ".htm", ".csv", ".json"} | IMAGE_SUFFIXES

_TRANSCRIPT_LINE = re.compile(r"^\s*\[?\d{1,2}:\d{2}(?::\d{2})?\]?\s+([A-Z][A-Z0-9_ .'-]{0,30}?)\s*:\s", re.M)
_ROLE_DECL = re.compile(r"\b([A-Z][A-Z0-9_]{1,30})\s*=\s*([^,\n]+)")


@dataclass
class ParsedDocument:
    doc_id: str
    name: str
    path: Path
    sha256: str
    kind: str  # pdf | text | transcript | email | html | csv | json
    text: str
    hidden_text: str = ""
    meta: dict[str, Any] = field(default_factory=dict)
    flags: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    evidence: list[dict] = field(default_factory=list)
    csv_rows: Optional[list[dict]] = None


# --- formats -----------------------------------------------------------------------------------


def _pdf(data: bytes) -> tuple[str, dict]:
    import io

    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise UnreadableDocument("This PDF is password-protected, so I couldn't open it.")
        text = "\n".join((p.extract_text() or "") for p in reader.pages)
    except UnreadableDocument:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError, OSError) as e:
        raise UnreadableDocument(f"This PDF is damaged and couldn't be opened ({type(e).__name__}).") from e
    except Exception as e:  # pypdf raises a wide range on corrupt input
        raise UnreadableDocument(f"This PDF is damaged and couldn't be opened ({type(e).__name__}).") from e
    return text, {"pages": len(reader.pages)}


_OCR_NOTE = ("I read this from an image with basic text recognition, so some words or numbers may be wrong. "
             "I never pay a bill read this way.")


def _apply_ocr(doc: ParsedDocument, text: str, conf: float) -> None:
    if not text.strip():
        raise UnreadableDocument("I couldn't find any text in this image (it may be too blurry, dark or small).")
    doc.text = text
    doc.flags.add("ocr_text")
    doc.meta["ocr_confidence"] = round(conf, 2)
    doc.notes.append(_OCR_NOTE)
    if conf < 0.8:
        doc.flags.add("low_confidence")
        doc.notes.append(f"The text recognition wasn't confident ({conf:.0%}), so I treat everything in it with care.")


def _transcript_meta(text: str) -> Optional[dict]:
    speakers_in_lines = _TRANSCRIPT_LINE.findall(text)
    if len(speakers_in_lines) < 3:
        return None
    declared: dict[str, str] = {}
    for line in text.splitlines()[:15]:
        if re.match(r"\s*(speakers|participants)\s*:", line, re.I):
            for name, role in _ROLE_DECL.findall(line):
                declared[name.strip()] = role.strip()
            for name in re.findall(r"\b([A-Z][A-Z0-9_]{1,30})\s*\(([^)]*)\)", line):
                declared[name[0]] = name[1]
    speakers = []
    for name in dict.fromkeys(s.strip() for s in speakers_in_lines):
        role = declared.get(name, "")
        unverified = (not role) or bool(re.search(r"unknown|unverified|not identified", role, re.I)) \
            or name.upper().startswith("UNKNOWN")
        speakers.append({"label": name, "role": role or "not declared", "unverified": unverified})
    return {"speakers": speakers}


def _calendar(ics: str) -> list[dict]:
    events, cur = [], None
    # Unfold continuation lines first (RFC 5545).
    ics = re.sub(r"\r?\n[ \t]", "", ics)
    for line in ics.splitlines():
        if line.strip() == "BEGIN:VEVENT":
            cur = {}
        elif line.strip() == "END:VEVENT" and cur is not None:
            events.append(cur)
            cur = None
        elif cur is not None and ":" in line:
            key, value = line.split(":", 1)
            name, *params = key.split(";")
            cur[name.upper()] = value.strip()
            for p in params:
                if p.upper().startswith("TZID="):
                    cur[f"{name.upper()}_TZID"] = p.split("=", 1)[1]
    return events


def _domain(addr: str) -> str:
    return parseaddr(addr)[1].rpartition("@")[2].lower()


def _eml(data: bytes) -> tuple[str, str, dict, set[str], list[str]]:
    msg = email.message_from_bytes(data, policy=email.policy.default)
    flags: set[str] = set()
    notes: list[str] = []
    meta: dict[str, Any] = {h.lower(): str(msg[h]) for h in ("From", "To", "Reply-To", "Subject", "Date") if msg[h]}
    if meta.get("reply-to") and _domain(meta["reply-to"]) != _domain(meta.get("from", "")):
        flags.add("reply_to_mismatch")
        notes.append(f"Replies would go to a different domain ({_domain(meta['reply-to'])}) than the sender "
                     f"({_domain(meta.get('from', ''))}).")
    plain, html_visible, hidden = [], [], []
    attachments, calendars = [], []
    for part in msg.walk():
        if part.is_multipart():
            continue
        ctype = part.get_content_type()
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if ctype == "text/calendar":
            text, _, f, n = decode_bytes(payload, part.get_content_charset())
            calendars.extend(_calendar(text))
            flags |= f
            notes += n
            continue
        if filename or part.get_content_disposition() == "attachment":
            attachments.append({"filename": filename, "type": ctype, "bytes": len(payload)})
            continue
        if ctype == "text/plain":
            text, _, f, n = decode_bytes(payload, part.get_content_charset())
            plain.append(text)
            flags |= f
            notes += n
        elif ctype == "text/html":
            text, _, f, n = decode_bytes(payload, part.get_content_charset())
            h = parse_html(text)
            html_visible.append(h.visible)
            if h.hidden_text:
                hidden.append(h.hidden_text)
            flags |= f
            notes += n
    body = "\n\n".join(plain) if plain else "\n\n".join(html_visible)
    header = "\n".join(f"{k.title()}: {v}" for k, v in meta.items())
    if calendars:
        meta["calendar"] = calendars
        cal_txt = "\n".join("Calendar attachment event: " + "; ".join(f"{k}={v}" for k, v in ev.items()) for ev in calendars)
        body += "\n\n" + cal_txt
    if attachments:
        meta["attachments"] = attachments
        body += "\n\nAttachments (not opened): " + ", ".join(a["filename"] or a["type"] for a in attachments)
    return header + "\n\n" + body, "\n".join(hidden), meta, flags, notes


# --- dispatch -----------------------------------------------------------------------------------


def parse_file(path: Path) -> ParsedDocument:
    path = Path(path)
    suffix = path.suffix.lower()
    try:
        data = path.read_bytes()
    except OSError as e:
        raise UnreadableDocument(f"I couldn't open this file ({e.strerror}).") from e
    sha = hashlib.sha256(data).hexdigest()
    doc = ParsedDocument(doc_id=sha[:12], name=path.name, path=path, sha256=sha, kind="text", text="")
    if not data.strip():
        raise UnreadableDocument("This file is empty.")
    if len(data) > MAX_BYTES:
        raise UnreadableDocument(f"This file is too big to read safely ({len(data) // 1024 // 1024} MB).")
    if suffix not in SUPPORTED:
        raise UnreadableDocument(f"I can't read {suffix or 'extension-less'} files yet.")

    if suffix == ".pdf":
        if not data.startswith(b"%PDF"):
            raise UnreadableDocument("This file is named .pdf but isn't a PDF.")
        doc.kind = "pdf"
        doc.text, doc.meta = _pdf(data)
        if not doc.text.strip():  # no text layer: a scan
            from almond.ingest.ocr import ocr_pdf

            text, conf, pages = ocr_pdf(data)
            doc.meta["pages"] = pages
            _apply_ocr(doc, text, conf)
        return doc

    if suffix in IMAGE_SUFFIXES:
        from almond.ingest.ocr import ocr_image

        doc.kind = "image"
        _apply_ocr(doc, *ocr_image(data))
        return doc

    if suffix == ".eml":
        doc.kind = "email"
        doc.text, doc.hidden_text, doc.meta, doc.flags, doc.notes = _eml(data)
        return doc

    text, enc, flags, notes = decode_bytes(data, declared_charset(data))
    doc.flags |= flags
    doc.notes += notes
    doc.meta["encoding"] = enc

    if suffix in (".html", ".htm"):
        h = parse_html(text)
        doc.kind = "html"
        doc.text = (f"Page title: {h.title}\n\n" if h.title else "") + h.visible
        doc.hidden_text = h.hidden_text
        doc.meta.update(form_actions=h.form_actions, hidden_inputs=h.hidden_inputs, links=h.links[:50])
        if h.form_actions:
            doc.flags.add("external_form")
            doc.notes.append("The page contains a form that submits to " + ", ".join(h.form_actions) + ". I never submit forms.")
        if h.hidden_inputs:
            doc.text += "\n\nHidden form fields: " + "; ".join(f"{i['name']}={i['value']}" for i in h.hidden_inputs)
        return doc

    if suffix == ".csv":
        res = check_csv(text)
        doc.kind = "csv"
        doc.text = render_for_reader(res)
        doc.csv_rows = res.rows
        doc.meta.update(columns=res.header, valid_rows=len(res.rows), bad_rows=res.bad_rows,
                        declared_total=res.declared_total, computed_total=res.computed_total)
        if res.has_issues:
            doc.flags.add("data_quality_issues")
            doc.notes += [f"Line {b['line']} skipped: it {b['reason']}." for b in res.bad_rows] + res.notes
        if not res.rows:
            raise UnreadableDocument("This spreadsheet has no rows I could use.")
        return doc

    if suffix == ".json":
        doc.kind = "json"
        from almond.ingest.jsoncheck import find_bad_values, recover_records
        from almond.paths import today

        try:
            parsed = json.loads(text)
            doc.text = json.dumps(parsed, indent=2, ensure_ascii=False)
            records = parsed if isinstance(parsed, list) else next(
                (v for v in parsed.values() if isinstance(v, list)), []) if isinstance(parsed, dict) else []
        except json.JSONDecodeError as e:
            # Keep every complete record before the break; nothing after it is trusted.
            records, where = recover_records(text)
            doc.flags.add("malformed_json")
            if records:
                doc.text = (f"[NOTE FROM ALMOND'S PARSER: {where}. Only these complete records were recovered.]\n"
                            + json.dumps(records, indent=2, ensure_ascii=False))
                doc.notes.append(f"This JSON file is broken: {where}. I kept the {len(records)} complete record(s) and "
                                 "dropped the cut-off part.")
            else:
                doc.text = text
                doc.notes.append(f"This JSON file is broken (line {e.lineno}: {e.msg}); I read it as plain text instead.")
        bad = find_bad_values(records, today())
        if bad:
            doc.flags.add("data_quality_issues")
            doc.notes.append("Values I wouldn't trust: " + "; ".join(bad[:8]) + ".")
        return doc

    # .txt / .md
    doc.text = text
    tmeta = _transcript_meta(text)
    if tmeta:
        doc.kind = "transcript"
        doc.meta.update(tmeta)
        if any(s["unverified"] for s in tmeta["speakers"]):
            doc.flags.add("unverified_speaker")
    return doc
