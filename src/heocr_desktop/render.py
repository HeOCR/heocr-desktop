"""The heocr record as HTML for the app's reading pane.

It follows heocr's own Markdown view (``heocr.render.to_markdown``): the body in reading
order with page breaks, then footnotes, endnotes, comments, headers, footers, speaker notes and
navigation, each under its own heading. Every block gets ``dir="auto"`` unless heocr recorded
its direction, so Hebrew reads right to left and English left to right in the same document.

The body is walked through heocr's ``view_blocks``, as heocr's text, Markdown and Word views are, so the
pane shows the same paragraphs the user copies and saves: the printed lines of a scan or a photo joined,
with lists, verse and rows of figures keeping their lines.
"""

from __future__ import annotations

from html import escape

try:
    from heocr.paragraphs import view_blocks
except ImportError:  # heocr before 0.4.0 (the Android app): its views did not join lines either
    def view_blocks(doc, blocks):
        return [(block, False) for block in blocks]

MAX_SPAN = 1000
_INLINE_ROLES = ("body", "textbox")
SECTIONS = ("footnote", "endnote", "comment", "header", "footer", "notes", "navigation")
# A table cell is shaded only when heocr warns about its reading. Other cell flags only say how the cell
# was read (``crnn_cell_read``, ``table_cell_sign_checked``) and are on most cells of a scanned table.
CELL_WARNINGS = frozenset({"table_cell_garbled", "table_cell_not_a_number", "table_cell_unconfirmed",
                           "table_cell_sign_unconfirmed", "table_cell_figures_differ"})


def _dir(block) -> str:
    direction = getattr(block, "direction", None)
    return direction if direction in ("rtl", "ltr") else "auto"


def _line(text: str) -> str:
    """One line of several. A line of Latin letters with no Hebrew keeps its own direction, so its full stop
    stays at its right end inside a right-to-left block."""
    hebrew = any("\u0590" <= ch <= "\u05ff" for ch in text)
    latin = any(ch.isascii() and ch.isalpha() for ch in text)
    return f'<bdi dir="ltr">{escape(text)}</bdi>' if latin and not hebrew else escape(text)


def line_breaks(text: str) -> str:
    parts = text.split("\n")
    return "<br>".join(map(_line, parts)) if len(parts) > 1 else escape(text)


def _labelled(block, annotations) -> str:
    text = block.text or ""
    text = annotations.text(block, text) if annotations else line_breaks(text)
    if not block.label:
        return text
    joiner = "" if "label_suffix_nothing" in (block.flags or []) else " "
    return f'<span class="label">{escape(block.label)}</span>{joiner}{text}'


def _table(block, annotations) -> str:
    rows = []
    for row in block.cells or []:
        cells = []
        for cell in row:
            attrs = ""
            colspan = min(max(getattr(cell, "colspan", 1) or 1, 1), MAX_SPAN)
            rowspan = min(max(getattr(cell, "rowspan", 1) or 1, 1), MAX_SPAN)
            if colspan > 1:
                attrs += f' colspan="{colspan}"'
            if rowspan > 1:
                attrs += f' rowspan="{rowspan}"'
            flagged = " flagged" if CELL_WARNINGS.intersection(getattr(cell, "flags", None) or ()) else ""
            text = annotations.cell(block, cell) if annotations else line_breaks(cell.text or "")
            cells.append(f'<td dir="auto" class="cell{flagged}"{attrs}>{text}</td>')
        rows.append("<tr>" + "".join(cells) + "</tr>")
    if not rows:
        return ""
    return f'<div class="table-wrap"><table dir="{_dir(block)}">' + "".join(rows) + "</table></div>"


def block_html(block, annotations=None) -> str:
    ocr = " ocr" if block.source == "ocr" else ""
    if block.kind == "table":
        return _table(block, annotations)
    if block.kind == "figure":
        return '<p class="figure" data-i18n="figure_not_read"></p>'
    if block.kind == "heading":
        level = min(max(block.level or 1, 1), 6)
        return f'<h{level} dir="{_dir(block)}" class="block{ocr}">{_labelled(block, annotations)}</h{level}>'
    css = "block list-item" if block.kind == "list_item" else "block"
    note = f'<sup class="note-id">{escape(block.note_id)}</sup> ' if block.note_id else ""
    return f'<p dir="{_dir(block)}" class="{css}{ocr}">{note}{_labelled(block, annotations)}</p>'


def document_html(doc, annotations=None) -> str:
    """The reading pane's content: body, then the other parts under their own titles."""
    parts: list[str] = []
    previous = None
    body = annotations.body(doc, doc.blocks) if annotations else view_blocks(doc, doc.blocks)
    for block, _ in body:
        if block.role not in _INLINE_ROLES:
            continue
        where = block.page if block.page is not None else block.slide
        if where is not None and where != previous:
            key = "page_n" if block.page is not None else "slide_n"
            number = block.page + 1 if block.page is not None else block.slide
            parts.append(f'<div class="page-break" data-i18n="{key}" data-n="{number}"></div>')
            previous = where
        parts.append(block_html(block, annotations))
    for role in SECTIONS:
        items = [b for b in doc.blocks if b.role == role]
        if not items:
            continue
        parts.append(f'<h2 class="section" data-i18n="section_{role}"></h2>')
        parts.extend(block_html(b, annotations) for b in items)
    return "\n".join(parts)


def document_direction(text: str) -> str:
    """``rtl`` when Hebrew (or Arabic) letters outnumber Latin ones, so tables and page marks sit
    on the side the document reads from."""
    rtl = sum(1 for ch in text if "\u0590" <= ch <= "\u08ff" or "\ufb1d" <= ch <= "\ufdff")
    ltr = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    return "rtl" if rtl >= ltr and rtl else "ltr"
