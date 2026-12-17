import hashlib
import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.xfail(reason="ci/prestage-0.4.17 only: heocr 0.4.17 is pinned by commit until it is tagged", strict=True)
def test_release_requires_clean_commit_and_published_pins(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import release_check as check

    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    pins = json.loads((ROOT / "tesseract/pins.json").read_text("utf-8"))
    version = project["project"]["version"]
    wheel = pins["heocr_wheel"]
    commit = "a" * 40
    monkeypatch.setattr(check.bump_heocr, "tag_commit", lambda v: pins["heocr_mobile_wheel"]["commit"])
    monkeypatch.setattr(check.bump_heocr, "published_wheel", lambda v, local: (wheel["url"], wheel["sha256"], b""))
    monkeypatch.setattr(check.subprocess, "check_output",
                        lambda cmd, **kw: commit if cmd[1] == "rev-parse" else "")
    check.check(version, commit, project, pins)
    with pytest.raises(ValueError, match="versions"):
        check.check("9.9.9", commit, project, pins)
    with pytest.raises(ValueError, match="approved"):
        check.check(version, "b" * 40, project, pins)
    monkeypatch.setattr(check.bump_heocr, "published_wheel", lambda v, local: (wheel["url"], "b" * 64, b""))
    with pytest.raises(ValueError, match="wheel"):
        check.check(version, commit, project, pins)
    monkeypatch.setattr(check.subprocess, "check_output", lambda *a, **kw: commit)
    with pytest.raises(ValueError, match="clean"):
        check.check(version, commit, project, pins)


@pytest.mark.parametrize("valid", [True, False])
def test_mac_checks_embedded_app_before_writing_feed(tmp_path, monkeypatch, valid):
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import verify_mac as mac

    dmg = tmp_path / "HeOCR-0.4.16-macos.dmg"
    dmg.write_bytes(b"fixture")
    feed = tmp_path / "appcast.xml"
    run = Mock(return_value=b"source=Notarized Developer ID")
    monkeypatch.setattr(mac.signed, "run", run)

    def verify_app(app, version):
        assert app.name == "HeOCR.app" and version == "0.4.16"
        if not valid:
            raise ValueError("Wrong team")
        exe = app / "Contents/MacOS/HeOCR"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"signed fixture")

    monkeypatch.setattr(mac.signed, "verify_mac", verify_app)
    if valid:
        receipt = mac.verify(dmg, "0.4.16")
        assert receipt["appcastSha256"] == hashlib.sha256(feed.read_bytes()).hexdigest()
        assert any("validate" in c.args and c.args[-1].name == "HeOCR.app" for c in run.call_args_list)
    else:
        with pytest.raises(ValueError, match="Wrong team"):
            mac.verify(dmg, "0.4.16")
        assert not feed.exists()
    assert any("-readonly" in c.args and "-noautoopen" in c.args for c in run.call_args_list)
    assert any("detach" in c.args for c in run.call_args_list)


