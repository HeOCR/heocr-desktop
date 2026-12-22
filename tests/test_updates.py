import json
import subprocess
from types import SimpleNamespace

import pytest

from heocr_desktop import app, updates


@pytest.fixture(autouse=True)
def prefs(tmp_path, monkeypatch):
    monkeypatch.setattr(updates, "directory", lambda: tmp_path)
    monkeypatch.setattr(updates, "curl", lambda: "fake-curl")


def release(tag="v0.4.16"):
    return {"tag_name": tag, "assets": [
        {"name": f"HeOCR-{tag[1:]}-{suffix}", "state": "uploaded", "browser_download_url": "https://invalid/"}
        for suffix in ("windows-x64.msi", "macos.dmg")
    ]}


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_updates_send_people_to_our_own_pages(platform, monkeypatch):
    monkeypatch.setattr(updates.sys, "platform", platform)
    v = updates.available(release(), "0.4.9", platform)
    assert v == "0.4.16"
    assert updates.link(v, "download") == "https://heocr.org/download"
    assert updates.link(v, "notes") == "https://heocr.org/release-notes"
    assert updates.link(v, "download", "en") == "https://heocr.org/en/download"
    assert updates.link(v, "notes", "en") == "https://heocr.org/en/release-notes"
    assert updates.link(v, "https://invalid") is None
    assert updates.link("../../file", "download") is None


def test_missing_invalid_or_old_releases_are_silent():
    for data in (None, {}, release("v0.4.15"), release("v0.3.0"), release("v0.5.0-rc1"),
                 release("v2.0.0/other"), dict(release(), prerelease=True),
                 dict(release(), draft=True), dict(release(), assets=[])):
        assert updates.available(data, "0.4.15", "darwin") is None
    assert updates.available(release("v0.4.15.1"), "0.4.15", "darwin") == "0.4.15.1"
    assert updates.available(release(), "0.3.0", "linux") is None


def test_one_request_per_rolling_day(monkeypatch):
    calls = []
    clock = [100000]
    monkeypatch.setattr(updates.time, "time", lambda: clock[0])

    def get(cmd, **kwargs):
        calls.append(cmd)
        assert cmd[1] == "-q" and cmd[-1] == updates.LATEST
        assert "--location" not in cmd and "--retry" not in cmd
        assert cmd[cmd.index("--user-agent") + 1] == "research-crawler/1.0"
        return SimpleNamespace(stdout=json.dumps(release()).encode() + b"200")

    monkeypatch.setattr(subprocess, "run", get)
    assert updates.latest() == release()
    clock[0] += 86399
    assert updates.latest() == release() and len(calls) == 1
    clock[0] += 1
    assert updates.latest() == release() and len(calls) == 2


def test_offline_and_opt_out(monkeypatch):
    calls = []

    def fail():
        calls.append(1)
        raise OSError

    monkeypatch.setattr(updates, "fetch_latest", fail)
    api = app.Api()
    assert not api.set_updates(False)
    api._check_updates()
    assert not calls
    assert api.set_updates(True)
    api._check_updates()
    api._check_updates()
    assert calls == [1] and api._update is None


def test_no_redirect(monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=b"{}302"))
    with pytest.raises(ValueError):
        updates.fetch_latest()
