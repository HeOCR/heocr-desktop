"""Invented scans. The viewer must not affect the reading or its exports."""

import hashlib
import json

import pypdfium2 as pdfium
from heocr.contract import Block, Cell, Document, Page, Unread
from PIL import Image

from heocr_desktop import app, batch, engine, exports, i18n, result_image
from heocr_mobile import screens


def reading(path, index=0):
    data = path.read_bytes()
    fmt = path.suffix[1:]
    doc = Document(hashlib.sha256(data).hexdigest(), len(data), fmt, "signature", page_count=index + 1)
    doc.pages = [Page(i, 200, 400, "T3", "ocr") for i in range(index + 1)]
    doc.blocks = [Block("text", path.stem, page=index),
                  Block("table", page=index, cells=[[Cell("garden"), Cell("12")]])]
    doc.unread = [
        Unread("block", "table_cell_unconfirmed", index, detail="private", bbox=[10, 20, 60, 80]),
        Unread("block", "number_possibly_missed", index, bbox=[90, 140, 100, 160]),
        Unread("page", "image_region_ocr_low_confidence", 0),
        Unread("document", "other"),
    ]
    return engine.Result(doc, 0.2, "ok", fmt, unread=len(doc.unread))


def test_only_the_requested_page_is_rendered(tmp_path, monkeypatch):
    path = tmp_path / "orchard.pdf"
    with pdfium.PdfDocument.new() as pdf:
        for _ in range(300):
            pdf.new_page(200, 400).close()
        pdf.save(path)
    result = reading(path, 299)
    result.doc.blocks.insert(0, Block("text", "other page", page=0))
    monkeypatch.setattr(engine, "convert", lambda *a, **kw: result)
    rendered = []
    render = pdfium.PdfPage.render

    def track(page, *args, **kwargs):
        rendered.append(page)
        return render(page, *args, **kwargs)

    monkeypatch.setattr(pdfium.PdfPage, "render", track)
    api = app.Api()
    assert api._begin()
    api._run(path)
    checks = api.result()["checks"]
    assert not rendered
    assert [item["page"] for item in checks] == [300, 1, None]
    assert "private" not in json.dumps(checks) and str(path) not in json.dumps(checks)
    first, second = checks[0]["parts"]
    assert first["reason"] == "table_cell_unconfirmed" and first["box"] == (5, 5, 25, 15)
    assert second["key"] == "check_number"
    assert checks[1]["parts"][0]["box"] is None
    assert "token" not in checks[2]
    assert api.preview(str(path)) is None
    page = api.preview(checks[0]["token"])
    assert page["image"].startswith("data:image/jpeg;") and len(rendered) == 1
    assert page["text"] == "orchard\ngarden\t12"
    assert api.preview(checks[1]["token"])["text"] == "other page"
    assert api._begin()
    api._busy.release()
    assert api.preview(checks[0]["token"]) is None


def test_folder_targets_original_and_never_a_replacement(tmp_path, monkeypatch):
    for name in ("north", "south"):
        Image.new("RGB", (200, 400), "white").save(tmp_path / (name + ".png"))
    monkeypatch.setattr(engine, "convert", lambda path, **kw: reading(path))
    api = app.Api()
    messages = []
    monkeypatch.setattr(api, "_push", lambda event, data: messages.append(data))
    assert api._begin()
    api._run_folder(tmp_path)
    items = messages[-1]["items"]
    assert len(items) == 2
    for name, item in zip(("north", "south"), items):
        group = item["checks"][0]
        assert len(group["parts"]) == 3
        assert api.preview(group["token"])["text"].startswith(name)
        (tmp_path / item["name"]).write_bytes(b"changed")
        assert api.preview(group["token"]) is None
    plain = [{k: v for k, v in item.items() if k != "checks"} for item in items]
    assert batch._report_bytes(plain, 2, False, api._language) == (tmp_path / "HeOCR" / batch.REPORT_NAME).read_bytes()


def test_image_preview_leaves_exports_unchanged(tmp_path, monkeypatch):
    path = tmp_path / "flowers.png"
    Image.new("RGB", (200, 400), "white").save(path)
    result = reading(path)
    monkeypatch.setattr(engine, "convert", lambda *a, **kw: result)

    def saved():
        return {kind: exports.export(result.doc, kind) for kind in ("docx", "xlsx", "txt", "json")}

    before = saved()
    api = app.Api()
    assert api._begin()
    api._run(path)
    assert api.preview(api.result()["checks"][0]["token"])
    assert saved() == before


def test_missing_page_and_degenerate_boxes_do_not_invent_a_location(tmp_path):
    path = tmp_path / "seed.pdf"
    path.write_bytes(b"unused")
    doc = reading(path, 3).doc
    doc.pages = doc.pages[3:]
    doc.unread[0].bbox = [-10, 5, -1, 10]
    last, missing, unknown = result_image.locations(doc)
    assert last["page"] == 4 and last["position"] == 0 and last["parts"][0]["box"] is None
    assert missing["page"] == 1 and missing["position"] is None
    assert unknown["page"] is None and unknown["position"] is None
    for lang in ("he", "en"):
        assert screens.strings(lang)["check_page"] == i18n.STRINGS[lang]["check_page"]
