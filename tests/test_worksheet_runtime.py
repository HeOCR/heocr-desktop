import sys
from unittest.mock import patch

from heocr_desktop import smoke


def test_desktop_can_check_codes_on_blank_worksheet():
    assert smoke._worksheet_runtime_problems() == []


def test_packaging_failure_is_visible_without_document_details():
    with patch.dict(sys.modules, zxingcpp=None):
        assert smoke._worksheet_runtime_problems() == ["Worksheet checks unavailable (ModuleNotFoundError)"]


def test_shared_mobile_smoke_checks_photos_without_desktop_barcodes(tmp_path):
    import json
    (tmp_path / "expect.json").write_text("{}")
    with (patch.object(smoke, "_worksheet_runtime_problems", return_value=["missing"]) as check,
          patch.object(smoke, "_runtime_problems", return_value=["other"]),
          patch.object(smoke, "_handwriting_problems", return_value=[]) as handwriting,
          patch.object(smoke.menu, "enabled", return_value=False)):
        smoke.run(str(tmp_path), resources=tmp_path, learned_photos=True)
        check.assert_not_called()
        handwriting.assert_not_called()  # phones stay print: the handwriting-lite check is desktop only
        smoke.run(str(tmp_path), resources=tmp_path, check_worksheet=True)
        check.assert_called_once()
        handwriting.assert_called_once()
        assert json.loads((tmp_path / "smoke-report.json").read_text())["runtime"] == ["other", "missing"]
