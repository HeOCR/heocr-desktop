"""Report a problem on phones: a letter the person sends, with the version and the system and nothing of a document."""

import platform
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from phone_app import start

from heocr_desktop import report
from heocr_mobile import device, screens

VERSIONS = {"app": "9.9.9", "heocr": "8.8.8", "tesseract": "7.7.7"}


@pytest.mark.parametrize("lang, ask", [("he", "נא לא לצרף מסמכים פרטיים"), ("en", "Please don’t attach private documents")])
def test_about_says_what_happens_before_the_button(lang, ask):
    page = screens.about(screens.UI[lang], lang, VERSIONS)
    assert page.index(ask) < page.index(f'href="{report.PAGE[lang]}"') < page.index('href="heocr:report"')
    assert report.EMAIL in page


def test_the_button_opens_a_letter_with_the_version_and_the_system_only(monkeypatch, tmp_path):
    app, module = start(monkeypatch, tmp_path)
    opened = []
    monkeypatch.setattr(module.device, "phone", lambda: {"android": "15", "sdk": 35, "model": "Secret Model"})
    monkeypatch.setattr(module.device, "write_mail", lambda _, url: opened.append(url) or True)
    app.show_about()
    app.navigate(None, "heocr:report")
    url, = opened
    lines = parse_qs(urlsplit(url).query, strict_parsing=True)["body"][0].split("\r\n")
    assert lines[-2:] == ["HeOCR 0", f"Android 15 {platform.machine()}"]
    assert "Secret" not in url and len(url) < 2000
    assert len([line for line in lines if line]) == 3 + 1 + 2  # the privacy page says what is filled in


def test_no_mail_app_is_said(monkeypatch, tmp_path):
    app, module = start(monkeypatch, tmp_path)
    said = []
    monkeypatch.setattr(module.device, "system", lambda: "Android 15 aarch64")
    monkeypatch.setattr(module.device, "write_mail", lambda *_: False)
    monkeypatch.setattr(app, "toast", lambda *text, **_: said.append(text))
    app.navigate(None, "heocr:report")
    assert said == [(app.t["report_failed"], app.t["report_failed_sub"])]


@pytest.mark.parametrize("installed", [True, False])
def test_android_asks_for_a_mail_app(monkeypatch, installed):
    asked = []

    class Intent:
        ACTION_SENDTO = "sendto"

        def __init__(self, action, uri):
            asked.append((action, uri))

    monkeypatch.setattr(device, "_jclass", {"android.content.Intent": Intent, "android.net.Uri": SimpleNamespace(parse=str)}.get)

    def begin(_intent):
        if not installed:
            raise RuntimeError("ActivityNotFoundException")

    assert device.write_mail(SimpleNamespace(startActivity=begin), "mailto:x") is installed
    assert asked == [("sendto", "mailto:x")]

@pytest.mark.parametrize("lang", ["he", "en"])
def test_phone_uses_the_external_browser_for_the_form(monkeypatch, tmp_path, lang):
    app, module = start(monkeypatch, tmp_path)
    opened = []
    monkeypatch.setattr(module.device, "open_in_browser", lambda _, url: opened.append(url))
    page = screens.about(screens.UI[lang], lang, VERSIONS)
    assert f'id="report-problem" class="row" href="{report.PAGE[lang]}"' in page
    app.navigate(None, report.PAGE[lang])
    assert opened == [report.PAGE[lang]]
