"""The Android app's screens (heocr_mobile.screens): the design's markup, approved strings, no script."""

import re
from types import SimpleNamespace

import pytest

from heocr_desktop import i18n
from heocr_mobile import preferences, result_image, screens, unsure, view

ACTIONS = {"photo", "gallery", "open", "sample", "cancel", "home", "back", "about", "save-docx", "save-txt", "copy",
           "diagnostics", "report", "licences", "more", "dismiss", "next", "share", "share-text", "share-txt", "share-docx", "share-json", "unsure", "side", "open-saved", "retry",
           "settings", "set-kind", "set-reading-language", "app-language", "saved-readings", "view-saved",
           "delete-saved", "clear-saved", "confirm-clear-saved", "read-anyway"}


def links(page: str) -> set[str]:
    return set(re.findall(r'href="heocr:([a-z-]+)"', page))


def check_page(page: str, lang: str):
    assert "<script" not in page
    assert "default-src 'none'; style-src 'unsafe-inline'; font-src data:" in page
    assert f'<html lang="{lang}" dir="{"rtl" if lang == "he" else "ltr"}">' in page
    assert re.search(r"<[^>]+\son[a-z]+=", re.sub(r"<style>.*?</style>", "", page, flags=re.S)) is None
    assert links(page) <= ACTIONS, links(page) - ACTIONS
    assert "@font-face" in page and "url(data:" in page  # the typefaces travel inside the page


def doc(monkeypatch, text="גינה קהילתית"):
    markup = (
        '<div class="page-break" data-i18n="page_n" data-n="2"></div>'
        '<h2 class="section" data-i18n="section_footnote"></h2>'
        f'<p dir="rtl" class="block">{text}</p>'
    )
    monkeypatch.setattr(screens.render, "document_html", lambda d, annotations=None: markup)
    return SimpleNamespace(text=text)


@pytest.mark.parametrize("lang", ["he", "en"])
def test_every_screen_is_self_contained(monkeypatch, lang):
    t, d = screens.strings(lang), i18n.STRINGS[lang]
    pages = {
        "home": screens.home(t, lang),
        "reading": screens.reading(t, d, lang, "מכתב.pdf", 412_000, False, 1, 3, 24),
        "shared": screens.reading(t, d, lang, "letter.pdf", 2_000_000, True),
        "result": screens.result(t, d, lang, doc(monkeypatch), "מכתב.pdf", 3, True, ["txt", "md", "json"], unsure.Annotations()),
        "about": screens.about(t, lang, {"app": "0.1.0", "heocr": "0.2.0rc1", "tesseract": "5.5.3"}),
        "licences": screens.licences(t, lang, "# Licences\n\n- **heocr**: Apache-2.0\n\nSome text."),
        **{kind: screens.problem(t, d, lang, kind) for kind in ("unreadable", "unsupported", "needs_converter", "empty", "error", "partial")},
    }
    for name, page in pages.items():
        check_page(page, lang)
    assert {"photo", "gallery", "open", "sample", "settings"} <= links(pages["home"])
    for key in ("shoot", "gallery", "openfile", "private_a", "private_b"):
        assert t[key] in pages["home"]
    assert links(pages["reading"]) >= {"cancel"} and 'id="elapsed"' in pages["reading"]
    assert {"copy", "more", "save-txt", "diagnostics", "dismiss"} <= links(pages["result"])


def test_result_keeps_copy_primary_and_offers_supported_formats(monkeypatch):
    t, d = screens.strings("he"), i18n.STRINGS["he"]
    page = screens.result(t, d, "he", doc(monkeypatch), "מכתב.pdf", 3, True, ["txt"], unsure.Annotations())
    assert 'data-n="2">עמוד 2</div>' in page
    assert 'data-i18n="section_footnote">הערות שוליים</h2>' in page
    assert f'<span class="chip">{t["pages_n"].format(n=3)}</span>' in page and '<span class="chip">OCR</span>' in page
    assert {"copy", "share-text", "share-txt"} <= links(page)
    assert "save-docx" not in links(page) and "share-docx" not in links(page)
    word = screens.result(t, d, "he", doc(monkeypatch), "מכתב.pdf", 1, False, ["docx", "txt", "json"], unsure.Annotations())
    assert {"copy", "save-docx", "share-docx", "share-json"} <= links(word)
    assert t["pages_1"] in word and "<span class=\"chip\">OCR</span>" not in word
    assert t["unsure_note"] not in word


