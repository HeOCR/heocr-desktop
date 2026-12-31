from types import SimpleNamespace

import pytest

from heocr_desktop import i18n
from heocr_mobile import screens, unsure


@pytest.mark.parametrize("lang", ["he", "en"])
def test_handwriting_tip_depends_on_the_available_reader(lang):
    t = screens.strings(lang)
    assert t["handwriting_tip"] in screens.home(t, lang, handwriting=True)
    assert t["handwriting_tip"] not in screens.home(t, lang)


@pytest.mark.parametrize("lang", ["he", "en"])
def test_ocr_caution_in_both_views_stays_outside_the_document(lang):
    t = screens.strings(lang)
    page = SimpleNamespace(index=0)
    doc = SimpleNamespace(text="", blocks=[], pages=[page], format="pdf")
    for ocr in (True, False):
        page.route = "ocr" if ocr else "text"
        main = screens.result(t, i18n.STRINGS[lang], lang, doc, "דף.pdf", 1, ocr, ["txt"], unsure.Annotations())
        side = screens.side(t, lang, "דף.pdf", ["txt"], [page], page, None, [], 0)
        assert main.count(t["ocr_caution"]) == side.count(t["ocr_caution"]) == int(ocr)
        assert t["ocr_caution"] not in main.partition("</head>")[2].split('<article class="doc"', 1)[1]
