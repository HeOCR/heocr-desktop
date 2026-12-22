"""The device log says what happened to a document, never what the user called it."""

import asyncio
from types import SimpleNamespace

import phone_app
import pytest

NAME = "מכתב לרופא של דנה.pdf"


@pytest.mark.parametrize("fails", (False, True))
def test_a_documents_name_is_not_logged(monkeypatch, tmp_path, capsys, fails):
    app, module = phone_app.start(monkeypatch, tmp_path)
    document = tmp_path / "incoming"
    document.write_bytes(b"invented")

    def convert(*_, **__):
        if fails:
            raise ValueError(NAME)
        return SimpleNamespace(doc=None, kind="unreadable", routes={}, seconds=0, format="pdf")

    monkeypatch.setattr(module.engine, "convert", convert)
    monkeypatch.setattr(module.device, "display_name", lambda uri: NAME)
    monkeypatch.setattr(module.device, "declared_size", lambda uri: None)
    monkeypatch.setattr(module.device, "copy_to", lambda uri, folder: (document, 8))
    asyncio.run(app.read_uri("content://invented"))
    log = capsys.readouterr().out
    assert "HeOCR incoming document.pdf: copied=8" in log and "HeOCR read document.pdf: " in log
    assert "דנה" not in log


def test_the_apps_own_names_are_logged(monkeypatch, tmp_path):
    _, module = phone_app.start(monkeypatch, tmp_path)
    names = ("sample.png", "photo.jpg", "camera-pages.tiff", "Pictures.tiff", "Dana.docx", "Dana", "a.דנה", "a.b c")
    assert [module.log_name(name) for name in names] == [
        "sample.png", "photo.jpg", "camera-pages.tiff", "Pictures.tiff", "document.docx", "document", "document", "document"]
