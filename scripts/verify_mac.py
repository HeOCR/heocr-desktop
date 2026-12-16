"""Verify the distribution disk image and the exact app inside it without launching Finder."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import write_appcast
from heocr_desktop import self_update as signed, updates


def verify(dmg, version):
    if dmg.name != updates.installer(version, "darwin") or dmg.is_symlink():
        raise ValueError("Unexpected disk image")
    sha = signed.digest(dmg)
    signed.run("/usr/bin/codesign", "--verify", "--strict", "-R=" + signed.DEVELOPER_ID, dmg)
    signed.run("/usr/bin/xcrun", "stapler", "validate", dmg)
    signed.gatekeeper(dmg, "open")
    with tempfile.TemporaryDirectory() as directory:
        mount = Path(directory) / "volume"
        mount.mkdir()
        signed.run("/usr/bin/hdiutil", "attach", "-readonly", "-nobrowse", "-noautoopen",
                   "-mountpoint", mount, dmg)
        try:
            app = mount / "HeOCR.app"
            signed.verify_mac(app, version)
            signed.run("/usr/bin/xcrun", "stapler", "validate", app)
            executable = signed.digest(app / "Contents/MacOS/HeOCR")
        finally:
            signed.run("/usr/bin/hdiutil", "detach", mount)
    if signed.digest(dmg) != sha:
        raise ValueError("Disk image changed during verification")
    write_appcast.write_feed(dmg, version)
    return {"version": version, "dmgSha256": sha, "executableSha256": executable,
            "appcastSha256": signed.digest(dmg.with_name(signed.APPCAST))}


if __name__ == "__main__":
    receipt = verify(Path(sys.argv[1]), sys.argv[2])
    receipt["commit"] = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=Path(__file__).resolve().parents[1], text=True
    ).strip()
    print(json.dumps(receipt, indent=2))