def test_file_names_and_document_text_are_escaped(monkeypatch):
    t, d = screens.strings("en"), i18n.STRINGS["en"]
    page = screens.result(t, d, "en", doc(monkeypatch), "<b>x</b>.pdf", 1, False, ["txt"], unsure.Annotations())
    assert "<b>x</b>" not in page and "&lt;b&gt;x&lt;/b&gt;.pdf" in page
    reading = screens.reading(t, d, "en", '"><img>.png', None, False)
    assert '"><img>' not in reading


def test_reading_counts_pages_from_the_start_side():
    t, d = screens.strings("en"), i18n.STRINGS["en"]
    page = screens.reading(t, d, "en", "a.pdf", 1000, False, 1, 3, 65)
    assert "Page 2 of 3" in page and ">1:05<" in page
    assert 'role="progressbar" aria-labelledby="reading-status" aria-valuemin="0" aria-valuemax="3" aria-valuenow="1"' in page
    assert 'aria-valuetext="Page 2 of 3"><i class="done"></i><i class="now"></i><i></i></div>' in page
    single = screens.reading(t, d, "en", "a.png", 1000, False)
    assert d["reading"] in single and 'aria-valuemin="0"><i class="now"></i></div>' in single
    assert screens.reading_status(t, d, False, 3, 3, finishing=True) == d["finishing"]
    assert screens.segments(600, 600).count('<i class="done">') == 60


def test_problem_states_offer_one_next_step():
    t, d = screens.strings("en"), i18n.STRINGS["en"]
    photo = screens.problem(t, d, "en", "empty", photo=True)
    assert t["nt_a"] in photo and {"photo", "gallery"} <= links(photo)
    converter = screens.problem(t, d, "en", "needs_converter")
    assert t["p2_t"] in converter and t["p2_a"] in converter and "open" in links(converter)
    file_empty = screens.problem(t, d, "en", "empty")
    assert d["empty"] in file_empty and t["nt_h"] not in file_empty


@pytest.mark.parametrize("lang", ["he", "en"])
def test_partial_result_offers_the_read_text_and_a_retry(lang):
    t, d = screens.strings(lang), i18n.STRINGS[lang]
    count = d["unread_1"]
    page = screens.problem(t, d, lang, "partial", body=count)
    assert f'<h2 role="alert">{t["p4_t"]}</h2><p>{count}</p>' in page
    assert re.findall(r'class="btn (?:secondary )?block" href="heocr:([a-z]+)"', page) == ["next", "retry"]
    assert t["p4_a"] in page and t["p4_s"] in page and t["p4_b"] not in page


def test_android_file_errors_use_the_approved_copy_and_escape_the_file():
    t, d = screens.strings("he"), i18n.STRINGS["he"]
    for kind in ("unsupported", "unreadable", "error"):
        page = screens.problem(t, d, "he", kind, file=("<צילום>.pages", 24_000))
        assert f'<h2 role="alert">{t["uf_t"]}</h2>' in page
        assert f'<p>{t["uf_b"]}</p>' in page and "open" in links(page)
        assert '<bdi dir="ltr"><bdi>&lt;צילום&gt;</bdi>.pages</bdi>' in page and "23 KB" in page


def test_photo_warning_uses_original_source_actions_and_can_be_bypassed():
    t, d = screens.strings("en"), i18n.STRINGS["en"]
    for kind, title in (("dark", "dk_t"), ("blurred", "bl_t")):
        page = screens.problem(t, d, "en", kind, photo=True, picture="data:image/jpeg;base64,AAA")
        assert t[title] in page and t["dk_s"] in page and 'class="problem-photo"' in page
        assert {"photo", "read-anyway"} <= links(page)
        imported = screens.problem(t, d, "en", kind)
        assert {"gallery", "read-anyway"} <= links(imported) and "photo" not in links(imported)


