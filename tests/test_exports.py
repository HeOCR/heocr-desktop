"""What Save writes: .txt carries a UTF-8 byte-order mark (Windows Notepad), the others plain UTF-8."""

import json
from io import BytesIO
from zipfile import ZipFile
from pathlib import Path
from types import SimpleNamespace

import pytest

from heocr_desktop import exports

DOC = SimpleNamespace(text="גינה קהילתית\n4,250 שקלים\n", markdown="# גינה\n", to_dict=lambda: {"text": "גינה"})


def test_txt_has_a_utf8_bom_and_decodes_back():
    data = exports.export(DOC, "txt")
    assert data.startswith(b"\xef\xbb\xbf")
    assert data.decode("utf-8-sig") == DOC.text


def test_md_and_json_are_plain_utf8():
    assert exports.export(DOC, "md") == "# גינה\n".encode("utf-8")
    assert json.loads(exports.export(DOC, "json").decode("utf-8")) == {"text": "גינה"}


def test_unknown_format_is_refused():
    with pytest.raises(ValueError):
        exports.export(DOC, "pdf")


def test_word_comes_first_only_when_heocr_can_write_it(monkeypatch):
    import heocr

    monkeypatch.delattr(heocr.Document, "to_docx", raising=False)
    assert exports.formats() == ("txt", "md", "json")
    monkeypatch.setattr(heocr.Document, "to_docx", lambda self: b"PK\x03\x04", raising=False)
    assert exports.formats()[0] == "docx"
    doc = SimpleNamespace(to_docx=lambda: b"PK\x03\x04")
    assert exports.export(doc, "docx") == b"PK\x03\x04"


@pytest.mark.parametrize("name", ["garden.pdf", "garden.docx"])
def test_word_export_keeps_fixture_structure(name):
    from heocr_desktop import engine, smoke

    fixtures = Path(__file__).resolve().parent / "fixtures"
    expected = json.loads((fixtures / "expect.json").read_text("utf-8"))[name]
    result = engine.convert(fixtures / name)
    assert result.kind == "ok"
    assert smoke.word_roundtrip_problems(result.doc, expected["docx_structure"], expected["contains"]) == []


def test_excel_only_for_desktop_results_with_cells_and_a_writer():
    table = SimpleNamespace(kind="table", cells=[])
    doc = SimpleNamespace(blocks=[table], to_xlsx=lambda: b"workbook")
    assert exports.desktop_formats(doc) == exports.formats()
    with pytest.raises(ValueError):
        exports.export(doc, "xlsx")
    table.cells = [["007"]]
    assert "xlsx" in exports.desktop_formats(doc)
    assert "xlsx" not in exports.formats()
    assert exports.export(doc, "xlsx") == b"workbook"
    del doc.to_xlsx
    assert exports.desktop_formats(doc) == exports.formats()


def test_excel_save_uses_the_reading_and_suggests_a_separate_workbook(tmp_path):
    from heocr_desktop import app, engine

    doc = engine.convert(Path(__file__).parent / "fixtures" / "garden.docx").doc
    api = app.Api()
    api._source = tmp_path / "garden.XLSX"
    api._result = SimpleNamespace(doc=doc, chose=None)
    api._window = SimpleNamespace(create_file_dialog=lambda kind, **kw: [tmp_path / kw["save_filename"]])
    assert api.save("xlsx")["name"] == "garden-tables.xlsx"
    with ZipFile(tmp_path / "garden-tables.xlsx") as saved, ZipFile(BytesIO(doc.to_xlsx())) as original:
        assert saved.read("xl/worksheets/sheet1.xml") == original.read("xl/worksheets/sheet1.xml")
    doc.blocks.clear()
    assert api.save("xlsx") is None


def test_excel_save_requests_page_text_only(tmp_path, monkeypatch):
    from heocr_desktop import app, excel

    calls = []
    doc = SimpleNamespace(blocks=[SimpleNamespace(kind="table", cells=[[1]])], to_xlsx=lambda: b"old")
    api = app.Api()
    api._result = SimpleNamespace(doc=doc, chose=None)
    api._language = "en"
    target = tmp_path / "result.xlsx"
    api._window = SimpleNamespace(create_file_dialog=lambda *a, **kw: [target])

    def save(record, language, include):
        assert record is doc and language == "en"
        calls.append(include)
        return b"saved"

    monkeypatch.setattr(excel, "workbook", save)
    api.save("xlsx")
    api.save("xlsx", False)
    assert calls == [True, False]
    assert target.read_bytes() == b"saved"
