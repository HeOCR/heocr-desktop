"""Opt-in, signed desktop upgrades. The manual installer stays available on every failure."""
from __future__ import annotations

import ctypes
import hashlib
import os
import plistlib
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from heocr_desktop import updates

APPCAST = "appcast.xml"
BUNDLE = "io.github.heocr.heocr_desktop"
DEVELOPER_ID = ('anchor apple generic and certificate leaf[subject.OU] = "8X657D2YAU" and '
                'certificate leaf[field.1.2.840.113635.100.6.1.13] exists')
REQUIREMENT = f'{DEVELOPER_ID} and identifier "{BUNDLE}"'


def opted_in(value=None):
    try:
        path = updates.directory() / "automatic-install"
        if value is True and updates.enabled():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
        elif value is False:
            path.unlink(missing_ok=True)
        return path.is_file()
    except OSError:
        return False


def appcast(number, size, sha):
    """A single-enclosure Sparkle-style feed. Only locally constructed URLs are valid."""
    url = f"{updates.RELEASES}/download/v{number}/{updates.installer(number, 'darwin')}"
    return f'''<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0" xmlns:sparkle="http://www.andymatuschak.org/xml-namespaces/sparkle">
<channel><title>HeOCR</title><item><title>HeOCR {number}</title>
<enclosure url="{url}" length="{size}" type="application/octet-stream"
 sparkle:version="{number}" sparkle:shortVersionString="{number}" sha256="{sha}"/>
</item></channel></rss>
'''.encode()


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pin(release, name, limit):
    asset, = [row for row in release["assets"] if row.get("name") == name]
    if (asset.get("state") != "uploaded" or type(asset["size"]) is not int
            or not 0 < asset["size"] <= limit or not re.fullmatch("sha256:[a-f0-9]{64}", asset["digest"])):
        raise ValueError("Invalid installer pin")
    return asset["size"], asset["digest"][7:]


