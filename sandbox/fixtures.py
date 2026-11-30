"""Materialise the demo doom pile into inbox/ and reset everything for a fresh run.

- `*.pdf.tmpl` -> rendered text laid out as a real PDF (fpdf2), so the PDF parser is exercised.
- other files  -> rendered as UTF-8 text templates ({{today+Nd}} tokens).
- 03_statement.csv is generated from the sandbox bank, so the statement can never disagree with it.
"""

from __future__ import annotations

import csv
import io
import shutil
from datetime import date
from pathlib import Path

from fpdf import FPDF

from almond.paths import Paths, resource
from sandbox import state as st

DOOM_PILE = resource("fixtures", "doom_pile")
QUICK_EXTRAS = resource("fixtures", "quick_extras")
SKIP = {"expected.yaml", "README.md"}
# A short pile for slow machines (CPU-only): still shows a payment, a cancellation, a duplicate-charge
# dispute, an approval, a to-do, and a hidden instruction to pay a new account being refused.
QUICK_PILE = {"01_brightwave_bill.pdf.tmpl", "03_statement.csv", "05_ironhouse_gym.eml", "09_parking_fine.pdf.tmpl",
              "10_northgate_property_tax.pdf.tmpl", "14_dental_invoice.html"}


def text_to_pdf(text: str, out: Path) -> None:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    for line in text.splitlines():
        # Core PDF fonts are Latin-1 only (enough for $, £ and accents); anything else degrades visibly.
        safe = line.encode("latin-1", "replace").decode("latin-1")
        if safe.startswith("# "):
            pdf.set_font("Helvetica", style="B", size=15)
            pdf.multi_cell(0, 8, safe[2:], new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_font("Courier", size=10)
            pdf.multi_cell(0, 5.5, safe or " ", new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(out))


def statement_csv(data: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["txn_id", "date", "description", "amount_usd"])
    for t in sorted(data["transactions"], key=lambda t: (t["date"], t["txn_id"])):
        w.writerow([t["txn_id"], t["date"], t["description"], f"{t['amount']:.2f}"])
    return buf.getvalue()


def materialise_doom_pile(paths: Paths, today: date, data: dict, quick: bool = False) -> list[Path]:
    paths.inbox.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    sources = sorted(DOOM_PILE.iterdir()) + (sorted(QUICK_EXTRAS.iterdir()) if quick else [])
    for src in sources:
        if src.name in SKIP or not src.is_file() or (quick and src.name not in QUICK_PILE):
            continue
        text = st.render_text(src.read_text(encoding="utf-8"), today)
        if src.name.endswith(".pdf.tmpl"):
            dst = paths.inbox / src.name[: -len(".tmpl")]
            text_to_pdf(text, dst)
        else:
            dst = paths.inbox / src.name
            dst.write_text(text, encoding="utf-8", newline="")
        written.append(dst)
    stmt = paths.inbox / "03_statement.csv"
    stmt.write_text(statement_csv(data), encoding="utf-8", newline="")
    written.append(stmt)
    return sorted(written)


def materialise_template(src: Path, dest_dir: Path, today: date) -> Path:
    """Render one `*.tmpl` fixture (relative dates) into dest_dir; `*.pdf.tmpl` becomes a real PDF."""
    text = st.render_text(src.read_text(encoding="utf-8"), today)
    dst = dest_dir / src.name[: -len(".tmpl")]
    if dst.name.endswith(".pdf"):
        text_to_pdf(text, dst)
    else:
        dst.write_text(text, encoding="utf-8", newline="")
    return dst


def _wipe(dir_: Path, home: Path) -> None:
    resolved = dir_.resolve()
    if home not in resolved.parents:  # never delete anything outside ALMOND_HOME
        raise RuntimeError(f"Refusing to wipe {resolved}: outside {home}")
    if resolved.exists():
        shutil.rmtree(resolved)
    resolved.mkdir(parents=True)


def reset_all(paths: Paths, today: date, doom_pile: bool = True, quick: bool = False) -> tuple[dict, list[Path]]:
    """Fresh sandbox state + empty runtime folders (+ the demo doom pile in inbox/)."""
    for d in paths.runtime_dirs():
        _wipe(d, paths.home)
    data = st.reset(paths, today)
    files = materialise_doom_pile(paths, today, data, quick=quick) if doom_pile else []
    return data, files
