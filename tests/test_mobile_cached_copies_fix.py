"""No copy of a document outlives its use: not a restart, and not "Delete all"."""

import os
import time

import phone_app

COPIES = ("incoming/incoming", "photo.jpg", "photo.png", "camera-pages.tiff")


def fill(cache, *names):
    for name in names:
        (cache / name).parent.mkdir(parents=True, exist_ok=True)
        (cache / name).write_text("invented")


def files(cache):
    return {path.relative_to(cache).as_posix() for path in cache.rglob("*") if path.is_file()}


def test_a_restart_clears_the_last_document_and_old_shares(monkeypatch, tmp_path):
    app, module = phone_app.start(monkeypatch, tmp_path)
    cache = app.paths.cache
    fill(cache, *COPIES, "shared/old/garden.txt", "shared/camera1.jpg", "shared/new/garden.txt", "other",
         "heocr-camera-1/page-0.jpg", "heocr-import-1/garden.pdf", "heocr-share-1/garden.docx")
    yesterday = time.time() - 25 * 3600
    for path in (cache / "shared/old", cache / "shared/camera1.jpg"):
        os.utime(path, (yesterday, yesterday))
    module.camera.clear_abandoned_sessions(cache)
    assert files(cache) == {"shared/new/garden.txt", "other"}  # an app may still be reading a fresh share


def test_a_new_screen_leaves_a_document_that_is_being_read(monkeypatch, tmp_path):
    """The dark theme makes Android start the app's screen again, in the same process, while a reading goes on."""
    app, module = phone_app.start(monkeypatch, tmp_path)
    fill(app.paths.cache, *COPIES)
    again = module.HeOCR()
    again.formal_name, again.version, again.paths, again._impl = app.formal_name, app.version, app.paths, app._impl
    again.startup()
    assert files(app.paths.cache) == set(COPIES)


def test_delete_all_deletes_the_copies_too(monkeypatch, tmp_path):
    app, _ = phone_app.start(monkeypatch, tmp_path)
    (tmp_path / "private").mkdir(exist_ok=True)
    fill(app.paths.cache, *COPIES, "shared/new/garden.txt")
    app.screen = "confirm-saved"
    app.clear_saved()
    assert not files(app.paths.cache)


def test_delete_all_leaves_a_document_that_is_being_read(monkeypatch, tmp_path):
    app, _ = phone_app.start(monkeypatch, tmp_path)
    fill(app.paths.cache, *COPIES)
    app.screen, app.reading = "confirm-saved", object()
    app.clear_saved()
    assert files(app.paths.cache) == set(COPIES)
