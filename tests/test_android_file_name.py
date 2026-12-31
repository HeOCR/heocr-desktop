"""Display names on the phone are untrusted text, including when a camera title has a dot."""

from html import escape, unescape
import re
from types import SimpleNamespace

import pytest

from heocr_mobile import screens


@pytest.mark.parametrize("lang", ["he", "en"])
def test_extension_follows_the_whole_stem_on_android(monkeypatch, lang):
    monkeypatch.setattr(screens, "IOS", False)
    name = "מכתב <א> & ב.גרסה 21.JPG"
    shown = '<bdi dir="ltr"><bdi>מכתב &lt;א&gt; &amp; ב.גרסה 21</bdi>.JPG</bdi>'
    assert unescape(re.sub(r"<[^>]*>", "", shown)) == name
    t = screens.UI[lang]
    item = SimpleNamespace(name=name, id="a" * 32, text=True, photo=False)
    for page in (
        screens.file_card(name, 500),
        screens.home(t, lang, [item]),
        screens.saved_readings(t, lang, [item]),
        screens.saved_reading(t, lang, name, text="שלום"),
    ):
        assert shown in page
        assert "<א>" not in page


def test_other_titles_are_still_escaped_text(monkeypatch):
    monkeypatch.setattr(screens, "IOS", False)
    for title in ("שלום", "שלום.", ".פרטי", "בוקר. שלום לכולם", "one & two.jpg", "דף.<b>"):
        assert screens.file_name(title) == escape(title)
    monkeypatch.setattr(screens, "IOS", True)
    assert screens.file_name("דף & דף.pdf") == "דף &amp; דף.pdf"
