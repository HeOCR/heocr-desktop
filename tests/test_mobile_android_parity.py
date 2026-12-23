"""Android next to the desktop: the same kinds of files, several shared pictures, and nothing lost on the way."""

import asyncio
import tomllib
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import phone_app
import pytest

from heocr_desktop import engine
from heocr_mobile import device

ROOT = Path(__file__).resolve().parents[1]


def android():
    return tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["tool"]["briefcase"]["app"]["heocr_mobile"]["android"]


def test_the_picker_and_the_share_sheet_take_the_same_types():
    filters = android()["android_manifest_activity_extra_content"].split("</intent-filter>")
    for action in ("SEND", "VIEW"):
        one, = (part for part in filters if f'action.{action}"' in part)
        assert all(f'mimeType="{mime}"' in one for mime in device.MIME_TYPES), action
    several, = (part for part in filters if 'action.SEND_MULTIPLE"' in part)
    assert 'mimeType="image/*"' in several and "pdf" not in several


def test_a_saved_web_page_is_read():
    result = engine.convert(ROOT / "tests/fixtures/garden.source.html")
    assert result.kind == "ok" and "הדקלים" in result.doc.text


def test_a_spreadsheet_is_read(tmp_path):
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package = "http://schemas.openxmlformats.org/package/2006"
    path = tmp_path / "garden.xlsx"
    with ZipFile(path, "w") as book:
        for name, xml in {
            "[Content_Types].xml": f'<Types xmlns="{package}/content-types"><Default Extension="rels" ContentType='
                '"application/vnd.openxmlformats-package.relationships+xml"/><Override PartName="/xl/workbook.xml" ContentType='
                '"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/></Types>',
            "_rels/.rels": f'<Relationships xmlns="{package}/relationships"><Relationship Id="r1" Type="{office}/officeDocument" '
                'Target="xl/workbook.xml"/></Relationships>',
            "xl/workbook.xml": f'<workbook xmlns="{main}" xmlns:r="{office}"><sheets><sheet name="גינה" sheetId="1" r:id="r1"/>'
                "</sheets></workbook>",
            "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{package}/relationships"><Relationship Id="r1" '
                f'Type="{office}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
            "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{main}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>עגבניות'
                '</t></is></c><c r="B1"><v>12</v></c></row></sheetData></worksheet>',
        }.items():
            book.writestr(name, '<?xml version="1.0" encoding="UTF-8"?>' + xml)
    result = engine.convert(path)
    assert result.kind == "ok" and "עגבניות" in result.doc.text and "12" in result.doc.text


def test_shared_pictures_arrive_in_order(monkeypatch):
    Intent = SimpleNamespace(ACTION_SEND="SEND", ACTION_SEND_MULTIPLE="SEND_MULTIPLE", ACTION_VIEW="VIEW",
                             EXTRA_STREAM="stream", FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY=0x00100000)
    monkeypatch.setattr(device, "_jclass", lambda _: Intent)
    pictures = ["one", None, "two"]
    several = SimpleNamespace(size=lambda: 3, get=lambda i: pictures[i])
    intent = SimpleNamespace(getAction=lambda: "SEND_MULTIPLE", getFlags=lambda: 1,
                             getParcelableArrayListExtra=lambda _: several)
    assert device.incoming_uris(intent) == ["one", "two"]
    assert device.incoming_uris(None) == []


def test_several_shared_pictures_are_one_document(monkeypatch, tmp_path):
    app, module = phone_app.start(monkeypatch, tmp_path)
    calls = []

    async def read_pictures(uris, shared=False):
        calls.append(("pictures", uris, shared))

    async def read_uri(uri, shared=False):
        calls.append(("one", uri, shared))

    monkeypatch.setattr(app, "read_pictures", read_pictures)
    monkeypatch.setattr(app, "read_uri", read_uri)
    monkeypatch.setattr(module.device, "_jclass", lambda _: object)
    app._impl.native.getIntent = lambda: None
    app._impl.native.setIntent = lambda _: None

    async def share():
        for uris in (["a", "b"], ["c"]):
            monkeypatch.setattr(module.device, "incoming_uris", lambda _, uris=uris: uris)
            app.on_focus(None)
            await asyncio.sleep(0)

    asyncio.run(share())
    assert calls == [("pictures", ["a", "b"], True), ("one", "c", True)]


def test_settings_during_a_reading_returns_to_it(monkeypatch, tmp_path):
    app, module = phone_app.start(monkeypatch, tmp_path)
    awake = []
    app.private_storage.mkdir(exist_ok=True)
    monkeypatch.setattr(module.device, "keep_awake", lambda _, on: awake.append(on))
    monkeypatch.setattr(module.device, "app_locale_available", lambda: False)
    app.reading, app.reading_page = object(), "<reading>"
    app.show(app.reading_page, "reading")
    app.show_settings()
    assert app.screen == "settings" and app.on_back()
    assert app.screen == "reading" and app.reading is not None and app.webview.pages[-1] == "<reading>"
    assert awake == [True, True, True]
    app.show_settings()
    app.reading = None  # it ended meanwhile
    app.on_back()
    assert app.screen == "home" and awake[-1] is False


def test_a_theme_change_keeps_the_page(monkeypatch, tmp_path, capsys):
    app, module = phone_app.start(monkeypatch, tmp_path)
    followed = []
    monkeypatch.setattr(module.device, "restyle", followed.append)
    app.loop = SimpleNamespace(call_soon=lambda *_: None, call_later=None)
    app.show("<result>", "result")
    shown = len(app.webview.pages)
    app._impl._listener.onConfigurationChanged("new")
    assert followed and len(app.webview.pages) == shown and app.screen == "result"
    assert "screen=result" in capsys.readouterr().out


@pytest.mark.parametrize("name, expected", [("letter 3.12.2026", "letter 3.12.2026"), ("scan.pdf", "scan"),
                                            ("photo.v2.jpeg", "photo.v2"), ("מכתב.docx", "מכתב"), ("גן", "גן")])
def test_a_date_at_the_end_of_a_name_is_not_a_file_type(monkeypatch, tmp_path, name, expected):
    _, module = phone_app.start(monkeypatch, tmp_path)
    assert module.base_name(name) == expected
