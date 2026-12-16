import sys
from unittest.mock import patch

from heocr_desktop import smoke


def test_desktop_can_check_codes_on_blank_worksheet():
    assert smoke._worksheet_runtime_problems() == []


def test_packaging_failure_is_visible_without_document_details():
    with patch.dict(sys.modules, zxingcpp=None):
        assert smoke._worksheet_runtime_problems() == ["Worksheet checks unavailable (ModuleNotFoundError)"]
