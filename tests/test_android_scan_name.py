from datetime import date
from types import SimpleNamespace as Record

import pytest

from heocr_mobile.scan_name import save_stem


def photo(title="שעות פתיחה"):
    page = Record(width=600, height=800, flags=[], signals={"hw_page_auto": {"handwritten": False, "print_weak": False}})
    line = Record(text=title, bbox=[175, 40, 425, 82], flags=[], words=None)
    ocr = dict(engine="tesseract", words=len(title.split()), mean_confidence=96)
    head = Record(kind="text", text=title, lines=[line], flags=["ocr_unverified"], source="ocr", ocr=ocr, repairs=[])
    body = Record(kind="text", lines=[Record(bbox=[70, y, 540, y + 23]) for y in (150, 188, 226)])
    return Record(format="jpeg", pages=[page], blocks=[head, body], unread=[], flags=[])


def test_only_generated_image_names_change():
    doc = photo()
    for name in ("1000000016", "IMG_20261120_182100", "PXL_20260102090854"):
        assert save_stem(name, doc) == "שעות פתיחה"
    for name in ("מכתב", "חוזה 2026", "2026", "Scan 2.3.2026"):
        assert save_stem(name, doc) == name
    doc.format = "pdf"
    assert save_stem("1000000016", doc) == "1000000016"


def test_android_print_without_the_optional_desktop_reader():
    doc = photo()
    doc.flags.append("line_reader_unavailable")
    assert save_stem("1000000016", doc) == "שעות פתיחה"
    doc.flags.append("ocr_call_failed")
    assert save_stem("1000000016", doc) == f"scan-{date.today().isoformat()}"


@pytest.mark.parametrize("change", [
    lambda d: d.unread.append(object()),
    lambda d: d.pages[0].signals.clear(),
    lambda d: d.pages[0].flags.append("handwriting_lines"),
    lambda d: d.pages[0].signals["hw_page_auto"].update(handwritten=True),
    lambda d: d.pages[0].signals["hw_page_auto"].update(routed=True),
    lambda d: d.blocks[0].ocr.update(engine="handwriting"),
    lambda d: d.blocks[0].ocr.update(mean_confidence=62),
    lambda d: d.blocks[0].flags.append("ocr_sign_unsure"),
    lambda d: d.blocks[0].lines[0].flags.append("word_uncertain"),
    lambda d: setattr(d.blocks[0].lines[0], "words", [{"text": "שעות", "confidence": 98},
                                                     {"text": "פתיחה", "confidence": 43}]),
    lambda d: d.blocks[0].lines[0].bbox.__setitem__(3, 63),
    lambda d: d.blocks.pop(),
])
def test_ambiguous_or_handwritten_uses_date(change):
    doc = photo()
    change(doc)
    assert save_stem("1000000016", doc) == f"scan-{date.today().isoformat()}"


def test_suggestion_cannot_be_a_path_or_device_name():
    assert save_stem("1000000016", photo('..\\Open:/ *"<>?|\u202eHours.')) == "Open Hours"
    for text in ("NUL", "com1", "LPT²", "....", "99"):
        assert save_stem("1000000016", photo(text)) == f"scan-{date.today().isoformat()}"
