"""Check a desktop release against the published engine before signing either installer."""
import json
import subprocess
import sys
import tomllib
from pathlib import Path

import bump_heocr

ROOT = Path(__file__).resolve().parents[1]


def check(version, commit, project, pins):
    app = project["tool"]["briefcase"]
    desktop = app["app"]["heocr_desktop"]
    wheel = pins["heocr_wheel"]
    source = pins["heocr_mobile_wheel"]
    if not (version == project["project"]["version"] == app["version"] == wheel["version"]
            == source["version"] and "heocr==" + version in desktop["requires"]
            and desktop["windows"]["version_triple"] == bump_heocr.version_triple(version)):
        raise ValueError("Desktop, installer and engine versions must agree")
    if commit != subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip():
        raise ValueError("Check out the approved desktop commit")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT):
        raise ValueError("Use a clean release checkout")
    if "commit" in wheel or source["commit"] != bump_heocr.tag_commit(version):
        raise ValueError("Expected the published engine tag")
    url, digest, _ = bump_heocr.published_wheel(version, None)
    if wheel["url"] != url or wheel["sha256"] != digest or source["sha256"] != digest:
        raise ValueError("Published engine wheel differs from the release pins")
    print(f"Desktop {commit}, engine {version} at {source['commit']}, wheel SHA-256 {digest}")


if __name__ == "__main__":
    check(*sys.argv[1:], tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8")),
          json.loads((ROOT / "tesseract/pins.json").read_text(encoding="utf-8")))
