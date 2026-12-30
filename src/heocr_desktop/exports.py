"""What "Save" writes, for the desktop and Android apps alike: one function per format, as bytes.

- ``txt``: the plain text, UTF-8 **with a byte-order mark**, so Windows Notepad and older Windows tools
  show the Hebrew instead of mojibake; macOS TextEdit reads it either way.
- ``md``: heocr's Markdown, UTF-8.
- ``json``: heocr's full record, UTF-8.
- ``docx``: Word, from heocr's own writer (``Document.to_docx()``, HeOCR/heocr#124), so the CLI and both
  apps write the same file. It is offered only when the installed heocr has it, and then first.

With the model menu on (``models.enabled()``), Markdown, Word and JSON also say which model read the
document and why (``note``: ``models.read_with_line``); plain text stays exactly the text.
"""

from __future__ import annotations

import io
import json
import zipfile
from xml.sax.saxutils import escape

import heocr

FORMATS = ("txt", "md", "json")  # always available
MIME = {
    "txt": "text/plain",
    "md": "text/markdown",
    "json": "application/json",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def has_docx() -> bool:
    """Whether the installed heocr writes Word files (``Document.to_docx``)."""
    return callable(getattr(heocr.Document, "to_docx", None))


def formats() -> tuple[str, ...]:
    """What Save offers, in order: Word first when heocr can write it, then text, Markdown, JSON."""
    return (("docx",) if has_docx() else ()) + FORMATS


def _docx_with_line(data: bytes, line: str) -> bytes:
    """heocr's Word file with one closing paragraph (left to right) appended to the body."""
    paragraph = (
        '<w:p><w:pPr><w:bidi w:val="0"/></w:pPr><w:r><w:t xml:space="preserve">'
        + escape(line) + "</w:t></w:r></w:p>"
    )
    source = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for item in source.infolist():
            content = source.read(item.filename)
            if item.filename == "word/document.xml":
                xml = content.decode("utf-8")
                # Before the last section properties if there are any, else before the body closes.
                at = xml.rfind("<w:sectPr")
                at = at if at != -1 and at > xml.rfind("</w:p>") else xml.rfind("</w:body>")
                content = (xml[:at] + paragraph + xml[at:]).encode("utf-8")
            target.writestr(item, content)
    return out.getvalue()


def export(doc, kind: str, note: dict | None = None) -> bytes:
    """The saved file's bytes for a reading, in one of ``formats()``.

    ``note`` (model menu on): ``{"line": …, "choice": …, "model": …, "route_reason": …}``."""
    if kind == "docx" and has_docx():
        data = doc.to_docx()
        return _docx_with_line(data, note["line"]) if note else data
    if kind == "txt":
        return doc.text.encode("utf-8-sig")
    if kind == "md":
        markdown = doc.markdown + ("\n\n" + note["line"] + "\n" if note else "")
        return markdown.encode("utf-8")
    if kind == "json":
        record = doc.to_dict()
        if note:
            record["app"] = {k: note.get(k) for k in ("choice", "model", "route_reason", "line")}
        return (json.dumps(record, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    raise ValueError(f"unknown format {kind!r}; known: {', '.join(formats())}")


def desktop_formats() -> tuple[str, ...]:
    """Additional writers are desktop-only. Keep the mobile sharing contract unchanged."""
    kinds = formats()
    try:
        from heocr.xlsx_layout import REVIEW  # noqa: F401 - matches the workbook's review fill
    except ImportError:
        pass
    else:
        if callable(getattr(heocr.Document, "to_xlsx", None)):
            kinds += ("xlsx",)
    if callable(getattr(heocr, "write_searchable_pdf", None)):
        kinds += ("pdf",)
    return kinds


def save_options(doc) -> dict:
    """Count the logical tables and flagged cells the Excel writer actually exports."""
    kinds = desktop_formats()
    count = checks = 0
    if "xlsx" in kinds:
        from heocr.table_export import tables
        from heocr.xlsx_layout import REVIEW

        blocks = tables(doc)
        count = len(blocks)
        checks = sum(not REVIEW.isdisjoint(c.flags) for b in blocks for row in b.cells for c in row
                     if "merged_above" not in c.flags)
    if "pdf" in kinds:
        from heocr.api import IMAGE_FORMATS

        if doc.format != "pdf" and doc.format not in IMAGE_FORMATS:
            kinds = tuple(k for k in kinds if k != "pdf")
    return {"formats": list(kinds), "tables": count, "checks": checks}


def desktop_export(doc, kind: str, source, note: dict | None = None) -> bytes:
    """Generate all bytes before opening the destination, including on a refused PDF."""
    if kind in formats():
        return export(doc, kind, note)
    options = save_options(doc)
    if kind == "xlsx" and kind in options["formats"] and options["tables"]:
        return doc.to_xlsx()
    if kind == "pdf" and kind in options["formats"] and source is not None:
        # Same source hash, signature and permission checks as write_searchable_pdf.
        from heocr.pdf.searchable import searchable_pdf

        return searchable_pdf(doc, source)
    raise ValueError("Format unavailable for this document")
