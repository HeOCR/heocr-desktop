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
    """An OCR page of two prose paragraphs (the second starts after a gap), as heocr records its lines."""
    from heocr.contract import Block, Document, Line

    lines = ["בשורה הראשונה של הפסקה כתוב משפט ארוך שממשיך", "אל השורה השנייה שלה ואחריה אל השורה השלישית של", "הפסקה, שנגמרת כאן.",
             "פסקה חדשה מתחילה אחרי רווח והיא נמשכת גם היא", "על פני שתי שורות."]
    tops = [100, 120, 140, 200, 220]
    starts = [100, 100, 330, 100, 350]
    doc = Document(format="image", sha256="0" * 64, size=1, format_evidence=[])
    doc.blocks = [Block(kind="text", text=text, source="ocr", page=0, flags=list(flags), bbox=[x, top, 500, top + 12],
                        lines=[Line(text=text, bbox=[x, top, 500, top + 12])]) for text, x, top in zip(lines, starts, tops)]
    doc._join_paragraphs = True
    return doc


def test_the_pane_joins_printed_lines_as_heocrs_text_does():
    doc = _ocr_lines()
    html = render.document_html(doc)
    assert html.count("<p ") == 2 == doc.text.count("\n\n") + 1
    assert "שממשיך אל השורה השנייה" in html and "<br>" not in html


def test_the_pane_keeps_lines_that_heocr_keeps():
    doc = _ocr_lines(flags=["ocr_rows"])  # a photo's rows of cells
    html = render.document_html(doc)
    assert "שממשיך אל השורה" not in html and html.count("<p ") + html.count("<br>") == 5


def test_an_english_line_in_a_hebrew_block_keeps_its_direction():
    assert render._lines("שלום לכולם.\nSee you on Friday.\nA-104 שולחן") == (
        'שלום לכולם.<br><bdi dir="ltr">See you on Friday.</bdi><br>A-104 שולחן')
    assert render._lines("See you on Friday.") == "See you on Friday."  # the block's own direction rules
