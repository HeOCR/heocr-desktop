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
    assert (parts.scheme, parts.path, set(fields)) == ("mailto", "contact@heocr.org", {"subject", "body"})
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


def test_report_post_is_explicit_bounded_and_does_not_include_document_data(monkeypatch):
    import json
    from types import SimpleNamespace

    from heocr_desktop import problem

    def post(argv, **kwargs):
        assert argv[-1] == "https://donate.heocr.org/v1/report"
        assert "--location" not in argv and "--retry" not in argv and "@-" in argv
        assert argv[argv.index("--user-agent") + 1] == "HeOCR-Desktop"
        assert kwargs["timeout"] == 12
        assert "example.org" not in str(argv) and "מספור" not in str(argv)
        assert json.loads(kwargs["input"]) == {
            "id": report_id, "product": "desktop", "message": "מספור", "email": "writer@example.org",
            "version": "1.2.3", "system": "macOS 14.1", "processor": "arm64",
        }
        return SimpleNamespace(stdout=b'{"number":"123456789ABC"}201')

    monkeypatch.setattr(problem.platform, "mac_ver", lambda: ("14.1", (), ""))
    monkeypatch.setattr(problem.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(app, "app_version", lambda: "1.2.3")
    api = app.Api()
    api._source = app.Path("invented.pdf")
    report_id = api._report_id
    with api._sending_report:
        assert api.send_report("example", "") is None
    monkeypatch.setattr(problem.subprocess, "run", post)
    assert api.send_report(" מספור ", "writer@example.org") == "123456789ABC"
    assert api.send_report(" ", "") is None
    assert api.send_report("x" * 4001, "") is None


@pytest.mark.parametrize("failure", ["refused", "timeout", "offline", "bad_receipt", "redirect"])
def test_problem_post_never_retries_or_reports_false_success(monkeypatch, failure):
    import subprocess
    from types import SimpleNamespace

    from heocr_desktop import problem

    calls = []

    def post(argv, **kwargs):
        calls.append(1)
        assert b'"email"' not in kwargs["input"]
        if failure == "refused":
            raise subprocess.CalledProcessError(22, argv)
        if failure == "timeout":
            raise subprocess.TimeoutExpired(argv, 12)
        if failure == "offline":
            raise OSError()
        return SimpleNamespace(stdout=b'{}201' if failure == "bad_receipt" else b'{"number":"123456789ABC"}302')

    monkeypatch.setattr(problem.subprocess, "run", post)
    assert app.Api().send_report("Missing counter", "") is None
    assert calls == [1]


def test_report_id_survives_failures_and_edits_until_a_valid_receipt(monkeypatch):
    import json
    from types import SimpleNamespace
    from uuid import UUID

    from heocr_desktop import problem

    sent = []

    def post(argv, **kwargs):
        sent.append(json.loads(kwargs["input"]))
        if len(sent) == 1:
            raise TimeoutError()
        if len(sent) == 2:
            return SimpleNamespace(stdout=b'{"number":"bad"}201')
        return SimpleNamespace(stdout=b'{"number":"123456789ABC"}201')

    api = app.Api()
    monkeypatch.setattr(problem.subprocess, "run", post)
    assert api.send_report("First", "") is None
    assert api.send_report("First", "") is None
    assert api.send_report("Edited", "reader@example.org") == "123456789ABC"
    assert api.send_report("Edited", "reader@example.org") == "123456789ABC"
    assert len(sent) == 4
    first, retry, edit, fresh = (data["id"] for data in sent)
    assert UUID(first).version == 4 and UUID(first).hex == first
    assert first == retry == edit and fresh != first
