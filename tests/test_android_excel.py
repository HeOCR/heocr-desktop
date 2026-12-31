from types import SimpleNamespace

import pytest

from heocr_desktop import exports, i18n
from heocr_mobile import device, screens


@pytest.mark.parametrize("lang", ["he", "en"])
def test_android_offers_the_desktop_workbook_only_for_exportable_tables(lang, monkeypatch):
    t = screens.strings(lang)
    table = SimpleNamespace(kind="table", cells=[])
    doc = SimpleNamespace(blocks=[table], to_xlsx=lambda: b"workbook")

    def menu():
        return screens.more_sheet(t, exports.desktop_formats(doc))

    assert "heocr:save-xlsx" not in menu()
    table.cells.append({"text": "דיו"})
    sheet = menu()
    assert i18n.STRINGS[lang]["save_xlsx"] in sheet
    assert sheet.index("heocr:save-xlsx") < sheet.index("heocr:save-txt")
    assert exports.export(doc, "xlsx") == b"workbook"
    assert device.XLSX_MIME in device.MIME_TYPES
    monkeypatch.setattr(screens, "IOS", True)
    assert "heocr:save-xlsx" not in menu()
    monkeypatch.setattr(screens, "IOS", False)
    doc.to_xlsx = None
    assert "heocr:save-xlsx" not in menu()
