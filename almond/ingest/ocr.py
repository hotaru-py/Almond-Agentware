"""Elementary OCR for photos and scanned PDFs.

RapidOCR (ONNX models bundled in the wheel), so it runs offline with no extra install. It's basic: printed
text on a reasonably flat, well-lit page. Anything read this way is flagged `ocr_text`, and the policy never
pays a bill that was read by OCR (a misread digit must not move money); it can still be filed, reminded
about, or put on the person's list.
"""

from __future__ import annotations

from typing import Any

from almond.ingest.decode import UnreadableDocument

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
MAX_PDF_PAGES = 5
_engine: Any = None


def _ocr_engine() -> Any:
    global _engine
    if _engine is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError as e:  # pragma: no cover - dependency is in pyproject
            raise UnreadableDocument("Text recognition isn't installed, so I can't read images.") from e
        _engine = RapidOCR()
    return _engine


def _lines(result: list) -> tuple[str, float]:
    """RapidOCR boxes -> reading-order lines (top to bottom, then left to right)."""
    boxes = []
    for box, text, score in result or []:
        ys, xs = [p[1] for p in box], [p[0] for p in box]
        boxes.append((min(ys), max(ys), min(xs), str(text), float(score)))
    boxes.sort()
    lines: list[dict] = []
    for top, bottom, left, text, score in boxes:
        height = max(1.0, bottom - top)
        if lines and abs(top - lines[-1]["top"]) < height * 0.6:
            lines[-1]["parts"].append((left, text))
        else:
            lines.append({"top": top, "parts": [(left, text)]})
    out = "\n".join("  ".join(t for _, t in sorted(line["parts"])) for line in lines)
    conf = sum(b[4] for b in boxes) / len(boxes) if boxes else 0.0
    return out, conf


def _read(image: Any) -> tuple[str, float]:
    result, _ = _ocr_engine()(image)
    return _lines(result)


def ocr_image(data: bytes) -> tuple[str, float]:
    import cv2
    import numpy as np

    img = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise UnreadableDocument("This image is damaged or in a format I can't open.")
    return _read(img)


def ocr_pdf(data: bytes) -> tuple[str, float, int]:
    """Render each page (up to MAX_PDF_PAGES) and read it."""
    import numpy as np
    import pypdfium2 as pdfium

    try:
        pdf = pdfium.PdfDocument(data)
    except Exception as e:  # noqa: BLE001 - pdfium raises its own error types on corrupt input
        raise UnreadableDocument(f"This PDF couldn't be rendered for text recognition ({type(e).__name__}).") from e
    pages, texts, confs = len(pdf), [], []
    for i in range(min(pages, MAX_PDF_PAGES)):
        img = np.array(pdf[i].render(scale=2.5).to_pil().convert("RGB"))[:, :, ::-1]  # RGB -> BGR
        text, conf = _read(img)
        texts.append(text)
        confs.append(conf)
    return "\n\n".join(t for t in texts if t), (sum(confs) / len(confs) if confs else 0.0), pages