def run(*args, env=None):
    result = subprocess.run(list(map(str, args)), check=True, timeout=120, capture_output=True, env=env,
                            stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return result.stdout + result.stderr


def gatekeeper(path, kind):
    extra = ["--context", "context:primary-signature"] if kind == "open" else []
    result = run("/usr/sbin/spctl", "--assess", "--verbose=4", "--type", kind, *extra, path)
    if b"source=Notarized Developer ID" not in result:
        raise ValueError("Missing notarization")


def verify_mac(app, version):
    if app.is_symlink():
        raise ValueError("Unexpected link")
    run("/usr/bin/codesign", "--verify", "--deep", "--strict", "-R=" + REQUIREMENT, app)
    gatekeeper(app, "exec")
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != BUNDLE or info.get("CFBundleShortVersionString") != version:
        raise ValueError("Wrong application or version")


def mac_app():
    from Foundation import NSBundle

    path = Path(NSBundle.mainBundle().bundlePath())
    if (path.name != "HeOCR.app" or path.parent not in (Path("/Applications"), Path.home() / "Applications")
            or path.resolve() != path or not os.access(path.parent, os.W_OK)):
        raise ValueError("Use a manual installation")
    return path


def swap(installed, staged):
    # Darwin renamex_np(RENAME_SWAP). Failure leaves the installed bundle untouched.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renamex_np(os.fsencode(installed), os.fsencode(staged), 0x00000002) != 0:
        raise OSError(ctypes.get_errno(), "Cannot exchange application bundles")


def mac_install(update):
    app = mac_app()
    verify_mac(app, update.current)
    gatekeeper(update.path, "open")
    with tempfile.TemporaryDirectory(dir=app.parent, prefix=".heocr-install-") as tmp:
        staged = Path(tmp) / "HeOCR.app"
        mount = Path(tmp) / "image"
        mount.mkdir()
        run("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen",
            "-mountpoint", mount, update.path)
        try:
            source = mount / "HeOCR.app"
            verify_mac(source, update.number)
            run("/usr/bin/ditto", source, staged)
        finally:
            run("/usr/bin/hdiutil", "detach", mount)
        verify_mac(staged, update.number)
        if opted_in() and updates.enabled():
            swap(app, staged)


# No shell interpolation of release or filesystem data. Hold the MSI open without write/delete
# sharing from verification through msiexec. Never request elevation or relax execution policy.
WINDOWS_CHECK = r"""
  if ((Get-FileHash -Algorithm SHA256 -LiteralPath $env:HEOCR_MSI).Hash -ne $env:HEOCR_SHA) { exit 1 }
  $old = Get-AuthenticodeSignature -LiteralPath $env:HEOCR_EXE
  $new = Get-AuthenticodeSignature -LiteralPath $env:HEOCR_MSI
  if ($old.Status -ne 'Valid' -or $new.Status -ne 'Valid' -or
      !$old.SignerCertificate.Thumbprint -or !$new.SignerCertificate.Thumbprint -or
      $old.SignerCertificate.Thumbprint -ne $new.SignerCertificate.Thumbprint) { exit 1 }
  $installer = New-Object -ComObject WindowsInstaller.Installer
  $db = $installer.OpenDatabase($env:HEOCR_MSI, 0)
  $query = $db.OpenView("SELECT ``Value`` FROM ``Property`` WHERE ``Property``='ProductVersion'")
  $query.Execute()
  if ($query.Fetch().StringData(1) -ne $env:HEOCR_PRODUCT_VERSION) { exit 1 }
"""

WINDOWS = r"""
$ErrorActionPreference = 'Stop'
$owner = Get-Process -Id ([int]$env:HEOCR_PARENT) -ErrorAction SilentlyContinue
if ($owner -and !$owner.WaitForExit(120000)) { exit 1 }
$file = [IO.File]::Open($env:HEOCR_MSI, 'Open', 'Read', 'Read')
try {
""" + WINDOWS_CHECK + r"""
  $process = Start-Process -FilePath "$env:SystemRoot\System32\msiexec.exe" -Wait -PassThru -ArgumentList @(
    '/i', ('"' + $env:HEOCR_MSI + '"'), '/qn', '/norestart')
} finally { $file.Dispose() }
if ($process.ExitCode -in 0, 3010) { Remove-Item -LiteralPath $env:HEOCR_MSI }
"""


def powershell():
    return [str(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"),
            "-NoLogo", "-NonInteractive", "-NoProfile", "-Command"]


def windows_app():
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetModuleFileNameW(None, buffer, len(buffer))
    if not 0 < length < len(buffer) or Path(buffer.value).name.lower() != "heocr.exe":
        raise ValueError("Not the packaged application")
    return buffer.value


def windows_env(update):
    x, y, z, w = updates.version(update.number)
    return dict(os.environ, HEOCR_PARENT=str(os.getpid()), HEOCR_SHA=update.sha,
                HEOCR_MSI=str(update.path), HEOCR_EXE=windows_app(), HEOCR_PRODUCT_VERSION=f"{x}.{y}.{z * 100 + w}")


def windows_install(update):
    subprocess.Popen([*powershell(), WINDOWS], env=windows_env(update), stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


@dataclass(frozen=True)
class Pending:
    current: str
    number: str
    path: Path
    sha: str


def prepare(release, current):
    """Called off the UI thread. A pending update can only originate in the daily check."""
    if not opted_in() or not updates.enabled():
        return
    number = updates.available(release, current, sys.platform)
    if not number:
        return
    name = updates.installer(number, sys.platform)
    size, sha = pin(release, name, 600_000_000)
    with updates.exclusive("installer.lock"), tempfile.TemporaryDirectory(dir=updates.directory()) as tmp:
        if sys.platform == "darwin":
            length, feed_sha = pin(release, APPCAST, 16384)
            verify_mac(mac_app(), current)
            feed = Path(tmp) / APPCAST
            updates.download_asset(number, APPCAST, length, feed)
            if digest(feed) != feed_sha or feed.read_bytes() != appcast(number, size, sha):
                return
        elif sys.platform == "win32":
            windows_app()
            run(*powershell(), "if ((Get-AuthenticodeSignature -LiteralPath "
                "([Diagnostics.Process]::GetProcessById(" + str(os.getpid()) +
                ").MainModule.FileName)).Status -ne 'Valid') { exit 1 }")
        else:
            return
        if not opted_in() or not updates.enabled():
            return
        target = updates.directory() / name
        if target.is_symlink() or not target.is_file() or digest(target) != sha:
            source = Path(tmp) / name
            updates.download_asset(number, name, size, source)
            if digest(source) != sha:
                return
            os.replace(source, target)
        pending = Pending(current, number, target, sha)
        if sys.platform == "win32":
            # Check cached installers too. Never signal installerReady on a failed check.
            run(*powershell(), "$ErrorActionPreference = 'Stop'\n" + WINDOWS_CHECK, env=windows_env(pending))
        if opted_in() and updates.enabled():
            return pending


def on_quit(update):
    try:
        if not update or not opted_in() or not updates.enabled():
            return
        with updates.exclusive("installer.lock"):
            if update.path.is_symlink() or digest(update.path) != update.sha:
                return
            if sys.platform == "darwin":
                mac_install(update)
                update.path.unlink(missing_ok=True)
            elif sys.platform == "win32":
                windows_install(update)
    except Exception:
        pass  # Keep the existing app and the manual download path.