@pytest.mark.skipif(not shutil.which("pwsh"), reason="PowerShell unavailable")
@pytest.mark.parametrize("manual", [False, True])
def test_windows_payload(tmp_path, manual):
    # Run the actual release script with invented file, certificate, MSI and smoke responses.
    verifier = ROOT / "scripts/verify_windows.ps1"
    signed = tmp_path / ("dist" if manual else "dist/signed")
    signed.mkdir(parents=True)
    (signed / "HeOCR.msi").write_bytes(b"fixture")
    (tmp_path / "build").mkdir()
    script = r"""
$ErrorActionPreference = 'Stop'
function Get-AuthenticodeSignature($LiteralPath) {
    $exe = $LiteralPath.EndsWith('.exe')
    if ($LiteralPath -like '*app_packages*') { throw 'Selected CLI instead of desktop' }
    $bad = ($case -eq 'msi' -and !$exe) -or ($case -eq 'exe' -and $exe)
    if ($manual) {
        return @{Status=$(if ($bad) {'HashMismatch'} else {'NotSigned'})}
    }
    $key = if ($case -eq 'mismatch' -and $exe) {'second'} else {'first'}
    @{Status=$(if ($bad) {'NotSigned'} else {'Valid'}); SignerCertificate=@{Thumbprint=$key}}
}
function New-Object($ComObject) {
    $model = [PSCustomObject]@{}
    $model | Add-Member ScriptMethod OpenDatabase { $this }
    $model | Add-Member ScriptMethod OpenView { $this }
    $model | Add-Member ScriptMethod Execute { }
    $model | Add-Member ScriptMethod Fetch { $this }
    $model | Add-Member ScriptMethod StringData { if ($case -eq 'version') {'0.4.1600'} else {'0.4.1700'} }
    return $model
}
function Start-Process($FilePath, [switch]$Wait, [switch]$PassThru, $ArgumentList) {
    $app = 'build/verified-payload/PFiles64/HeOCR'
    New-Item -ItemType Directory -Path "$app/app_packages/bin" -Force | Out-Null
    Set-Content "$app/app_packages/bin/heocr.exe" 'cli'
    if ($case -ne 'cli-only') { Set-Content "$app/HeOCR.exe" 'fixture' }
    return @{ExitCode=0}
}
function python { $global:LASTEXITCODE = 0 }
$manual = $env:MANUAL -eq 'yes'
foreach ($case in 'msi','exe','mismatch','version','cli-only','valid') {
    if ($manual -and $case -eq 'mismatch') { continue }
    if (Test-Path build/verified-payload) { Remove-Item -Recurse build/verified-payload }
    try { & $env:VERIFY_SCRIPT -Version 0.4.17 -Unsigned:$manual }
    catch {
        if ($case -eq 'valid' -or $_.Exception.Message -notmatch 'signature|signer mismatch|product version|one desktop launcher') { throw }
        if (Test-Path release) { throw 'Staged before verification' }
        continue
    }
    if ($case -ne 'valid') { throw "Accepted $case" }
}
"""
    subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", script], check=True,
                   env=dict(os.environ, VERIFY_SCRIPT=str(verifier), MANUAL="yes" if manual else "no"), cwd=tmp_path, timeout=60)
    receipt = json.loads((tmp_path / "windows-verification.json").read_text("utf-8"))
    assert receipt["msiSha256"] == hashlib.sha256(b"fixture").hexdigest()
    assert receipt["signerThumbprint"] == (None if manual else "first")
    assert receipt["windowsSigning"] == ("unsigned-manual" if manual else "authenticode")


@pytest.mark.skipif(shutil.which("pwsh") is None, reason="requires PowerShell")
@pytest.mark.parametrize("names, token, expected", [
    ((), False, "unsigned-manual"),
    (("SIGNPATH_ORGANIZATION_ID", "SIGNPATH_PROJECT_SLUG", "SIGNPATH_SIGNING_POLICY_SLUG"), True, "authenticode"),
    (("SIGNPATH_ORGANIZATION_ID", "SIGNPATH_PROJECT_SLUG", "SIGNPATH_SIGNING_POLICY_SLUG"), False, None),
    (("SIGNPATH_ORGANIZATION_ID",), True, None),
    (("SIGNPATH_PROJECT_SLUG",), False, None),
    ((), True, None),
])
def test_windows_signing_policy_is_unsigned_only_without_any_signpath(tmp_path, names, token, expected):
    script = Path(__file__).resolve().parents[1] / "scripts" / "windows_signing_policy.ps1"
    out = tmp_path / "out"
    env = {k: v for k, v in os.environ.items() if not k.startswith("SIGNPATH_")}
    env.update({name: "x" for name in names}, SIGNPATH_TOKEN_SET="true" if token else "false", GITHUB_OUTPUT=str(out))
    done = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-File", str(script)],
                          env=env, capture_output=True, text=True, timeout=60)
    if expected is None:
        assert done.returncode != 0 and "partly configured" in done.stdout + done.stderr
        assert not out.exists()
    else:
        assert done.returncode == 0, done.stderr
        assert out.read_text("utf-8").strip() == f"mode={expected}"
