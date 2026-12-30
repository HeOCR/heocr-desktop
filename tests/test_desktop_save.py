"""Desktop-only writers. Use the invented garden and a stub when CI pins an older engine."""

import sys
from pathlib import Path
from types import SimpleNamespace

from heocr_desktop import app, engine, exports

FIX = Path(__file__).parent / "fixtures"


def reading(tmp_path, monkeypatch):
    source = tmp_path / "garden.pdf"
    source.write_bytes((FIX / source.name).read_bytes())
    api = app.Api()
    api._source = source
    api._result = engine.convert(source)
    monkeypatch.setattr(app.reveal, "local_file", lambda target: target)
    return api


def test_save_dialog_cancellation_original_and_failed_write(tmp_path, monkeypatch):
    api = reading(tmp_path, monkeypatch)
    existing = tmp_path / "existing.txt"
    existing.write_bytes(b"first")
    alias = tmp_path / "alias.pdf"
    alias.hardlink_to(api._source)
    picks = iter([None, [str(alias)], [str(existing)], [str(existing)]])
    api._window = SimpleNamespace(create_file_dialog=lambda *a, **kw: next(picks))
    assert api.save("txt") is None
    assert api.save("txt") == {"error": "save_original"}
    assert alias.read_bytes() == (FIX / "garden.pdf").read_bytes()
    with monkeypatch.context() as m:
        def denied(*args):
            raise PermissionError
        m.setattr(Path, "replace", denied)
        assert api.save("txt") == {"error": "save_error"}
        assert existing.read_bytes() == b"first"
    assert api.save("txt")["name"] == existing.name
    assert existing.read_bytes() == api._result.doc.text.encode("utf-8-sig")


def test_desktop_writers_use_the_reading_and_source(tmp_path, monkeypatch):
    api = reading(tmp_path, monkeypatch)
    picks = []

    def choose(dialog, save_filename, **kwargs):
        picks.append(save_filename)
        return [str(tmp_path / save_filename)]

    api._window = SimpleNamespace(create_file_dialog=choose)
    monkeypatch.setattr(exports, "desktop_formats", lambda: ("xlsx", "pdf"))
    monkeypatch.setitem(sys.modules, "heocr.xlsx_layout", SimpleNamespace(REVIEW={"table_cell_unconfirmed"}))
    table = next(b for b in api._result.doc.blocks if b.kind == "table")
    table.cells[0][0].flags.append("table_cell_unconfirmed")
    assert (api.result()["tables"], api.result()["checks"]) == (1, 1)
    assert api.save("xlsx")["name"] == "garden.xlsx"
    assert (tmp_path / picks[-1]).read_bytes().startswith(b"PK")
    received = []

    def pdf(doc, source):
        received.append((doc, source))
        return b"%PDF-invented"

    monkeypatch.setitem(sys.modules, "heocr.pdf.searchable", SimpleNamespace(searchable_pdf=pdf))
    assert api.save("pdf")["name"] == "garden.searchable.pdf"
    assert received == [(api._result.doc, api._source)]
    api._result.doc.blocks = []
    assert api.save("xlsx") is None
    assert len(picks) == 2
    assert "pdf" not in exports.save_options(SimpleNamespace(format="docx", blocks=[], options={}))["formats"]
    assert "xlsx" not in exports.formats() and "pdf" not in exports.formats()
