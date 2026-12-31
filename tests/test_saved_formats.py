"""Invented files and picker events. The old desktop pin remains usable."""

import sys
import threading
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace

import heocr
import pytest

from heocr_desktop import app, batch, engine, i18n


def test_picker_and_drop_share_one_entry_point(monkeypatch):
    offered = {}
    api = app.Api()
    opened = []
    monkeypatch.setattr(api, "start", opened.append)
    monkeypatch.setenv("HEOCR_DESKTOP_WINDOW_CHECK", "1")
    monkeypatch.setattr(sys, "argv", ["app"])
    monkeypatch.setitem(sys.modules, "webview", SimpleNamespace(FileDialog=SimpleNamespace(OPEN=1)))
    monkeypatch.setitem(sys.modules, "webview.dom", SimpleNamespace(
        DOMEventHandler=lambda handle, **kw: [handle]))
    events = SimpleNamespace(drop=[])

    def picker(dialog, **kwargs):
        offered.update(kwargs)
        return ["letter.eml"]

    api._window = SimpleNamespace(create_file_dialog=picker, dom=SimpleNamespace(document=SimpleNamespace(events=events)))
    api.open_file()
    app._bind_drop(api._window, api)
    for suffix in ("epub", "html", "htm", "mht", "mhtml", "eml", "msg", "doc", "rtf"):
        enabled = suffix in ("html", "htm", "doc") or (engine.MAC_TEXT if suffix == "rtf" else engine.SAVED_FORMATS)
        assert ("*." + suffix in offered["file_types"][0].split("(")[-1].rstrip(")").split(";")) == enabled
        name = "example." + suffix
        events.drop[0]({"dataTransfer": {"files": [{"pywebviewFullPath": name}]}})
        assert opened[-1] == name
    assert opened[0] == "letter.eml"


@pytest.mark.skipif(not engine.SAVED_FORMATS, reason="requires the saved email reader")
def test_attachment_stays_closed_and_is_explained_in_folder_report(tmp_path):
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = "a@example.invalid", "b@example.invalid", "הזמנה"
    msg.set_content("ניפגש בגינה")
    msg.add_attachment(b"do not insert", maintype="text", subtype="plain", filename="map.txt")
    path = tmp_path / "letter.bin"
    path.write_bytes(msg.as_bytes())
    result = engine.convert(path)
    assert result.kind == "ok" and result.format == "eml"
    assert "map.txt" in result.doc.text and "do not insert" not in result.doc.text
    assert result.notes == ["attachments"]
    api = app.Api()
    api._result = result
    assert api.result()["notes"] == ["attachments"]
    folder = batch.convert_folder(tmp_path, lambda *a: None, lambda p: None, threading.Event(), language="he")
    assert folder.items[0]["notes"] == result.notes
    assert i18n.text("he", "note_attachments") in folder.report.read_text("utf-8-sig")


@pytest.mark.skipif(not engine.MAC_TEXT, reason="requires the Mac text reader")
def test_only_system_text_on_mac(monkeypatch, tmp_path):
    from heocr.convert import LibreOffice

    monkeypatch.setattr(LibreOffice, "find", lambda *a, **kw: pytest.fail("LibreOffice lookup"))
    rtf = tmp_path / "letter.bin"
    rtf.write_bytes(br"{\rtf1\ansi Garden}")
    for src in (rtf, Path(__file__).parent / "fixtures/garden.doc"):
        result = engine.convert(src)
        assert result.kind == "ok" and result.notes == ["mac_text"]
        assert result.doc.options["convert"]["engine"] == "textutil"
        assert result.doc.text.strip() and not heocr.validate(result.doc.to_dict())
    original = heocr.extract(rtf, convert=False)
    rtf.write_bytes(br"{\rtf1\ansi Change}")
    assert engine._mac_text(rtf, original) is original
