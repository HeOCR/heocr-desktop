"""One document is kept once, however often it is read, and its saved picture shows every page."""

import asyncio
from base64 import b64decode
from io import BytesIO
from types import SimpleNamespace

import phone_app
import pytest
from PIL import Image

from heocr_mobile import device, preferences, screens


def pages_of(uris):
    return [Image.open(BytesIO(b64decode(uri.split(",", 1)[1]))) for uri in uris]


def tiff(path, count, size=(60, 80)):
    pages = [Image.new("RGB", size, (20 * n % 256, 90, 200)) for n in range(count)]
    pages[0].save(path, save_all=True, append_images=pages[1:])
    return path


@pytest.mark.parametrize("photo", [False, True])
def test_reading_a_partly_read_document_again_updates_the_saved_one(monkeypatch, tmp_path, photo):
    app, module = phone_app.start(monkeypatch, tmp_path)
    texts, read = iter(["שורה ראשונה", "שורה ראשונה\nשורה שנייה"]), []
    path = tiff(tmp_path / "scan.tiff", 2)
    if photo:  # the camera's pages move into the saved reading, and are read again from there
        path = path.rename(app.paths.cache / module.camera.DOCUMENT_NAME)

    def convert(path, *_, **__):
        read.append(path)
        assert path.is_file()
        return SimpleNamespace(doc=SimpleNamespace(text=next(texts), pages=[], options={}, flags=[]), kind="ok", routes={}, sources=[],
                               seconds=0, format="tiff", unread=1, used={}, chose=None)

    monkeypatch.setattr(module.engine, "convert", convert)
    monkeypatch.setattr(module.view, "ocr_models", lambda _: [])
    monkeypatch.setattr(module.screens, "result", lambda *_: "")
    monkeypatch.setattr(module.photo_quality, "assess", lambda _: None)

    async def scene():
        await app.read(path, "scan.tiff", photo=photo)
        first, = app.saved_readings.entries()
        assert app.screen == "problem" and app.problem_kind == "partial"
        await app.retry()
        second, = app.saved_readings.entries()
        assert (second.id, second.created) == (first.id, first.created) and app.active_saved_id == first.id
        folder = app.saved_readings.folder(second.id)
        assert (folder / "text.txt").read_text("utf-8") == "שורה ראשונה\nשורה שנייה"
        assert sorted(p.name for p in folder.iterdir()) == ["details.json", "photo", "text.txt"]

    asyncio.run(scene())
    assert len(read) == 2


def test_a_reading_that_was_deleted_meanwhile_is_kept_anew(tmp_path):
    readings = preferences.SavedReadings(tmp_path)
    old = readings.save("garden", "גן")
    readings.clear()
    new = readings.save("garden", "גן קהילתי", replaces=old)
    assert [r.id for r in readings.entries()] == [new] and new != old


def test_every_page_of_a_saved_picture_is_shown(tmp_path):
    path = tiff(tmp_path / "scan.tiff", 3, (1800, 2400)).rename(tmp_path / "photo")
    uris = device.saved_photo_uris(path)
    pages = pages_of(uris)
    assert [p.size for p in pages] == [(900, 1200)] * 3
    assert [round(p.convert("RGB").getpixel((5, 5))[0], -1) for p in pages] == [0, 20, 40]
    markup = screens.saved_reading(screens.strings("en"), "en", "scan", photos=uris)
    assert markup.count('class="saved-photo"') == 3 and "3/3" in markup


def test_a_long_document_is_shown_whole_with_smaller_pages(tmp_path):
    path = tiff(tmp_path / "scan.tiff", 45, (900, 1200))
    pages = pages_of(device.saved_photo_uris(path))
    assert len(pages) == 45 and {max(p.size) for p in pages} == {600}


def test_the_second_picture_inside_a_phone_photo_is_not_a_page(tmp_path):
    first, second = Image.new("RGB", (60, 80), "white"), Image.new("RGB", (30, 40), "black")
    first.save(tmp_path / "photo", "MPO", save_all=True, append_images=[second])
    assert len(device.saved_photo_uris(tmp_path / "photo")) == 1


def test_a_picture_that_cannot_be_opened_says_so(tmp_path):
    (tmp_path / "photo").write_bytes(b"invented")
    assert device.saved_photo_uris(tmp_path / "photo") == []
    t = screens.strings("en")
    assert t["photo_unavailable"] in screens.saved_reading(t, "en", "scan", photos=[])
