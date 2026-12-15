"""Publish alongside the DMG after stapling. Never emit a feed for an unsigned build."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from heocr_desktop import self_update, updates  # noqa: E402


def write_feed(dmg, version):
    if dmg.name != updates.installer(version, "darwin"):
        raise ValueError("Unexpected DMG name")
    self_update.run("/usr/bin/xcrun", "stapler", "validate", dmg)
    self_update.gatekeeper(dmg, "open")
    body = self_update.appcast(version, dmg.stat().st_size, self_update.digest(dmg))
    dmg.with_name(self_update.APPCAST).write_bytes(body)


if __name__ == "__main__":
    write_feed(Path(sys.argv[1]), sys.argv[2])
