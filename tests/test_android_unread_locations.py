"""Invented pages with text missing inside and outside known regions."""

from types import SimpleNamespace as Record

from PIL import Image

from heocr_desktop import i18n
from heocr_mobile import screens


def part(index, box=None):
    return Record(page=index, reason="table_cell_unconfirmed", bbox=box, detail="private raw error")


def document(*parts):
    pages = [Record(index=i, width=200, height=400, route="ocr") for i in (0, 3)]
    return Record(format="pdf", pages=pages, unread=parts, blocks=[], text="")


def test_number_the_real_page_but_navigate_by_position():
    doc = document(part(3, [10, 20, 60, 80]), part(3, [100, 200, 150, 240]))
    for lang in ("en", "he"):
        t = screens.strings(lang)
        html = screens.problem(t, i18n.STRINGS[lang], lang, "partial", doc=doc)
        assert html.count('href="heocr:side?page=1"') == 1
        assert t["check_page"].format(page=4) in html and t["check_cell"] in html
        assert "private raw error" not in html
        with Image.new("RGB", (100, 200)) as image:
            view = screens.side(t, lang, "page.pdf", [], doc.pages, doc.pages[1], image, [], -1, doc.unread)
            assert view.count('class="unread-box"') == 2
            assert "left:5.0000%;top:5.0000%;width:25.0000%;height:15.0000%" in view
            assert t["check_box"] in view
            other = screens.side(t, lang, "page.pdf", [], doc.pages, doc.pages[0], image, [], -1, doc.unread)
            assert "unread-box" not in other and t["check_box"] not in other


def test_no_guessed_box_or_page():
    t = screens.strings("en")
    doc = document(part(0), part(0, [9, 9, 5, 5]))
    html = screens.check_pages(t, doc)
    assert "heocr:side?page=0" in html and t["check_scan"] in html
    with Image.new("RGB", (50, 100)) as image:
        view = screens.side(t, "en", "scan.pdf", [], doc.pages, doc.pages[0], image, [], -1, doc.unread)
        assert "unread-box" not in view and t["check_scan"] in view
    assert screens.check_pages(t, document(part(None))) == f'<div class="unsure-note">{t["check_scan"]}</div>'
    doc.format = "docx"
    assert "heocr:side" not in screens.check_pages(t, doc)
    assert t["check_original"] in screens.check_pages(t, doc)


def test_iphone_keeps_its_existing_partial_screen(monkeypatch):
    monkeypatch.setattr(screens, "IOS", True)
    t = screens.strings("en")
    assert not screens.check_pages(t, document(part(3)))
    html = screens.problem(t, i18n.STRINGS["en"], "en", "partial", doc=document(part(3)))
    assert t["p4_h"] in html and "heocr:side" not in html
