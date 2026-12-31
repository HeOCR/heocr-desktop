"""Desktop presentation of a workbook generated locally by heocr."""

from __future__ import annotations

import inspect
import io
import re
import unicodedata
from xml.dom import minidom
import zipfile

from heocr_desktop import i18n

# The engine's A1 message refers to this tab by name.
_TEXT_TAB = "Page text"
_WORKBOOK = "xl/workbook.xml"


def _supports_context(doc) -> bool:
    writer = getattr(doc, "to_xlsx", None)
    return callable(writer) and "page_text" in inspect.signature(writer).parameters


def has_page_text(doc) -> bool:
    """Offer the choice only when the installed writer can include surrounding text."""
    if not _supports_context(doc):
        return False
    pages = {b.page for b in doc.blocks if b.kind == "table" and b.cells and b.page is not None}
    return any(b.kind != "table" and b.page in pages and b.text.strip() for b in doc.blocks)


def _tab(title, fallback, used):
    # Excel counts UTF-16 units. Keep room for the suffix even after shortening.
    title = "".join(" " if ch in "[]:*?/\\" or unicodedata.category(ch) in ("Cc", "Cf") else ch
                    for ch in unicodedata.normalize("NFC", title))
    title = " ".join(title.split()).strip(" '") or fallback
    index = 1
    while True:
        suffix = "" if index == 1 else f" ({index})"
        room = 2 * (31 - len(suffix))
        name = title.encode("utf-16-le")[:room].decode("utf-16-le", "ignore").rstrip(" '") + suffix
        if name.casefold() not in used:
            used.add(name.casefold())
            return name
        index += 1


def _names(doc, language):
    """Follow the writer's same-page heading rule, never infer a title from prose."""
    used = {"history", _TEXT_TAB.casefold()}
    number = 0
    for i, block in enumerate(doc.blocks):
        if block.kind != "table" or not block.cells:
            continue
        number += 1
        prior = doc.blocks[i - 1] if i else None
        title = ""
        if prior and prior.kind == "heading" and prior.page == block.page and prior.slide == block.slide:
            title = prior.text
        if block.page is not None:
            fallback = i18n.text(language, "excel_page").format(n=block.page + 1)
        else:
            fallback = i18n.text(language, "excel_table").format(n=number)
        yield _tab(title, fallback, used)


def _introduce(data, language):
    """Insert one wrapped line above the writer's literal page/line pairs."""
    with minidom.parseString(data) as xml:
        body = xml.getElementsByTagName("sheetData")[0]
        rows = body.getElementsByTagName("row")
        if len(rows) >= 1_048_576:
            raise ValueError("No room for a page text heading")
        for row in rows:
            row.setAttribute("r", str(int(row.getAttribute("r")) + 1))
            for cell in row.getElementsByTagName("c"):
                ref = cell.getAttribute("r")
                cell.setAttribute("r", ref[0] + str(int(ref[1:]) + 1))
        # Leave A1 active and retain any input message about orange marks.
        line = xml.createElement("row")
        line.setAttribute("r", "1")
        line.setAttribute("ht", "46")
        line.setAttribute("customHeight", "1")
        cell = xml.createElement("c")
        cell.setAttribute("r", "A1")
        cell.setAttribute("s", "1")  # writer's plain wrapped text
        cell.setAttribute("t", "inlineStr")
        text = cell.appendChild(xml.createElement("is")).appendChild(xml.createElement("t"))
        text.appendChild(xml.createTextNode(i18n.text(language, "excel_explanation")))
        line.appendChild(cell)
        body.insertBefore(line, body.firstChild)
        merges = xml.createElement("mergeCells")
        merges.setAttribute("count", "1")
        merges.appendChild(xml.createElement("mergeCell")).setAttribute("ref", "A1:B1")
        body.parentNode.insertBefore(merges, body.nextSibling)
        # Even a page with a single short note needs enough space for the heading.
        col = xml.getElementsByTagName("col")[1]
        col.setAttribute("width", str(max(48, int(col.getAttribute("width")))))
        return xml.toxml(encoding="utf-8")


def workbook(doc, language: str, page_text: bool = True) -> bytes:
    """Keep the engine's table XML and number policy, including its review marks."""
    if not _supports_context(doc):
        return doc.to_xlsx()
    data = doc.to_xlsx(page_text=page_text)
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        with minidom.parseString(source.read(_WORKBOOK)) as book:
            sheets = list(book.getElementsByTagName("sheet"))
            context = page_text and sheets[-1].getAttribute("name") == _TEXT_TAB
            changes = {}
            if context:
                path = f"xl/worksheets/sheet{len(sheets)}.xml"
                changes[path] = _introduce(source.read(path), language)
                sheets.pop()
            names = list(_names(doc, language))
            # A logical continuation can combine physical blocks. Avoid mislabelling it.
            if len(names) == len(sheets):
                for sheet, name in zip(sheets, names):
                    sheet.setAttribute("name", name)
                changes[_WORKBOOK] = book.toxml(encoding="utf-8")
        for item in source.infolist():
            target.writestr(item, changes[item.filename] if item.filename in changes else source.read(item))
    return out.getvalue()
