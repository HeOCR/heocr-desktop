from pathlib import Path

import heocr

from heocr_desktop import render

FIX = Path(__file__).resolve().parent / "fixtures"


def test_docx_html_has_headings_table_and_directions():
    doc = heocr.extract(str(FIX / "garden.docx"), ocr=False, convert=False)
    html = render.document_html(doc)
    assert html.count("<h1") == 1 and html.count("<h2") == 2
    assert "<table" in html and "<td" in html
    assert 'dir="auto"' in html or 'dir="rtl"' in html
    assert render.document_direction(doc.text) == "rtl"


def test_text_is_escaped():
    class Block:
        kind, role, source, label, level, note_id, page, slide, direction = "text", "body", "office_xml", None, None, None, None, None, None
        text = "<script>alert(1)</script> & שלום"
        flags = []

    out = render.block_html(Block())
    assert "<script>" not in out and "&lt;script&gt;" in out and "&amp;" in out


def test_direction():
    assert render.document_direction("שלום עולם hi") == "rtl"
    assert render.document_direction("hello there עולם") == "ltr"
    assert render.document_direction("") == "ltr"


def _ocr_lines(flags=()):
    """An OCR page of one running paragraph of five printed lines, as heocr records its lines."""
    from heocr.contract import Block, Document, Line

    lines = ["בשבוע שעבר נפתח הגן החדש ליד בית הספר, ובטקס השתתפו", "תושבים רבים מן השכונה. בגן ניטעו ארבעים עצים, ונסלל בו",
             "שביל הליכה שמקיף את הבריכה הקטנה. העירייה מבקשת שלא", "להאכיל את הברווזים בלחם, משום שהוא מזיק להם, והוצב שם", "שלט שמסביר מה מותר לתת."]
    starts = [100, 100, 100, 100, 330]
    doc = Document(format="image", sha256="0" * 64, size=1, format_evidence=[])
    doc.blocks = [Block(kind="text", text=text, source="ocr", page=0, flags=list(flags), bbox=[x, 100 + 20 * n, 500, 112 + 20 * n],
                        lines=[Line(text=text, bbox=[x, 100 + 20 * n, 500, 112 + 20 * n])]) for n, (text, x) in enumerate(zip(lines, starts))]
    doc._join_paragraphs = True
    return doc


def test_the_pane_joins_printed_lines_as_heocrs_text_does():
    doc = _ocr_lines()
    html = render.document_html(doc)
    assert html.count("<p ") == 1 and "<br>" not in html
    assert doc.text.strip() in html  # the same paragraph the user copies


def test_the_pane_keeps_lines_that_heocr_keeps():
    doc = _ocr_lines(flags=["ocr_rows"])  # a photo's rows of cells
    html = render.document_html(doc)
    assert "השתתפו תושבים" not in html and html.count("<p ") + html.count("<br>") == 5


def test_an_english_line_in_a_hebrew_block_keeps_its_direction():
    assert render.line_breaks("שלום לכולם.\nSee you on Friday.\nA-104 שולחן") == (
        'שלום לכולם.<br><bdi dir="ltr">See you on Friday.</bdi><br>A-104 שולחן')
    assert render.line_breaks("See you on Friday.") == "See you on Friday."  # the block's own direction rules


def test_only_cells_with_a_warning_are_shaded():
    from heocr.contract import Block, Cell, Document

    doc = Document(format="image", sha256="0" * 64, size=1, format_evidence=[])
    row = [Cell(text="ימין", flags=["crnn_cell_read"]), Cell(text="+2.25", flags=["crnn_cell_read", "table_cell_sign_checked"]),
           Cell(text="-1.00", flags=["crnn_cell_read", "table_cell_sign_checked", "table_cell_sign_unconfirmed"]),
           Cell(text="1.157", flags=["table_cell_figures_differ"]), Cell(text="22")]
    doc.blocks = [Block(kind="table", source="ocr", page=0, cells=[row])]
    html = render.document_html(doc)
    assert html.count('class="cell flagged"') == 2 and html.count('class="cell"') == 3