def test_quality_gate_distinguishes_invented_dark_blurred_and_sharp_scans(tmp_path):
    from pathlib import Path
    from PIL import Image, ImageEnhance, ImageFilter
    from heocr_mobile import photo_quality

    fixture = Path(__file__).parent / "fixtures" / "garden-scan.png"
    assert photo_quality.assess(fixture) is None
    with Image.open(fixture) as image:
        for kind, changed in (
            ("dark", ImageEnhance.Brightness(image).enhance(.22)),
            ("blurred", image.filter(ImageFilter.GaussianBlur(9))),
        ):
            path = tmp_path / f"{kind}.png"
            with changed:
                changed.save(path)
            warning = photo_quality.assess(path)
            assert warning is not None and warning.kind == kind
            assert warning.thumbnail.startswith("data:image/jpeg;base64,")
        blank = tmp_path / "blank.png"
        with Image.new("L", image.size, 255) as white:
            white.save(blank)
    assert photo_quality.assess(blank) is None
    assert photo_quality.assess(fixture.with_name("garden.pdf")) is None


def test_about_carries_this_builds_versions_and_the_model_dois():
    t = screens.strings("he")
    page = screens.about(t, "he", {"app": "9.9.9", "heocr": "8.8.8", "tesseract": "7.7.7"}, back="back")
    for value in ("9.9.9", "8.8.8", "7.7.7", "10.5281/zenodo.24372349", "10.5281/zenodo.24372352", "OFL 1.1"):
        assert value in page
    assert 'href="https://heocr.org"' in page and 'href="heocr:back"' in page


def test_strings_are_the_reviewed_design_strings():
    import json
    from pathlib import Path

    design = json.loads((Path(__file__).resolve().parent.parent / "design/android/strings/strings.json").read_text("utf-8"))
    assert screens.UI == design and "_reviewed" in design


def test_ocr_models_come_from_the_record():
    d = SimpleNamespace(components={"tesseract:heb.traineddata": "sha256:x", "tesseract:eng.traineddata": "sha256:y", "Pillow": "13.0.0"})
    assert view.ocr_models(d) == {"heb", "eng"}
    review = SimpleNamespace(components={"tesseract:heb.traineddata": "x", "tesseract:latin_review:eng.traineddata": "y",
                                         "tesseract:latin_review:heocr_pointed.traineddata": "z", "tesseract:latin_review_lang": "heb+eng"})
    assert view.ocr_models(review) == {"heb", "eng", "heocr_pointed"}  # a non-stock model in any pass still shows


def test_app_screens_never_zoom_and_the_reading_can(monkeypatch):
    t, d = screens.strings("en"), i18n.STRINGS["en"]
    assert screens.VIEWPORT_FIXED in screens.home(t, "en")
    assert screens.VIEWPORT_FIXED in screens.about(t, "en", {"app": "1", "heocr": "2", "tesseract": "3"})
    page = screens.result(t, d, "en", doc(monkeypatch), "a.pdf", 1, False, ["txt"], unsure.Annotations())
    assert screens.VIEWPORT_ZOOM in page and "maximum-scale=1" not in page


def test_result_bar_shares_and_toasts_can_carry_an_action(monkeypatch):
    t, d = screens.strings("he"), i18n.STRINGS["he"]
    page = screens.result(t, d, "he", doc(monkeypatch), "a.pdf", 1, False, ["txt"], unsure.Annotations())
    assert 'href="heocr:share" role="button"' in page
    assert ACTIONS >= links(page)
    saved = screens.toast(t["saved"], "<bdi>a.txt</bdi>", action=(t["open_it"], "open-saved"))
    assert 'href="heocr:open-saved"' in saved and t["open_it"] in saved and 'role="status"' in saved
    assert "<a " not in screens.toast(t["copied"])


