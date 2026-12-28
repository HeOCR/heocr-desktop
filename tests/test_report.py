"""Report a problem: a letter the person sends, with the version and the system and nothing of a document."""

from urllib.parse import parse_qs, urlsplit

import pytest

from heocr_desktop import app, i18n, menus, report


@pytest.mark.parametrize("language, ask", [("he", "נא לא לצרף מסמכים פרטיים."), ("en", "Please don't attach private documents.")])
def test_the_letter_holds_the_questions_the_version_and_the_system(language, ask):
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


def test_the_app_opens_the_letter_or_the_page_and_nothing_else(monkeypatch):
    monkeypatch.setattr(i18n, "load_language", lambda: "en")
    api, opened = app.Api(), []
    monkeypatch.setattr(api, "_open_url", lambda url: opened.append(url) or True)
    assert api.report_problem("mail") and api.report_problem("page")
    assert opened == [report.letter("en", app.app_version()), report.PAGE["en"]]
    assert not api.report_problem("https://example.org") and not api.report_problem(["mail"])
    assert len(opened) == 2
    monkeypatch.setattr(api, "_open_url", lambda url: False)  # no mail program: the window says so
    assert not api.report_problem("mail")


@pytest.mark.parametrize("language, title", [("he", "דיווח על בעיה"), ("en", "Report a Problem")])
@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_the_help_menu_leads_to_the_report(language, title, platform):
    chosen = []
    item, = [i for i in menus.build(language, chosen.append, None, platform)[-1].items if i.title == title]
    item.function()
    assert chosen == ["report"]
