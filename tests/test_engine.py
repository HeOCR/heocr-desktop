import os
import socket
from pathlib import Path

import pytest

from heocr_desktop import app, engine

FIX = Path(__file__).resolve().parent / "fixtures"
HAS_OCR = engine.tesseract_path() is not None and engine.tessdata_path() is not None


def test_offline_guard_refuses_outside_connections():
    engine.install_offline_guard()
    with pytest.raises(OSError):
        socket.create_connection(("192.0.2.1", 80), timeout=1)  # TEST-NET-1, never routed
    with pytest.raises(OSError):
        socket.getaddrinfo("example.org", 443)


def test_offline_guard_keeps_loopback():
    engine.install_offline_guard()
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    client = socket.create_connection(server.getsockname(), timeout=2)
    client.close()
    server.close()


def test_born_digital_pdf_uses_the_text_layer():
    result = engine.convert(FIX / "garden.pdf")
    assert result.kind == "ok"
    assert result.routes == {"text_layer": 1}
    assert "גינה קהילתית ברחוב הדקלים" in result.doc.text
    assert any(b.kind == "table" for b in result.doc.blocks)


def test_docx_keeps_headings_and_table():
    result = engine.convert(FIX / "garden.docx")
    assert result.kind == "ok"
    kinds = [b.kind for b in result.doc.blocks]
    assert kinds.count("heading") == 3 and "table" in kinds
    assert "| שקי אדמה | 20 | 1,400 |" in result.doc.markdown


def test_doc_needs_a_converter_and_says_so(monkeypatch):
    monkeypatch.setattr(engine, "MAC_TEXT", False)
    result = engine.convert(FIX / "garden.doc")
    assert result.kind == "needs_converter"


def test_unsupported_content_and_damaged_pdf_have_distinct_errors(tmp_path):
    text = tmp_path / "unknown.bin"
    text.write_bytes(b"invented contents")
    pdf = tmp_path / "damaged.pdf"
    pdf.write_bytes(b"%PDF-1.7\ncorrupt document\n")
    assert engine.convert(text).kind == "unsupported"
    assert engine.convert(pdf).kind == "unreadable"


def test_progress_reports_pages_through_finishing(tmp_path):
    import pypdfium2

    path = tmp_path / "two-pages.pdf"
    with pypdfium2.PdfDocument(FIX / "garden.pdf") as page, pypdfium2.PdfDocument.new() as document:
        document.import_pages(page, [0, 0])
        document.save(path)
    seen = []
    engine.convert(path, report=seen.append)
    assert [(p.stage, p.done, p.total) for p in seen] == [
        ("reading", 0, None), ("pages", 0, 2), ("pages", 1, 2), ("finishing", 2, 2),
    ]


def test_api_does_not_throttle_the_first_or_last_page(monkeypatch):
    api = app.Api()
    seen = []
    monkeypatch.setattr(api, "_push", lambda _, payload: seen.append(payload))
    monkeypatch.setattr(app.time, "monotonic", lambda: 42.0)
    for update in (engine.Progress(), engine.Progress(0, 3, "pages"), engine.Progress(1, 3, "pages"),
                   engine.Progress(2, 3, "pages"), engine.Progress(3, 3, "finishing")):
        api._progress(update)
    assert [(p["stage"], p["done"]) for p in seen] == [("reading", 0), ("pages", 0), ("pages", 2), ("finishing", 3)]


def heocr_with_progress(monkeypatch, steps):
    """heocr as it will be: extract() reports each step, and stops when the callback says so."""
    from types import SimpleNamespace

    import heocr

    class Cancelled(BaseException):
        pass

    original = heocr.extract

    def extract(path, *, progress=None, **options):
        for step, (stage, page, pages, line, lines) in enumerate(steps):
            if progress(SimpleNamespace(stage=stage, page=page, pages=pages, line=line, lines=lines, step=step)) is False:
                raise Cancelled
        return original(path, **options)

    monkeypatch.setattr(heocr, "extract", extract)
    monkeypatch.setattr(heocr, "Cancelled", Cancelled, raising=False)


def test_lines_are_reported_when_heocr_counts_them(monkeypatch):
    heocr_with_progress(monkeypatch, [("open", 0, None, 0, None), ("layout", 0, 1, 0, None), ("lines", 0, 1, 0, 2),
                                      ("lines", 0, 1, 2, 2), ("a later stage", 0, 1, 0, None), ("finish", 0, 1, 0, None)])
    seen = []
    assert engine.convert(FIX / "garden.pdf", report=seen.append).kind == "ok"
    assert [(p.stage, p.step, p.line, p.lines) for p in seen] == [
        ("reading", None, 0, None), ("pages", "layout", 0, None), ("pages", "lines", 0, 2), ("pages", "lines", 2, 2),
        ("pages", None, 0, None), ("finishing", None, 0, None)]


