"""Report a problem: a letter the person sends, with the version and the system and nothing of a document."""

from urllib.parse import parse_qs, urlsplit

import pytest

from heocr_desktop import app, i18n, menus, report


@pytest.mark.parametrize("language, ask", [("he", "נא לא לצרף מסמכים פרטיים."), ("en", "Please don't attach private documents.")])
def test_the_letter_holds_the_questions_the_version_and_the_system(language, ask, monkeypatch):
    monkeypatch.setattr(report, "system", lambda: "Example OS 12 + A&B #7")
    url = report.letter(language, "1.2.3")
    parts = urlsplit(url)
    fields = parse_qs(parts.query, strict_parsing=True)
    assert (parts.scheme, parts.path, set(fields)) == ("mailto", report.EMAIL, {"subject", "body"})
    lines = fields["body"][0].split("\r\n")
    assert ask in lines and lines[-2:] == ["HeOCR 1.2.3", report.system()]
    assert sum(line.endswith("?") for line in lines) == 3
    # The privacy page says what is filled in: the version, the system and the processor type. Another line here needs a change there.
    assert len([line for line in lines if line]) == 3 + 1 + 2
    assert "+" not in url and len(url) < 2000  # mail programs show a plus as it is; Windows cuts a long address

    gmail = report.gmail(language, "1.2.3")
    parts = urlsplit(gmail)
    assert (parts.scheme, parts.netloc, parts.path, parts.fragment) == ("https", "mail.google.com", "/mail/", "")
    assert parse_qs(parts.query, strict_parsing=True) == {
        "view": ["cm"], "fs": ["1"], "to": [report.EMAIL], "su": fields["subject"], "body": fields["body"],
    }
    assert len(gmail) < 2000


@pytest.mark.parametrize("language", ["he", "en"])
def test_the_app_opens_only_the_three_report_destinations(monkeypatch, language):
    monkeypatch.setattr(i18n, "load_language", lambda: language)
    monkeypatch.setattr(report, "system", lambda: "Example OS 12")
    monkeypatch.setattr(app, "app_version", lambda: "1.2.3")
    api, opened = app.Api(), []
    monkeypatch.setattr(api, "_open_url", lambda url: opened.append(url) or True)
    assert all(api.report_problem(how) for how in ("mail", "gmail", "page"))
    assert opened == [report.letter(language, "1.2.3"), report.gmail(language, "1.2.3"), report.PAGE[language]]
    assert not api.report_problem("https://example.org") and not api.report_problem(["mail"])
    assert len(opened) == 3
    monkeypatch.setattr(api, "_open_url", lambda url: False)
    assert not any(api.report_problem(how) for how in ("mail", "gmail", "page"))


@pytest.mark.parametrize("language, title", [("he", "דיווח על בעיה"), ("en", "Report a Problem")])
@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_the_help_menu_leads_to_the_report(language, title, platform):
    chosen = []
    item, = [i for i in menus.build(language, chosen.append, None, platform)[-1].items if i.title == title]
    item.function()
    assert chosen == ["report"]
