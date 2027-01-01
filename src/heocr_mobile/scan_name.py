"""Conservative suggestions for Android's editable Save dialog."""

from datetime import date
import re
from statistics import median

# An opaque gallery ID or camera timestamp. Preserve names chosen by the user.
_GENERATED = re.compile(r"(?:[0-9]{7,}|(?:IMG|PXL|DSC|IMG_E)[_-]?[0-9]{4,}(?:[_-][0-9]+)*)", re.I)
_PRINT_FLAGS = {"ocr_unverified", "ocr_photo_pieces", "render_dpi_reduced"}


def printed_heading(doc):
    """A short, separate title above a body of smaller print. Never use a first line alone."""
    if doc.unread or len(doc.pages) != 1 or not doc.blocks:
        return None
    # Android omits the optional desktop print line reader. Its absence is expected
    # even when Tesseract confidently read every word of this heading.
    if set(doc.flags) - {"line_reader_unavailable"}:
        return None
    page = doc.pages[0]
    route = page.signals.get("hw_page_auto") or {}
    if (route.get("handwritten") is not False or route.get("routed") or route.get("print_weak") is not False
            or page.signals.get("hw_page_manuscript")):
        return None
    if any("handwrit" in flag for flag in page.flags):
        return None
    block = doc.blocks[0]
    if (block.kind not in ("heading", "text") or block.source != "ocr" or len(block.lines or ()) != 1
            or block.repairs or set(block.flags) - _PRINT_FLAGS):
        return None
    line = block.lines[0]
    text = line.text.strip()
    words = text.split()
    if (line.flags or block.text.strip() != text or not 1 <= len(words) <= 4
            or not 3 <= len(text) <= 60 or not any(c.isalpha() for c in text)):
        return None

    # Require the score for this line alone. The reader can also report individual words.
    ocr = block.ocr or {}
    if (ocr.get("engine") != "tesseract" or ocr.get("words") != len(words)
            or not 95 <= (ocr.get("mean_confidence") or 0) <= 100):
        return None
    if line.words and ([w["text"] for w in line.words] != words
                       or any(w["confidence"] < 90 for w in line.words)):
        return None
    body = [row.bbox for other in doc.blocks[1:] if other.kind == "text" for row in other.lines or ()]
    if len(body) < 3 or not line.bbox:
        return None
    left, top, right, bottom = line.bbox
    height = median(box[3] - box[1] for box in body)
    if (not 0 < height <= (bottom - top) / 1.35 or top > page.height / 4
            or min(box[1] for box in body) < bottom + height
            or abs((left + right) / 2 - page.width / 2) > page.width / 8):
        return None
    # Keep letters, numbers, spaces and hyphens. No paths, control characters or device names.
    clean = " ".join("".join(c if c.isalnum() or c == "-" else " " for c in text).split()).strip("- ")
    if (not clean or len(clean.encode()) > 200
            or re.fullmatch(r"CON|PRN|AUX|NUL|COM[0-9¹²³]|LPT[0-9¹²³]", clean, re.I)):
        return None
    return clean


def save_stem(stem, doc):
    from heocr.api import IMAGE_FORMATS

    if not _GENERATED.fullmatch(stem) or doc.format not in IMAGE_FORMATS:
        return stem
    return printed_heading(doc) or f"scan-{date.today().isoformat()}"
