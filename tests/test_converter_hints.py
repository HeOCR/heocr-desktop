"""Use the format found inside the file in both the window and the folder report."""

import threading
from types import SimpleNamespace

import pytest

from heocr_desktop import app, batch, engine, i18n


@pytest.mark.parametrize("fmt,program,target", [
    ("xls", "Excel", "XLSX"), ("ods", "Excel", "XLSX"),
    ("ppt", "PowerPoint", "PPTX"), ("odp", "PowerPoint", "PPTX"),
    ("doc", "Word", "DOCX"), ("rtf", "Word", "DOCX"), ("odt", "Word", "DOCX"),
])
def test_conversion_instructions(monkeypatch, tmp_path, fmt, program, target):
    path = tmp_path / "invented.bin"
    path.write_bytes(b"invented")
    result = SimpleNamespace(kind="needs_converter", format=fmt, unread=1, chose=None)
    monkeypatch.setattr(engine, "convert", lambda *args, **kwargs: result)
    api = app.Api()
    finished = []
    monkeypatch.setattr(api, "_push", lambda event, payload: finished.append(payload))
    api._busy.acquire()
    api._run(path)
    assert finished[0]["kind"] == "needs_converter"
    for lang in ("en", "he"):
        hint = i18n.text(lang, finished[0]["hint"])
        assert program in hint and target in hint
        if program != "Word":
            assert "Word" not in hint and "DOCX" not in hint
        folder = batch.convert_folder(tmp_path, lambda *args: None, lambda p: None, threading.Event(), language=lang)
        assert folder.items[0]["hint"] == finished[0]["hint"]
        assert hint in folder.report.read_text("utf-8-sig")
