import hashlib
import contextlib
import plistlib
import subprocess
from unittest.mock import Mock

import pytest

from heocr_desktop import self_update as auto, updates


def sha(data):
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def settings(monkeypatch, tmp_path):
    monkeypatch.setattr(updates, "directory", lambda: tmp_path)
    monkeypatch.setattr(updates, "exclusive", lambda name: contextlib.nullcontext())
    monkeypatch.setattr(auto, "run", Mock(return_value=b"source=Notarized Developer ID"))
    monkeypatch.setattr(auto, "mac_app", lambda: tmp_path / "HeOCR.app")
    monkeypatch.setattr(auto, "windows_app", lambda: "C:/Apps/HeOCR.exe")
    monkeypatch.setattr(auto, "powershell", lambda: ["PowerShell", "-Command"])
    monkeypatch.setattr(auto, "verify_mac", Mock())
    monkeypatch.setattr(auto, "swap", Mock())
    return tmp_path


def release(monkeypatch, platform):
    monkeypatch.setattr(auto.sys, "platform", platform)
    name = updates.installer("0.4.17", platform)
    body = b"installer"
    assets = {name: body, auto.APPCAST: auto.appcast("0.4.17", len(body), sha(body))}
    fetch = Mock(side_effect=lambda v, key, size, dest: dest.write_bytes(assets[key]))
    monkeypatch.setattr(updates, "download_asset", fetch)
    return {"tag_name": "v0.4.17", "assets": [
        dict(name=k, state="uploaded", size=len(v), digest="sha256:" + sha(v)) for k, v in assets.items()
    ]}, assets


def test_mac_opt_in_and_quit(monkeypatch, settings):
    data, assets = release(monkeypatch, "darwin")
    assert auto.prepare(data, "0.4.15") is None
    assert not updates.download_asset.called
    assert auto.opted_in(True)
    pending = auto.prepare(data, "0.4.15")
    assert pending and pending.path.read_bytes() == b"installer"
    assert not auto.swap.called
    assert not auto.opted_in(False)
    auto.on_quit(pending)
    assert not auto.swap.called
    auto.opted_in(True)
    auto.on_quit(pending)
    auto.swap.assert_called_once()
    assert auto.verify_mac.call_count == 4
    assert not pending.path.exists()


def test_invalid_feed_cannot_change_the_download(monkeypatch, settings):
    data, assets = release(monkeypatch, "darwin")
    auto.opted_in(True)
    assets[auto.APPCAST] = b"<rss>bad</rss>"
    data["assets"][1].update(size=len(assets[auto.APPCAST]), digest="sha256:" + sha(assets[auto.APPCAST]))
    assert auto.prepare(data, "0.4.15") is None
    assert updates.download_asset.call_count == 1
    assert not auto.swap.called


def test_no_mac_upgrade_without_notarization(monkeypatch, settings):
    data, _ = release(monkeypatch, "darwin")
    auto.opted_in(True)
    pending = auto.prepare(data, "0.4.15")
    auto.run.return_value = b"source=Developer ID"
    auto.on_quit(pending)
    assert not auto.swap.called


def test_reject_unsigned_app_and_wrong_metadata(monkeypatch, tmp_path):
    info = tmp_path / "Contents/Info.plist"
    info.parent.mkdir()
    info.write_bytes(plistlib.dumps({"CFBundleIdentifier": auto.BUNDLE, "CFBundleShortVersionString": "0.4.16"}))
    run = Mock(return_value=b"source=Notarized Developer ID")
    monkeypatch.setattr(auto, "run", run)
    auto.verify_mac(tmp_path, "0.4.16")
    assert auto.REQUIREMENT in run.call_args_list[0].args[-2]
    with pytest.raises(ValueError):
        auto.verify_mac(tmp_path, "0.4.17")
    run.side_effect = OSError
    with pytest.raises(OSError):
        auto.verify_mac(tmp_path, "0.4.16")


def test_windows_checks_before_and_after_exit(settings, monkeypatch):
    # Simulate Windows on other platforms without changing the host's file-lock backend.
    popen = Mock()
    monkeypatch.setattr(auto.subprocess, "Popen", popen)
    data, _ = release(monkeypatch, "win32")
    auto.opted_in(True)
    pending = auto.prepare(data, "0.4.15")
    assert pending and not popen.called
    check = auto.run.call_args.args[-1]
    assert auto.WINDOWS_CHECK in check and "msiexec" not in check
    assert check.count("Get-AuthenticodeSignature") == 2 and "Thumbprint" in check
    env = auto.run.call_args.kwargs["env"]
    assert env["HEOCR_EXE"] == auto.windows_app()
    assert env["HEOCR_MSI"] == str(pending.path)
    assert env["HEOCR_SHA"] == pending.sha
    updates.set_enabled(False)
    auto.on_quit(pending)
    assert not popen.called
    updates.set_enabled(True)
    auto.on_quit(pending)
    script = popen.call_args.args[0][-1]
    assert auto.WINDOWS_CHECK in script
    assert "WaitForExit" in script and "Thumbprint" in script and "Get-FileHash" in script
    assert "'/qn', '/norestart'" in script and "RunAs" not in script
    assert popen.call_args.kwargs["env"]["HEOCR_PRODUCT_VERSION"] == "0.4.1700"
    pending.path.write_bytes(b"changed")
    auto.on_quit(pending)
    popen.assert_called_once()


def test_windows_rejects_failed_signature_check_before_ready(settings, monkeypatch):
    data, _ = release(monkeypatch, "win32")
    assert not auto.opted_in()
    assert auto.prepare(data, "0.4.15") is None
    assert not auto.run.called and not updates.download_asset.called
    auto.opted_in(True)
    error = subprocess.CalledProcessError(1, "powershell")
    auto.run.side_effect = [error]
    with pytest.raises(subprocess.CalledProcessError):
        auto.prepare(data, "0.4.15")
    assert not updates.download_asset.called
    # A correct release hash alone cannot authorise a new or cached MSI.
    for _ in range(2):
        auto.run.side_effect = [b"", error]
        with pytest.raises(subprocess.CalledProcessError):
            auto.prepare(data, "0.4.15")
        assert auto.WINDOWS_CHECK in auto.run.call_args.args[-1]
    updates.download_asset.assert_called_once()


def test_bad_pins_and_changed_download(monkeypatch, settings):
    data, assets = release(monkeypatch, "darwin")
    auto.opted_in(True)
    row = data["assets"][0]
    assets[row["name"]] = b"malicious"
    assert auto.prepare(data, "0.4.15") is None
    assert not (settings / row["name"]).exists()
    row["digest"] = ""
    with pytest.raises(ValueError):
        auto.prepare(data, "0.4.15")
    assert not auto.swap.called


def test_release_writer_requires_stapling_and_gatekeeper(tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "scripts/write_appcast.py"
    spec = importlib.util.spec_from_file_location("write_appcast", script)
    writer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(writer)
    dmg = tmp_path / "HeOCR-0.4.17-macos.dmg"
    dmg.write_bytes(b"example")
    run = Mock(return_value=b"unsigned")
    monkeypatch.setattr(auto, "run", run)
    with pytest.raises(ValueError):
        writer.write_feed(dmg, "0.4.17")
    assert not (tmp_path / auto.APPCAST).exists()
    run.return_value = b"source=Notarized Developer ID"
    writer.write_feed(dmg, "0.4.17")
    assert (tmp_path / auto.APPCAST).read_bytes() == auto.appcast("0.4.17", 7, sha(b"example"))
    assert "stapler" in run.call_args_list[0].args
