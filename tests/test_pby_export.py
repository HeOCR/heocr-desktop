"""The Ben-Yehuda (פב"י) Word export. Every text here is invented for the test; no page of any book."""

import io
import re
import zipfile
from xml.dom import minidom

from heocr_desktop import pby_export as pby

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def block(kind="text", text="", role="body", page=0, **kw):
    return {"id": "b0", "kind": kind, "role": role, "text": text, "page": page, "source": "ocr", "tool": "t",
            "repairs": [], "flags": [], **kw}


def line(text, x0, y0, x1, y1):
    return {"text": text, "bbox": [x0, y0, x1, y1], "direction": "rtl"}


def parts(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    assert z.testzip() is None
    out = {n: z.read(n).decode("utf-8") for n in z.namelist()}
    for name, xml in out.items():
        minidom.parseString(xml.encode("utf-8"))  # every part is well-formed XML
    return out


def paragraph_texts(xml):
    dom = minidom.parseString(xml.encode("utf-8"))
    out = []
    for p in dom.getElementsByTagName("w:p"):
        out.append("".join(t.firstChild.data for t in p.getElementsByTagName("w:t") if t.firstChild))
    return out


PROSE_LINE = "זהו משפט מומצא לבדיקה בלבד על גינה קטנה ליד הים"
READING = {
    "schema": "heocr_document.v1",
    "blocks": [
        block("text", "שם הספר המומצא", role="header"),
        block("heading", "פרק ראשון", level=1),
        block("text", "הגינה הייתה קטנה[^1] והים היה קרוב. אחרי שעה - הלכנו הביתה.\nבשנים 1948-1967 לא קרה דבר."),
        block("text", "בית ראשון של שיר" + "\n" + "שורה שנייה של שיר" + "\n" + "שורה שלישית של שיר", page=1, lines=[
            line("בית ראשון של שיר", 300, 100, 600, 120),
            line("שורה שנייה של שיר", 300, 130, 620, 150),
            line("שורה שלישית של שיר", 300, 160, 560, 180),
        ]),
        block("text", PROSE_LINE, page=1, lines=[line(PROSE_LINE, 100, 400, 900, 420)]),
        block("text", "הערה מומצאת אחת.", role="footnote", label="1", page=0),
        block("text", "1", role="footer"),
        block("figure", "", page=1),
    ],
}


def test_package_is_a_well_formed_docx_with_rtl_and_a_credit_free_body():
    data, report = pby.export_pby_docx_with_report(READING)
    files = parts(data)
    assert {"word/document.xml", "word/footnotes.xml", "word/styles.xml", "[Content_Types].xml"} <= set(files)
    assert "<w:bidi/>" in files["word/document.xml"]
    assert any("תמונות לא הועתקו" in r for r in report)


def test_running_header_and_page_number_are_dropped_heading_is_a_heading():
    files = parts(pby.export_pby_docx(READING))
    texts = paragraph_texts(files["word/document.xml"])
    assert not any("שם הספר המומצא" in t for t in texts)
    assert 'w:pStyle w:val="Heading1"' in files["word/document.xml"]
    assert "פרק ראשון" in texts


def test_paragraph_gets_hebrew_typography_rules():
    files = parts(pby.export_pby_docx(READING))
    text = " ".join(paragraph_texts(files["word/document.xml"]))
    assert "אחרי שעה – הלכנו" in text  # " - " becomes a hard space and an en dash
    assert "1948–1967" in text  # a number range gets an en dash without spaces


def test_real_footnote_with_reference_in_the_text():
    files = parts(pby.export_pby_docx(READING))
    assert files["word/document.xml"].count("<w:footnoteReference") == 1
    notes = paragraph_texts(files["word/footnotes.xml"])
    assert any("הערה מומצאת אחת." in t for t in notes)
    # the reference sits after "קטנה", not at the end of the page
    doc = files["word/document.xml"]
    assert doc.index("קטנה") < doc.index("<w:footnoteReference") < doc.index("והים היה")


def test_footnote_without_a_reference_is_anchored_and_reported():
    reading = {"blocks": [block("text", "גינה בלי הפניה."), block("text", "הערה יתומה.", role="footnote", label="7")]}
    data, report = pby.export_pby_docx_with_report(reading)
    files = parts(data)
    assert files["word/document.xml"].count("<w:footnoteReference") == 1
    assert any("לא נמצאה בגוף הטקסט הפניה" in r for r in report)


def test_poetry_keeps_line_breaks_one_paragraph_per_line_with_stanza_gap():
    files = parts(pby.export_pby_docx(READING))
    texts = paragraph_texts(files["word/document.xml"])
    assert texts.count("בית ראשון של שיר") == 1 and "שורה שלישית של שיר" in texts
    assert 'w:after="240"' in files["word/document.xml"]  # the last line of the stanza carries the gap


def test_poetry_off_makes_it_prose():
    files = parts(pby.export_pby_docx(READING, options={"poetry": "off"}))
    texts = paragraph_texts(files["word/document.xml"])
    assert any("בית ראשון של שיר שורה שנייה" in t for t in texts)


def test_numbered_verse_lines_become_margin_numbers():
    reading = {"blocks": [block("text", "{5} שורה מומצאת\nשורה אחרת", lines=[line("{5} שורה מומצאת", 300, 0, 500, 20), line("שורה אחרת", 300, 30, 480, 50), line("שורה שלישית", 300, 60, 470, 80)])]}
    doc = parts(pby.export_pby_docx(reading, options={"poetry": "all"}))["word/document.xml"]
    assert "<w:tab/>" in doc and "w:hanging=" in doc


def test_open_paragraph_continues_on_next_page_and_dehyphenates():
    reading = {"blocks": [block("text", "המשפט נעצר באמצע המי-", page=0), block("text", "לה הזאת וממשיך כאן.", page=1)]}
    texts = paragraph_texts(parts(pby.export_pby_docx(reading))["word/document.xml"])
    assert "המשפט נעצר באמצע המילה הזאת וממשיך כאן." in texts


def test_foreign_lookalike_letters_are_replaced_inside_hebrew_words():
    assert pby.fix_foreign_letters("שלو\u05dd") == "שלום"
    assert pby.fix_foreign_letters("ךhello world") != ""  # a Latin word is left alone
    assert pby.fix_foreign_letters("hello world") == "hello world"


def test_stray_foreign_letter_is_highlighted_and_reported():
    reading = {"blocks": [block("text", "מילה עם אות ა תקועה בתוך שלושა")]}
    data, report = pby.export_pby_docx_with_report(reading)
    assert '<w:highlight w:val="yellow"/>' in parts(data)["word/document.xml"]
    assert any("תווים חריגים" in r for r in report)


def test_latin_words_are_separate_ltr_runs_and_quotes_are_straightened():
    reading = {"blocks": [block("text", "קראנו “בספר” ב-Excel היום.")]}
    doc = parts(pby.export_pby_docx(reading))["word/document.xml"]
    assert '<w:lang w:val="en-US"/>' in doc
    text = " ".join(paragraph_texts(doc)).replace("\u200f", "")
    assert '"בספר"' in text and "ב־Excel" in text


def test_table_and_unread_and_rashi_markup():
    reading = {
        "blocks": [
            {"id": "b0", "kind": "table", "role": "body", "page": 0, "cells": [[{"text": "א"}, {"text": "ב", "colspan": 2}]],
             "source": "ocr", "tool": "t", "repairs": [], "flags": []},
            block("text", "רגיל <r>כתב רש״י</r> רגיל"),
        ],
        "unread": [{"scope": "page", "reason": "time_limit", "page": 2}],
    }
    data, report = pby.export_pby_docx_with_report(reading)
    doc = parts(data)["word/document.xml"]
    assert "<w:tbl>" in doc and 'w:gridSpan w:val="2"' in doc
    assert "Noto Rashi Hebrew" in doc and "<r>" not in doc
    assert any("עמוד 3" in r for r in report)


def test_pull_quote_repeating_a_sentence_of_the_page_is_dropped():
    long_text = "זו פסקה ארוכה מומצאת שבה יש משפט חשוב מאוד שחוזר בגדול. ועוד כמה מילים אחריו."
    quote = "משפט חשוב מאוד שחוזר בגדול"
    texts = paragraph_texts(parts(pby.export_pby_docx({"blocks": [block("text", long_text), block("text", quote)]}))["word/document.xml"])
    assert quote not in texts


def test_writes_the_file_and_accepts_a_document_like_object(tmp_path):
    class Doc:
        def to_dict(self):
            return READING

    out = tmp_path / "x.docx"
    data = pby.export_pby_docx(Doc(), out)
    assert out.read_bytes() == data


def test_tidy_unit_rules():
    assert pby.tidy("שלום , עולם !") == "שלום, עולם!"
    assert pby.tidy("בית-ספר") == "בית־ספר"
    assert pby.tidy("שׁ") == pby.tidy("שׁ")  # a presentation form splits into letter + mark
    assert re.fullmatch("[^\n]*", pby.tidy("שורה\nשורה"))
