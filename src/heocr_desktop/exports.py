"""What "Save" writes, for the desktop and Android apps alike: one function per format, as bytes.

- ``xlsx``: desktop tables only, in one workbook from heocr.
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


def _has_tables(doc) -> bool:
    """Match the engine's worksheet inputs. A table without cells would give an empty sheet."""
    return callable(getattr(doc, "to_xlsx", None)) and any(
        block.kind == "table" and block.cells for block in doc.blocks
    )


def desktop_formats(doc) -> tuple[str, ...]:
    """Offer Excel alongside Word only for a reading with tables."""
    kinds = formats()
    index = kinds.index("txt")
    return kinds[:index] + ("xlsx",) + kinds[index:] if _has_tables(doc) else kinds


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
    """The saved file's bytes for a reading, in one of ``desktop_formats(doc)``.

    ``note`` (model menu on): ``{"line": …, "choice": …, "model": …, "route_reason": …}``."""
    if kind == "docx" and has_docx():
        data = doc.to_docx()
        return _docx_with_line(data, note["line"]) if note else data
    if kind == "xlsx" and _has_tables(doc):
        return doc.to_xlsx()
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
