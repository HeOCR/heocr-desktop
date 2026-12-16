"""Put Briefcase's RCEdit into its tool cache before `briefcase build windows`.

Briefcase downloads rcedit-x64.exe once, with a single attempt. When GitHub's release download
times out, `briefcase build` fails and no HeOCR.exe is produced. This fetches the same pinned
file with retries and checks its SHA-256, so Briefcase finds it and skips the download.
"""

from __future__ import annotations

import hashlib
import os
import sys
import time
import urllib.request
from pathlib import Path

URL = "https://github.com/electron/rcedit/releases/download/v2.0.0/rcedit-x64.exe"
SHA256 = "3e7801db1a5edbec91b49a24a094aad776cb4515488ea5a4ca2289c400eade2a"
ATTEMPTS = 6


def briefcase_pins() -> tuple[str, str]:
    """The URL and hash pinned by the installed Briefcase, so a Briefcase bump cannot drift."""
    from briefcase.integrations.rcedit import RCEdit

    return RCEdit.download_url.fget(None), RCEdit.download_hash.fget(None).removeprefix("sha256:")


def tools_dir() -> Path:
    """Briefcase's own data path rule (briefcase.commands.base), plus its "tools" folder."""
    home = os.environ.get("BRIEFCASE_HOME")
    if home:
        return Path(home).resolve() / "tools"
    from platformdirs import PlatformDirs

    app = "org.beeware.briefcase" if sys.platform == "darwin" else "briefcase"
    return PlatformDirs(appname=app, appauthor="BeeWare").user_cache_path / "tools"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch(dest: Path, attempts: int = ATTEMPTS, sleep=time.sleep, opener=urllib.request.urlopen) -> None:
    if dest.is_file() and digest(dest) == SHA256:
        print(f"RCEdit already present: {dest}")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    for attempt in range(1, attempts + 1):
        try:
            with opener(URL, timeout=60) as response:
                part.write_bytes(response.read())
            if digest(part) != SHA256:
                raise ValueError("SHA-256 mismatch")
            part.replace(dest)
            print(f"RCEdit installed: {dest} (attempt {attempt})")
            return
        except (OSError, ValueError) as error:
            part.unlink(missing_ok=True)
            print(f"RCEdit download attempt {attempt}/{attempts} failed: {error}", file=sys.stderr)
            if attempt < attempts:
                sleep(min(60, 5 * 2 ** (attempt - 1)))
    raise SystemExit(f"Could not download RCEdit from {URL}")


def main() -> None:
    if briefcase_pins() != (URL, SHA256):
        raise SystemExit(f"Briefcase pins RCEdit {briefcase_pins()}; update scripts/fetch_rcedit.py to match")
    fetch(tools_dir() / "rcedit-x64.exe")


if __name__ == "__main__":
    main()