def test_unsure_marks_use_record_geometry_and_leave_original_text_alone():
    from heocr.contract import Block, Cell, Document, Line, Page

    line = Line("שער <חדש>", [8, 10, 48, 18], words=[
        {"start": 4, "end": 9, "text": "<חדש>", "confidence": 51},
    ])
    original = Block("text", line.text, source="ocr", page=0, lines=[line])
    cell = Cell("34", flags=["table_cell_figures_differ"], bbox=[10, 25, 20, 30])
    table = Block("table", page=0, cells=[[cell]])
    page = Page(0, 100, 200, "T5", "ocr")
    document = Document("0" * 64, 12, "png", "invented", blocks=[original, table], pages=[page])
    annotations = unsure.Annotations()
    t, d = screens.strings("he"), i18n.STRINGS["he"]
    html = screens.result(t, d, "he", document, "garden.png", 1, True, ["txt", "json"], annotations)
    assert t["unsure_note"] in html and 'heocr:unsure?mark=0' in html and "&lt;חדש&gt;" in html
    assert 'class="cell flagged"' in html and 'heocr:unsure?mark=1' in html
    assert [(m.text, m.page, m.box) for m in annotations.marks] == [
        ("<חדש>", 0, line.bbox), ("34", 0, cell.bbox)
    ]
    assert original.text == "שער <חדש>" and cell.text == "34"
    assert [row.box for row in result_image.lines_on_page(document, page)] == [(8, 5, 40, 4), (10, 12.5, 10, 2.5)]


def test_comparison_renders_the_invented_pdf_and_highlights_the_record_box():
    from pathlib import Path
    import heocr

    path = Path(__file__).parent / "fixtures" / "garden.pdf"
    doc = heocr.extract(path, ocr=False)
    page, = result_image.pages_for(doc)
    rows = list(result_image.lines_on_page(doc, page))
    assert rows and all(row.box for row in rows)
    with result_image.raster(path, page, doc.format) as image:
        assert max(image.size) == result_image.MAX_EDGE
        assert abs(image.width / image.height - page.width / page.height) < 0.01
        html = screens.side(screens.strings("he"), "he", "<garden>", ["txt"], [page], page, image, rows, 0)
    assert "data:image/jpeg;base64," in html and "img-src data:" in html
    assert 'aria-pressed="true"' in html and "&lt;garden&gt;" in html and 'data-line="0"' in html
def test_settings_lists_installed_models_and_changes_the_language_path():
    t = screens.strings("he")
    modern = preferences.Choices()
    installed = [("modern", 5_678_607), ("eng", 4_113_088)]
    page = screens.settings(t, "he", modern, installed, 10_000_000, 0, True)
    check_page(page, "he")
    assert 'heocr:set-kind?value=modern" role="radio" aria-checked="true"' in page
    assert "Apache-2.0" in page and "5.4 MB" in page and t["model_eng"] in page
    assert "heocr:set-kind?value=oldprint" not in page
    assert modern.engine_options() == {"model": "modern", "ocr_lang": "heb"}
    mixed = preferences.Choices("modern", "heb+eng")
    page = screens.settings(t, "he", mixed, installed, 10_000_000, 0, False)
    assert t["stock_mode"] in page and "heocr:set-kind" not in page and "heocr:app-language" not in page
    assert mixed.engine_options() == {"model": None, "ocr_lang": "heb+eng"}


def test_saved_readings_delete_text_and_photo_independently(tmp_path):
    photo = tmp_path / "garden.png"
    photo.write_bytes(b"invented photo bytes")
    readings = preferences.SavedReadings(tmp_path)
    key = readings.save("garden", "גן קהילתי", photo)
    initial = readings.size()
    assert initial > photo.stat().st_size
    stored, = readings.entries()
    assert stored.id == key and stored.text and stored.photo
    readings.delete(key, "text")
    stored, = readings.entries()
    assert not stored.text and stored.photo
    assert readings.size() < initial
    assert photo.read_bytes() == b"invented photo bytes"
    readings.delete(key, "photo")
    assert readings.entries() == [] and readings.size() == 0
    readings.save("another garden", "דוגמה")
    readings.clear()
    assert readings.entries() == [] and readings.size() == 0


def test_reading_choices_round_trip_and_recover_from_invalid_settings(tmp_path):
    assert preferences.read_choices(tmp_path) == preferences.Choices()
    chosen = preferences.Choices("oldprint", "heb+eng")
    preferences.save_choices(tmp_path, chosen)
    assert preferences.read_choices(tmp_path) == chosen
    (tmp_path / "reading.json").write_text("invalid", "utf-8")
    assert preferences.read_choices(tmp_path) == preferences.Choices()
