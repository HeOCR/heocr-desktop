"""Optional anonymous desktop updates. No document, web-view URL or machine identifier enters this module."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from heocr_desktop.i18n import settings_path

LATEST = "https://api.github.com/repos/HeOCR/heocr-desktop/releases/latest"
RELEASES = "https://github.com/HeOCR/heocr-desktop/releases"
# Where people are sent: our own pages. GitHub is only read by the app itself.
PAGES = {"download": "download", "notes": "release-notes"}
DAY = 86400
MAX_JSON = 1024 * 1024


def directory() -> Path:
    return settings_path().parent / "updates"


def enabled() -> bool:
    try:
        return not (directory() / "disabled").exists()
    except OSError:
        return False


def set_enabled(value: bool) -> bool:
    try:
        marker = directory() / "disabled"
        if value is True:
            marker.unlink(missing_ok=True)
        elif value is False:
            marker.parent.mkdir(parents=True, exist_ok=True)
            marker.touch()
    except OSError:
        pass
    return enabled()


@contextmanager
def exclusive(name):
    """A nonblocking OS lock. Releasing a crashed process also releases its lock."""
    root = directory()
    root.mkdir(parents=True, exist_ok=True)
    with (root / name).open("a+b") as handle:
        if sys.platform == "win32":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def save(path, data):
    fd, name = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def version(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2,3}", value):
        parts = tuple(map(int, value.split(".")))
        return parts + (0,) * (4 - len(parts))
    return ()


def installer(number, platform):
    suffix = {"darwin": "macos.dmg", "win32": "windows-x64.msi"}.get(platform)
    if suffix and version(number):
        return f"HeOCR-{number}-{suffix}"


def link(number, action, language="he"):
    if installer(number, sys.platform) and action in PAGES:
        return f"https://heocr.org/{'' if language == 'he' else 'en/'}{PAGES[action]}"


def curl():
    # Never use PATH, a user's curlrc, a proxy, netrc, cookies or a browser session.
    if sys.platform == "win32":
        return str(Path(os.environ["SystemRoot"]) / "System32" / "curl.exe")
    return "/usr/bin/curl"


def fetch_latest():
    """One direct HTTPS GET. Do not follow redirects or retry."""
    result = subprocess.run(
        [curl(), "-q", "--silent", "--fail", "--proto", "=https", "--noproxy", "*",
         "--max-time", "5", "--max-filesize", str(MAX_JSON), "--user-agent", "research-crawler/1.0",
         "--write-out", "%{http_code}", LATEST],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=7, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    body, status = result.stdout[:-3], result.stdout[-3:]
    if status != b"200" or len(body) > MAX_JSON:
        raise ValueError("Invalid release response")
    return json.loads(body)


def latest():
    """Reserve the entire day before doing I/O. Concurrent launches and failed requests share the limit."""
    with exclusive("daily.lock"):
        path = directory() / "latest.json"
        state = json.loads(path.read_text("utf-8")) if path.exists() else {}
        now = time.time()
        if not enabled():
            return
        if now - state.get("attempt", 0) < DAY:
            return state.get("release")
        save(path, {"attempt": now})
        release = fetch_latest()
        save(path, {"attempt": now, "release": release})
        return release


def available(release, current, platform):
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return
    tag = release.get("tag_name")
    if not isinstance(tag, str) or not tag.startswith("v"):
        return
    number = tag[1:]
    name = installer(number, platform)
    if name and version(current) and version(number) > version(current):
        if any(isinstance(a, dict) and a.get("name") == name and a.get("state") == "uploaded"
               for a in release.get("assets", [])):
            return number


def download_asset(number, name, size, target):
    """Fetch a fixed release asset. GitHub redirects downloads to HTTPS storage."""
    if not version(number) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name) or name.startswith("."):
        raise ValueError("Invalid release asset")
    subprocess.run(
        [curl(), "-q", "--silent", "--fail", "--proto", "=https", "--proto-redir", "=https",
         "--location", "--max-redirs", "3", "--noproxy", "*", "--max-time", "300",
         "--max-filesize", str(size), "--user-agent", "research-crawler/1.0",
         "--output", str(target), f"{RELEASES}/download/v{number}/{name}"],
        stdin=subprocess.DEVNULL, capture_output=True, timeout=310, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if target.stat().st_size != size:
        raise ValueError("Incomplete release asset")
