import hashlib
import importlib.util
import io
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("fetch_rcedit", Path(__file__).resolve().parents[1] / "scripts" / "fetch_rcedit.py")
fetch_rcedit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fetch_rcedit)


def opener_for(*outcomes):
    calls = []

    def opener(url, timeout):
        calls.append(url)
        outcome = outcomes[len(calls) - 1]
        if isinstance(outcome, Exception):
            raise outcome
        return io.BytesIO(outcome)

    return opener, calls


def test_retries_a_timeout_then_installs_the_pinned_file(tmp_path, monkeypatch):
    body = b"rcedit"
    monkeypatch.setattr(fetch_rcedit, "SHA256", hashlib.sha256(body).hexdigest())
    opener, calls = opener_for(TimeoutError("The read operation timed out"), body)
    dest = tmp_path / "tools" / "rcedit-x64.exe"
    fetch_rcedit.fetch(dest, sleep=lambda s: None, opener=opener)
    assert dest.read_bytes() == body and len(calls) == 2
    assert not dest.with_name("rcedit-x64.exe.part").exists()
    fetch_rcedit.fetch(dest, sleep=lambda s: None, opener=opener)  # present and valid: no download
    assert len(calls) == 2


def test_wrong_bytes_are_never_installed(tmp_path):
    opener, calls = opener_for(*[b"tampered"] * 3)
    dest = tmp_path / "rcedit-x64.exe"
    with pytest.raises(SystemExit, match="Could not download"):
        fetch_rcedit.fetch(dest, attempts=3, sleep=lambda s: None, opener=opener)
    assert not dest.exists() and len(calls) == 3


def test_pins_match_the_installed_briefcase():
    pytest.importorskip("briefcase.integrations.rcedit")
    assert fetch_rcedit.briefcase_pins() == (fetch_rcedit.URL, fetch_rcedit.SHA256)
