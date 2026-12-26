"""Move the apps to a newly published heocr release: every version, pin and model entry that follows heocr.

    python scripts/bump_heocr.py 0.4.10 [--wheel heocr-0.4.10-py3-none-any.whl]

It reads the release from PyPI (wheel URL and SHA-256) and GitHub (the tag's commit), checks the wheel against PyPI's
digest, and takes the line readers' pins from the wheel's own model table. When heocr requires companion packages
(``heocr-models-*``) at exact versions, the script records their wheel URLs and SHA-256 hashes from PyPI in
pins.json under ``heocr_companions`` for assemble_resources.with_companions. A line reader the wheel newly bundles,
with its licence and notice in the wheel, is pinned like the others. It stops without changing anything when a
step needs a person: heocr's Tesseract transport changed (the iOS review), a Tesseract model changed (a new gate
record), or the wheel lists a line reader the app does not pin yet and does not bundle. The CHANGELOG entry and the release notes are left
to write by hand; the script prints what is left.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PINS = ROOT / "tesseract" / "pins.json"
UA = {"User-Agent": "research-crawler/1.0"}
sys.path.insert(0, str(ROOT / "scripts"))
# Changes to heocr/ocr/tesseract.py that keep the commands and the TSV and hOCR that ios_tesseract.py answers to:
# (from, to): (SHA-256 before, SHA-256 after).
REVIEWED_TRANSPORTS = {
    # The runner hook and the tessdata cache.
    ("0.4.15", "0.4.16"): ("63bb72ed4004f78eb131ba4c7cac0701f2e9f433b4e2aafd9e2681ee61fb6da1",
                           "09a55993ffc791136554c499218a97bbd89bd58a1ab25b29da92c154191cf77d"),
    # An own error class for a Tesseract that is missing or does not start.
    ("0.4.25", "0.4.27"): ("09a55993ffc791136554c499218a97bbd89bd58a1ab25b29da92c154191cf77d",
                           "df7332b08143fa07268e19ce42a082a71903cf8e128aa2e8193bc23055322e23"),
}


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as response:
        return response.read()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def version_triple(version: str) -> str:
    """WiX compares three numbers: heocr x.y.z.w becomes x.y.(z*100+w)."""
    x, y, z, w = (list(map(int, version.split("."))) + [0, 0])[:4]
    return f"{x}.{y}.{z * 100 + w}"


def version_code(version: str) -> str:
    x, y, z, w = (list(map(int, version.split("."))) + [0, 0])[:4]
    return str(x * 1_000_000 + y * 10_000 + z * 100 + w)


def published_wheel(version: str, local: Path | None) -> tuple[str, str, bytes]:
    try:
        release = json.loads(fetch(f"https://pypi.org/pypi/heocr/{version}/json"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            sys.exit(f"HeOCR {version} is not published on PyPI")
        raise
    wheels = [f for f in release["urls"] if f["packagetype"] == "bdist_wheel"]
    if len(wheels) != 1:
        sys.exit(f"Expected one heocr {version} wheel on PyPI, found {len(wheels)}")
    url, digest = wheels[0]["url"], wheels[0]["digests"]["sha256"]
    data = local.read_bytes() if local else fetch(url)
    if sha256(data) != digest:
        sys.exit(f"The heocr {version} wheel does not match PyPI's SHA-256 {digest}")
    return url, digest, data


def companion_pins(wheel: bytes) -> dict:
    """The companions heocr requires (its METADATA), each with its wheel's URL and SHA-256 on PyPI."""
    import io

    from assemble_resources import COMPANION_REQUIREMENT

    with zipfile.ZipFile(io.BytesIO(wheel)) as archive:
        metadata = next(n for n in archive.namelist() if n.endswith(".dist-info/METADATA"))
        lines = archive.read(metadata).splitlines(keepends=True)
    out = {}
    for line in lines:
        if match := COMPANION_REQUIREMENT.match(line):
            name, version = match.group(1).decode(), match.group(2).decode()
            try:
                release = json.loads(fetch(f"https://pypi.org/pypi/{name}/{version}/json"))
            except urllib.error.HTTPError as error:
                if error.code == 404:
                    sys.exit(f"{name} {version}, which heocr requires, is not on PyPI")
                raise
            wheels = [f for f in release["urls"] if f["packagetype"] == "bdist_wheel"]
            if len(wheels) != 1:
                sys.exit(f"Expected one {name} {version} wheel on PyPI, found {len(wheels)}")
            out[name] = {"version": version, "url": wheels[0]["url"], "sha256": wheels[0]["digests"]["sha256"]}
    return out


