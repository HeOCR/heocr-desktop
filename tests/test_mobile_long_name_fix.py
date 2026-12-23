"""A document with a long Hebrew title can be shared and saved: a file name holds 255 bytes, and a Hebrew letter takes two."""

import asyncio
from types import SimpleNamespace

import phone_app
import pytest


@pytest.mark.parametrize(("title", "stem"), (("גינה.pdf", "גינה"), ("סיכום ישיבת ועד הגינה " * 9 + ".pdf", None)))
def test_exports_of_a_long_title_fit_in_a_file_name(monkeypatch, tmp_path, title, stem):
    app, module = phone_app.start(monkeypatch, tmp_path)
    document = tmp_path / "incoming"
    document.write_bytes(b"invented")
    doc = SimpleNamespace(text="גינה", pages=[], components={}, options={}, flags=[])
    result = SimpleNamespace(doc=doc, kind="ok", routes={}, sources={}, seconds=0, format="pdf", used={}, chose=None, unread=0)
    monkeypatch.setattr(module.engine, "convert", lambda *_, **__: result)
    monkeypatch.setattr(module.screens, "result", lambda *_: "")
    asyncio.run(app.read(document, title))
    assert app.screen == "result"
    assert title.startswith(app.name) and len(f"{app.name}.docx".encode()) <= 255
    assert app.name == stem or stem is None and len(app.name) > 90
