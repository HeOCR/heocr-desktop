"""Report a problem: a letter the person sends, with the version and the system and nothing of a document."""

from urllib.parse import parse_qs, urlsplit

import pytest

from heocr_desktop import app, i18n, menus, problem, report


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


def test_send_only_typed_text_and_shown_details_over_one_connection(monkeypatch):
    import json
    from types import SimpleNamespace

    calls = []

    class Connection:
        def __init__(self, host, port, timeout, context):
            assert isinstance(context, problem.truststore.SSLContext)
            assert (host, port, timeout) == ("donate.heocr.org", 443, 10)

        def request(self, method, path, body, headers):
            assert (method, path) == ("POST", "/v1/report")
            assert headers["User-Agent"] == "HeOCR-Desktop"
            assert headers["Content-Type"] == "application/json"
            calls.append(json.loads(body))

        def getresponse(self):
            return SimpleNamespace(status=201, read=lambda n: b'{"number":"ABC123ABC123"}')

        def close(self):
            pass

    monkeypatch.setattr(problem.secrets, "token_hex", lambda n: "abc123abc123" + "0" * 20)
    monkeypatch.setattr(problem.http.client, "HTTPSConnection", Connection)
    monkeypatch.setattr(app, "app_version", lambda: "1.2.3")
    api = app.Api()
    api._source = app.Path("invented.pdf")
    assert api.send_report(" דוגמה ", "reader@example.org") == "ABC123ABC123"
    assert calls == [dict(problem.details("1.2.3"), id="abc123abc123" + "0" * 20, message="דוגמה", email="reader@example.org")]
    assert api.send_report("  ", "") is None
    assert api.send_report("x" * 4001, "") is None
    assert len(calls) == 1
    with api._sending_report:
        assert api.send_report("example", "") is None
    assert len(calls) == 1


@pytest.mark.parametrize("failure", [OSError(), TimeoutError(), 429, 302, 503, 201])
def test_problem_failure_no_retry(monkeypatch, failure):
    from types import SimpleNamespace

    calls = []

    def post(method, path, body, headers):
        calls.append(1)
        assert b'"email"' not in body
        if isinstance(failure, Exception):
            raise failure

    connection = SimpleNamespace(request=post, getresponse=lambda: SimpleNamespace(status=failure, read=lambda n: b"{}"), close=lambda: None)
    monkeypatch.setattr(problem.http.client, "HTTPSConnection", lambda *a, **kw: connection)
    assert problem.Sender().send("counter missing", "", "1.2.3") is None
    assert len(calls) == 1



def test_retry_keeps_the_id_until_the_draft_changes_or_the_receipt_arrives(monkeypatch):
    import json
    import re

    requests = []

    def post(body):
        data = json.loads(body)
        requests.append(data)
        assert re.fullmatch("[a-f0-9]{32}", data["id"])
        if len(requests) == 1:
            return "INVALID"
        if len(requests) >= 4:
            return data["id"][:12].upper()
        return None

    monkeypatch.setattr(problem, "_post", post)
    sender = problem.Sender()
    assert sender.send("First", "", "1.2.3") is None
    assert sender.send(" First ", "", "1.2.3") is None
    assert requests[0] == requests[1]
    assert sender.send("Second", "", "1.2.3") is None
    assert sender.send("Second", "reader@example.org", "1.2.3")
    assert sender.send("Second", "reader@example.org", "1.2.3")
    assert len({r["id"] for r in requests}) == 4

def test_report_network_permission_is_scoped_to_host_port_and_sending_thread(monkeypatch):
    import socket
    from threading import Thread

    from heocr_desktop import engine

    target = ("192.0.2.1", 443)
    with monkeypatch.context() as patch:
        patch.setattr(socket, "_heocr_offline", False, raising=False)
        patch.setattr(socket, "getaddrinfo", lambda *args: [(2, 1, 6, "", target)])
        patch.setattr(socket.socket, "connect", lambda sock, address: None)
        patch.setattr(socket.socket, "connect_ex", lambda sock, address: 0)
        engine.install_offline_guard()
        with socket.socket() as sock:
            with engine.report_connection():
                with pytest.raises(engine.NetworkBlocked):
                    socket.getaddrinfo("other.example.org", 443)
                socket.getaddrinfo("donate.heocr.org", 443)
                sock.connect(target)
                with pytest.raises(engine.NetworkBlocked):
                    sock.connect_ex((target[0], 80))
                with pytest.raises(engine.NetworkBlocked):
                    sock.connect(("192.0.2.2", 443))
                blocked = []

                def other_thread():
                    try:
                        sock.connect(target)
                    except engine.NetworkBlocked:
                        blocked.append(True)

                thread = Thread(target=other_thread)
                thread.start()
                thread.join()
                assert blocked == [True]
            with pytest.raises(engine.NetworkBlocked):
                sock.connect(target)
            with pytest.raises(engine.NetworkBlocked):
                socket.getaddrinfo("donate.heocr.org", 443)