def new_reader_pin(name: str, released, files: set[str]) -> dict:
    """A pin for a line reader the new wheel bundles with its licence and notice; its hashes are filled in below."""
    pin = {"revision": released.hf_revision, "url": released.url, "sha256": released.sha256, "size": released.size,
           "bundled": released.bundled, "licence": released.licence,
           "license": {"file": f"LICENSE.{name}"}, "notice": {"file": f"NOTICE.{name}"}}
    if f"heocr/models_data/CREDITS.{name}.txt" in files:
        pin["credits"] = {"file": f"CREDITS.{name}.txt"}
    return pin


def pin_new_readers(pins: dict, table: dict, files: set[str], new: str) -> list[str]:
    """Keep explicit exclusions subject to review before pinning any new bundled readers."""
    # A reader heocr lists but keeps out of its wheel may stay out of the apps too, by name and with a reason.
    left_out = pins.get("heocr_line_readers_not_shipped", {})
    for name in left_out:
        if name not in table:
            sys.exit(f"pins.json heocr_line_readers_not_shipped names {name}, which heocr {new} no longer lists")
        if table[name].bundled:
            sys.exit(f"heocr {new} bundles {name}, which the apps leave out: pin it in heocr_line_readers")
    unpinned = sorted(name for name in table if name.startswith("heocr_lines_")
                      and name not in pins["heocr_line_readers"] and name not in left_out)
    added = []
    for name in unpinned:
        released = table[name]
        if not (released.bundled and {f"heocr/models_data/LICENSE.{name}", f"heocr/models_data/NOTICE.{name}"} <= files):
            sys.exit(f"heocr {new} has a line reader the app does not pin yet and heocr does not bundle: {name}")
        pins["heocr_line_readers"][name] = new_reader_pin(name, released, files)
        added.append(name)
    return added


def tag_commit(version: str) -> str:
    ref = json.loads(fetch(f"https://api.github.com/repos/HeOCR/heocr/git/ref/tags/v{version}"))["object"]
    while ref["type"] == "tag":
        ref = json.loads(fetch(ref["url"]))["object"]
    return ref["sha"]


def model_table(wheel: bytes) -> tuple[dict, zipfile.ZipFile]:
    import io

    import assemble_resources

    path = ROOT / "build" / f"heocr-bump-{sha256(wheel)[:16]}.whl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(wheel)
    table = assemble_resources.heocr_model_table(path)
    path.unlink()
    return table, zipfile.ZipFile(io.BytesIO(wheel))


