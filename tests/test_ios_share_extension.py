"""The iPhone share extension is offered for, and saves, every kind of file the app reads (a Mac with Swift only)."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(sys.platform != "darwin" or shutil.which("swiftc") is None, reason="needs a Mac with Swift")
def test_the_extension_takes_every_kind_of_file_the_app_reads(tmp_path):
    (tmp_path / "in").mkdir()
    check = tmp_path / "check"
    subprocess.run(["swiftc", ROOT / "tests/fixtures/ios-share/main.swift", ROOT / "ios/share/ShareInbox.swift", "-o", check], check=True)
    result = subprocess.run([check, tmp_path, ROOT / "ios/share/Info.plist"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "RULE_OK" in result.stdout and "ZIP_REFUSED" in result.stdout
