"""Desktop workbook decoration with invented tables and an older-writer fallback."""

import io
from types import SimpleNamespace
from xml.dom import minidom
import zipfile

import pytest

from heocr_desktop import excel, i18n


def block(kind, page, text="", cells=None):
    return SimpleNamespace(kind=kind, page=page, text=text, cells=cells, slide=None)


def test_twelve_tabs_are_short_unique_and_keep_their_page():
    parts = []
    for i, title in enumerate([
        "מלאי: אביב", "מלאי / אביב", "ספרים " + "📚" * 20, "ספרים " + "📚" * 20,
        "History", "'Costs'", "COSTS", "Page text", "[]:*?/\\", "Total & Net", "", "",
    ]):
        page = i if i < 11 else 10
        parts.extend([block("heading", page, title), block("table", page, cells=[[1]])])
    names = list(excel._names(SimpleNamespace(blocks=parts), "he"))
    assert len(set(name.casefold() for name in names)) == 12
    assert all(len(name.encode("utf-16-le")) <= 62 for name in names)
    assert names[:2] == ["מלאי אביב", "מלאי אביב (2)"]
    assert names[4:10] == ["History (2)", "Costs", "COSTS (2)", "Page text (2)", "עמוד 9", "Total & Net"]
    assert names[-2:] == ["עמוד 11", "עמוד 11 (2)"]


def test_no_title_guess_from_prose_or_another_page():
    doc = SimpleNamespace(blocks=[block("heading", 0, "Pears"), block("table", 1, cells=[[1]]),
                                  block("text", 1, "Receipt"), block("table", 1, cells=[[2]])],
                          to_xlsx=lambda *, page_text: b"")
    assert list(excel._names(doc, "en")) == ["Page 2", "Page 2 (2)"]
    assert excel.has_page_text(doc)
    doc.blocks.pop(2)
    assert not excel.has_page_text(doc)


def test_older_engine_keeps_its_workbook_and_has_no_extra_choice():
    doc = SimpleNamespace(to_xlsx=lambda: b"old workbook")
    assert not excel.has_page_text(doc)
    assert excel.workbook(doc, "he") == b"old workbook"


@pytest.mark.parametrize("language", ["he", "en"])
def test_real_record_keeps_the_first_sheet_and_literal_context(language):
    import heocr
    from heocr.contract import Block, Cell

    doc = heocr.Document(sha256="a" * 64, size=5, format="pdf", format_evidence="test", page_count=3)
    doc.blocks = [
        Block("heading", page=2, text="חלק א / מלאי"),
        Block("table", page=2, cells=[[Cell("מחיר"), Cell("19")]]),
        Block("text", page=2, text="=SUM(A1)\n008", flags=["number_readers_differ"]),
    ]
    if not excel.has_page_text(doc):
        pytest.skip("Installed engine predates page text")
    for include in (True, False):
        output = excel.workbook(doc, language) if include else excel.workbook(doc, language, False)
        with zipfile.ZipFile(io.BytesIO(output)) as package:
            with minidom.parseString(package.read("xl/workbook.xml")) as book:
                names = [s.getAttribute("name") for s in book.getElementsByTagName("sheet")]
                assert names == ["חלק א מלאי"] + (["Page text"] if include else [])
            with zipfile.ZipFile(io.BytesIO(doc.to_xlsx(page_text=include))) as original:
                for path in ("xl/worksheets/sheet1.xml", "xl/styles.xml"):
                    assert package.read(path) == original.read(path)
            if include:
                with minidom.parseString(package.read("xl/worksheets/sheet2.xml")) as xml:
                    assert not xml.getElementsByTagName("f")
                    cells = {c.getAttribute("r"): c for c in xml.getElementsByTagName("c")}
                    assert cells["B3"].getAttribute("s") == "2"
                    values = [c.getElementsByTagName("t")[0].firstChild.data for c in cells.values()]
                    assert values == [i18n.text(language, "excel_explanation"), "p3", "חלק א / מלאי",
                                      "p3", "=SUM(A1)", "p3", "008"]
                    assert xml.getElementsByTagName("mergeCell")[0].getAttribute("ref") == "A1:B1"
            else:
                assert "xl/worksheets/sheet2.xml" not in package.namelist()


def test_intro_only_shifts_the_context_rows_and_preserves_highlights():
    xml = b'''<worksheet><cols><col width="12"/><col width="12"/></cols>
    <sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>p9</t></is></c>
    <c r="B1" s="2" t="inlineStr"><is><t>Example</t></is></c></row></sheetData>
    <dataValidations count="1"><dataValidation sqref="A1"/></dataValidations></worksheet>'''
    with minidom.parseString(excel._introduce(xml, "he")) as page:
        assert [c.getAttribute("r") for c in page.getElementsByTagName("c")] == ["A1", "A2", "B2"]
        assert page.getElementsByTagName("c")[-1].getAttribute("s") == "2"
        assert page.getElementsByTagName("dataValidation")[0].getAttribute("sqref") == "A1"
        assert page.getElementsByTagName("t")[0].firstChild.data == i18n.text("he", "excel_explanation")


def test_only_page_text_switch_is_sent_even_on_older_ci_pins():
    calls = []
    table = b"<worksheet><sheetData/></worksheet>"

    def writer(*, page_text=False):
        calls.append(page_text)
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as package:
            package.writestr("xl/workbook.xml", '<workbook><sheets><sheet name="Table 1"/></sheets></workbook>')
            package.writestr("xl/worksheets/sheet1.xml", table)
        return stream.getvalue()

    doc = SimpleNamespace(blocks=[block("table", 1, cells=[[1]])], to_xlsx=writer)
    for include in (True, False):
        with zipfile.ZipFile(io.BytesIO(excel.workbook(doc, "en", include))) as package:
            assert b'name="Page 2"' in package.read("xl/workbook.xml")
            assert package.read("xl/worksheets/sheet1.xml") == table
    assert calls == [True, False]