def edited(path: Path, edits: list[tuple[str, str]], optional: tuple[str, ...] = ()) -> tuple[Path, str]:
    """The file's new text. A missing required string stops the script before any file is written."""
    text = path.read_text(encoding="utf-8")
    for old, new in edits:
        if old not in text:
            if old in optional:
                continue
            sys.exit(f"{path.relative_to(ROOT)}: did not find {old!r}; nothing was changed")
        text = text.replace(old, new)
    return path, text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version")
    parser.add_argument("--wheel", type=Path, help="the wheel, already downloaded (still checked against PyPI)")
    args = parser.parse_args()
    new = args.version
    pins = json.loads(PINS.read_text(encoding="utf-8"))
    old = pins["heocr_wheel"]["version"]
    if old == new:
        sys.exit(f"Already on heocr {new}")

    url, digest, wheel = published_wheel(new, args.wheel)
    commit = tag_commit(new)
    table, archive = model_table(wheel)

    # Checks that need a person: nothing is written until they pass.
    transport = "https://raw.githubusercontent.com/HeOCR/heocr/v{}/src/heocr/ocr/tesseract.py"
    before, after = fetch(transport.format(old)), fetch(transport.format(new))
    # Each reviewed change needs the exact reviewed source in both tags and in the wheel.
    reviewed = REVIEWED_TRANSPORTS.get((old, new)) == (sha256(before), sha256(after))
    if (before != after and not reviewed) or archive.read("heocr/ocr/tesseract.py") != after:
        sys.exit(f"heocr/ocr/tesseract.py changed from {old} to {new}: review src/heocr_mobile/ios_tesseract.py first")
    refs = pins["desktop_heocr_model_refs"]  # the revisions the build uses, over heocr_models (assemble_resources.py)
    for key, base in pins["heocr_models"]["files"].items():
        pin = {**base, **refs.get(key, {})}
        released = table.get(pin["heocr_name"])
        if released is None or released.sha256 != pin["sha256"] or released.hf_revision != pin["revision"]:
            sys.exit(f"heocr {new} changes the Tesseract model {pin['heocr_name']} ({key}): that needs a new gate record")
    added = pin_new_readers(pins, table, set(archive.namelist()), new)
    companions = companion_pins(wheel)

    licences = (ROOT / "THIRD_PARTY_LICENSES.md").read_text(encoding="utf-8")
    android_wheel = f"heocr {old} wheel](https://pypi.org/project/heocr/{old}/)"
    licence_edits = [(f"[{old}](https://pypi.org/project/heocr/{old}/)", f"[{new}](https://pypi.org/project/heocr/{new}/)"),
                     (android_wheel, f"heocr {new} wheel](https://pypi.org/project/heocr/{new}/)")]
    for name, pin in pins["heocr_line_readers"].items():
        released = table[name]
        if released.hf_revision != pin["revision"]:
            if pin["revision"] in licences:
                licence_edits.append((pin["revision"], released.hf_revision))
            if pin["bundled"] and released.size != pin["size"]:
                old_mb, new_mb = f"({pin['size'] / 1e6:.1f} MB", f"({released.size / 1e6:.1f} MB"
                if old_mb in licences:
                    licence_edits.append((old_mb, new_mb))
        pin.update(revision=released.hf_revision, url=released.url, sha256=released.sha256, size=released.size,
                   bundled=released.bundled, licence=released.licence)
        for part in ("license", "notice", "credits"):
            attribution = pin.get(part)
            if attribution is None:
                continue
            if "file" in attribution:
                attribution["sha256"] = sha256(archive.read(f"heocr/models_data/{attribution['file']}"))
            else:
                attribution["url"] = re.sub(r"/resolve/[0-9a-f]{40}/", f"/resolve/{released.hf_revision}/", attribution["url"])
                attribution["sha256"] = sha256(fetch(attribution["url"]))
    if companions or "heocr_companions" in pins:
        pins["heocr_companions"] = companions
    pins["heocr_wheel"].update(version=new, url=url, sha256=digest)
    pins["heocr_mobile_wheel"].update(version=new, commit=commit, sha256=digest)

    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    # iOS marketing versions can lag the engine pin and must have three components.
    ios_section = re.search(r'^\[tool\.briefcase\.app\.mobile\]\n[^\[]*', project, re.M)
    if ios_section is None:
        sys.exit("pyproject.toml is missing the iOS app section")
    ios_version = ".".join(new.split(".")[:3])
    ios_updated, count = re.subn(r'^version = "[^"]+"$', f'version = "{ios_version}"',
                                 ios_section.group(), flags=re.M)
    if count != 1:
        sys.exit("pyproject.toml is missing the iOS app version")
    triple = re.search(r'^version_triple = "([^"]+)"', project, re.M).group(1)
    code = re.search(r'^version_code = "([^"]+)"', project, re.M).group(1)
    files = [(PINS, json.dumps(pins, indent=2, ensure_ascii=False) + "\n")]
    files.append(edited(ROOT / "pyproject.toml", [
        (ios_section.group(), ios_updated),
        (f'version = "{old}"', f'version = "{new}"'),
        (f"heocr=={old}", f"heocr=={new}"),
        (f"heocr-{old}-py3-none-any.whl", f"heocr-{new}-py3-none-any.whl"),
        (f"({old} would give", f"({new} would give"),
        (f'version_triple = "{triple}"', f'version_triple = "{version_triple(new)}"'),
        (f'version_code = "{code}"', f'version_code = "{version_code(new)}"'),
    ], optional=(f"({old} would give",)))
    files.append(edited(ROOT / "src" / "heocr_desktop" / "__init__.py", [(f'__version__ = "{old}"', f'__version__ = "{new}"')]))
    files.append(edited(ROOT / "android" / "tests" / "test_on_device.py", [(f'version("heocr") == "{old}"', f'version("heocr") == "{new}"')]))
    files.append(edited(ROOT / "src" / "heocr_mobile" / "ios_tesseract.py",
                        [(f'PINNED_VERSION = "{old}"', f'PINNED_VERSION = "{new}"')]))
    files.append(edited(ROOT / "README.md", [(f"Status: built with heocr {old}.", f"Status: built with heocr {new}."),
                                             (f"[{old}](https://pypi.org/project/heocr/{old}/)", f"[{new}](https://pypi.org/project/heocr/{new}/)")]))
    files.append(edited(ROOT / "THIRD_PARTY_LICENSES.md", licence_edits, optional=(android_wheel,)))
    changed = []
    for path, text in files:
        if path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
            changed.append(str(path.relative_to(ROOT)))

    print(f"heocr {old} -> {new}: wheel {digest}, tag commit {commit}")
    print(f"Windows {version_triple(new)}, Android version code {version_code(new)}, iOS {ios_version}")
    print("Changed: " + ", ".join(sorted(set(changed))))
    if companions:
        print("Companions: " + ", ".join(f"{name} {pin['version']}" for name, pin in sorted(companions.items())))
    if added:
        print(f"Newly pinned line readers: {', '.join(added)}; add each to THIRD_PARTY_LICENSES.md by hand.")
    print(f"Left to write: the CHANGELOG entry and docs/release-notes/{new}.md (from heocr's release notes).")


if __name__ == "__main__":
    main()
