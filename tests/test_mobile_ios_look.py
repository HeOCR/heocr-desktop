"""The iPhone's look (heocr_mobile/ios.css, screens.IOS): the shared screens inside iOS's own bars, still with no script."""

import ast
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image
from test_mobile_screens import check_page, doc, links

from heocr_desktop import i18n
from heocr_mobile import preferences, screens, unsure

FORMATS = ["docx", "txt", "json"]


def ios_strings(lang):
    """``ios_device.apply_strings``, taken from its source: the module itself loads only on an iPhone."""
    source = (Path(screens.__file__).parent / "ios_device.py").read_text("utf-8")
    function, = (node for node in ast.parse(source).body
                 if isinstance(node, ast.FunctionDef) and node.name == "apply_strings")
    scope = {}
    exec(compile(ast.Module([function], []), "ios_device.py", "exec"), scope)  # noqa: S102 - our own source
    return scope["apply_strings"](screens.strings(lang), lang)


@pytest.fixture
def ios(monkeypatch):
    monkeypatch.setattr(screens, "IOS", True)
    monkeypatch.setattr(screens, "symbols", {name: "data:image/png;base64,AAAA" for name in screens.SF_SYMBOLS})


def pages(monkeypatch, lang):
    t, d = ios_strings(lang), i18n.STRINGS[lang]
    choices = preferences.Choices()
    readings = [SimpleNamespace(id="a" * 32, name="מכתב", text=True, photo=True)]
    return {
        "home": screens.home(t, lang),
        "reading": screens.reading(t, d, lang, "מכתב.pdf", 412_000, False, 1, 3, 24),
        "result": screens.result(t, d, lang, doc(monkeypatch), "מכתב.pdf", 3, True, FORMATS, unsure.Annotations()),
        "settings": screens.settings(t, lang, choices, [], 10_000_000, 0, True),
        "about": screens.about(t, lang, {"app": "0.1.0", "heocr": "0.2.0rc1", "tesseract": "5.5.3"}),
        "saved": screens.saved_readings(t, lang, readings),
        **{kind: screens.problem(t, d, lang, kind) for kind in ("unreadable", "empty", "partial")},
    }


@pytest.mark.parametrize("lang", ["he", "en"])
def test_every_screen_has_the_iphone_bars(monkeypatch, ios, lang):
    for name, page in pages(monkeypatch, lang).items():
        check_page(page, lang)
        assert '<header class="ios-nav">' in page and '<header class="appbar' not in page, name
        assert "viewport-fit=cover" in page and "-webkit-text-size-adjust:100%" in page
        assert re.search(r'<body class="app ios[ "]', page), name


def test_android_keeps_its_own_look(monkeypatch):
    assert not screens.IOS
    for name, page in pages(monkeypatch, "he").items():
        assert "ios-nav" not in page and "ios-toolbar" not in page and "viewport-fit" not in page, name
        assert 'class="group"' not in page and '<header class="appbar' in page, name


def test_the_toolbar_leaves_saving_and_formats_to_ios(monkeypatch, ios):
    page = pages(monkeypatch, "en")["result"]
    assert {"copy", "share", "more", "diagnostics"} <= links(page)
    # iOS's share sheet saves to Files, and its action sheet lists the formats.
    assert not {"save-docx", "save-txt", "share-docx", "share-txt", "share-json", "share-text"} & links(page)
    assert 'aria-label="Copy all"' in page and "sf-copy" in page


def test_a_reading_ends_only_with_cancel(monkeypatch, ios):
    assert links(pages(monkeypatch, "en")["reading"]) == {"cancel"}


def test_the_image_comparison_keeps_its_pager_and_toolbar(monkeypatch, ios):
    t = ios_strings("he")
    first, second = SimpleNamespace(index=0), SimpleNamespace(index=1)
    with Image.new("RGB", (40, 40), "white") as image:
        page = screens.side(t, "he", "<garden>", FORMATS, [first, second], first, image, [], None)
    assert 'class="pager"' in page and "&lt;garden&gt;" in page and 'aria-pressed="true"' in page
    assert re.search(r'<body class="app ios side-screen has-toolbar"', page)


def test_settings_are_grouped_and_say_the_default(monkeypatch, ios):
    page = pages(monkeypatch, "en")["settings"]
    assert page.count('class="group"') >= 3 and ios_strings("en")["kinds_foot"] in page
    assert re.search(r'<body class="app ios grouped"', page)
    assert "Android" not in page.split("</style>")[-1]


def test_large_text_reflows(monkeypatch, ios):
    monkeypatch.setattr(screens, "text_percent", 194)
    page = pages(monkeypatch, "he")["result"]
    assert "-webkit-text-size-adjust:194%" in page and 'class="app ios ax ' in page


def test_a_missing_symbol_falls_back_to_the_brand_icon(monkeypatch, ios):
    monkeypatch.setattr(screens, "symbols", {})
    page = pages(monkeypatch, "en")["result"]
    assert 'class="sf ' not in page and '<footer class="ios-toolbar">' in page