def test_cancel_stops_in_the_middle_of_a_page(monkeypatch):
    import threading

    stop, seen = threading.Event(), []
    heocr_with_progress(monkeypatch, [("lines", 3, 9, n, 40) for n in range(40)])

    def report(progress):
        seen.append(progress)
        if progress.line == 5:
            stop.set()

    with pytest.raises(engine.Cancelled) as stopped:
        engine.convert(FIX / "garden.pdf", report=report, cancel=stop)
    assert seen[-1].line == 5 and (stopped.value.done, stopped.value.total) == (3, 9)


def test_an_update_held_back_is_shown_a_moment_later(monkeypatch):
    import time

    api, seen = app.Api(), []
    monkeypatch.setattr(api, "_push", lambda _, payload: seen.append((payload["step"], payload["line"])))
    api._progress(engine.Progress(0, 1, "pages", "lines", 0, 40))
    api._progress(engine.Progress(0, 1, "pages", "lines", 1, 40))
    api._progress(engine.Progress(0, 1, "pages", "tables"))
    assert seen == [("lines", 0)]
    time.sleep(4 * app.PROGRESS_SECONDS)
    assert seen == [("lines", 0), ("tables", 0)]
    api._progress(engine.Progress(0, 1, "pages", "lines", 2, 40))
    api._progress(engine.Progress(0, 1, "pages", "lines", 3, 40))
    api._forget_progress()  # the reading ended: nothing late
    time.sleep(2 * app.PROGRESS_SECONDS)
    assert seen[-1] == ("lines", 2)


def test_cancel_stops_before_the_first_page():
    import threading

    stop = threading.Event()
    stop.set()
    with pytest.raises(engine.Cancelled) as stopped:
        engine.convert(FIX / "garden.pdf", report=lambda p: None, cancel=stop)
    assert stopped.value.done == 0 and stopped.value.total in (None, 1)  # heocr with progress stops before it counts pages


def test_progress_hook_does_not_change_the_reading():
    import heocr

    plain = heocr.extract(str(FIX / "garden.pdf"), ocr=False, convert=False, ocr_model=None).to_dict()
    hooked = engine.convert(FIX / "garden.pdf").doc.to_dict()
    plain["producer"].pop("components"), hooked["producer"].pop("components")
    for d in (plain, hooked):
        d["options"].pop("ocr", None)
    assert plain["blocks"] == hooked["blocks"] and plain["pages"] == hooked["pages"]


@pytest.mark.skipif(not HAS_OCR, reason="no bundled Tesseract (set HEOCR_DESKTOP_DEV_TESSERACT/TESSDATA)")
@pytest.mark.parametrize("name", ["garden-scan.png", "garden-scan.jpg", "garden-scan.tiff", "garden-scan.pdf"])
def test_scans_go_through_ocr(name):
    result = engine.convert(FIX / name)
    assert result.kind == "ok"
    assert result.routes.get("ocr") == 1
    assert "הדקלים" in result.doc.text
    assert result.doc.options["ocr"].get("model") is None
    assert "tesseract:heb.traineddata" in result.doc.components


def test_errors_are_not_retried(monkeypatch):
    import heocr

    def broken(path, **kwargs):
        raise ValueError("something else")

    monkeypatch.setattr(heocr, "extract", broken)
    with pytest.raises(ValueError):
        engine.convert(FIX / "garden.pdf")


def test_configure_points_the_engine_elsewhere(monkeypatch, tmp_path):
    monkeypatch.setattr(engine, "_CONFIGURED", {})
    exe, data = tmp_path / "libtesseract_exec.so", tmp_path / "tessdata"
    engine.configure(tesseract=exe, tessdata=data)
    assert engine.tesseract_path() == exe
    assert engine.tessdata_path() == data


def test_the_model_menu_choice_reaches_heocr(monkeypatch, tmp_path):
    """Without a choice: stock heb, as since #62. With one: heocr's selector (heocr#264)."""
    import heocr

    from heocr_desktop import models

    seen = []
    real = heocr.extract

    def spy(path, **options):
        seen.append(options["ocr_model"])
        return real(path, **{**options, "ocr_model": None})

    monkeypatch.setattr(heocr, "extract", spy)
    monkeypatch.setattr(models, "MODELS_DIR", tmp_path)
    plain = engine.convert(FIX / "garden.pdf")
    auto = engine.convert(FIX / "garden.pdf", model="auto")
    old = engine.convert(FIX / "garden.pdf", model="oldprint")
    assert seen == [None, "auto", "old-print"]
    assert plain.chose is None and plain.used == {}
    assert auto.chose == "auto" and old.chose == "oldprint" and "model" in old.used


def test_handwriting_lines_follow_onnxruntime(monkeypatch):
    """heocr 0.4.8.4's handwriting line reader runs on onnxruntime: on in the desktop app, off in the phone apps."""
    import importlib.util

    import heocr

    seen = []
    real = heocr.extract

    def spy(path, **options):
        seen.append(options["handwriting_lines"])
        return real(path, **options)

    monkeypatch.setattr(heocr, "extract", spy)
    engine.convert(FIX / "garden.pdf")
    real_find = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name == "onnxruntime" else real_find(name, *a))
    engine.convert(FIX / "garden.pdf")
    assert seen == [real_find("onnxruntime") is not None, False]
