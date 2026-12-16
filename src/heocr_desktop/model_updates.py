"""Desktop model packs. A running process always uses one immutable snapshot.

GitHub's release metadata carries each asset's name, byte count and SHA-256, so
the complete v1 manifest can be reconstructed and checked against the digest of
the separately published JSON file without a second launch request.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

from heocr_desktop import updates

MANIFEST = "heocr-models-v1.json"
READERS = {
    "heocr_lines_handwriting.onnx": "HANDWRITING_READER",
    "heocr_lines_modern.onnx": "LINE_READER",
    "heocr_lines_print.onnx": "PRINT_LINE_READER",
    "ppocrv5_mobile_det.onnx": "PHOTO_DETECTOR",
    "uvdoc_flat_int8.onnx": "SHEET_FLATTENER",
}
PRINT = {"heocr_" + name + ".traineddata" for name in
         ("phist_measured", "modern_measured", "literature", "pointed")}
FILES = PRINT | READERS.keys()
MAX_SIZE = 200_000_000
_ACTIVE = None


def cache():
    if sys.platform == "darwin":
        base = Path.home() / "Library/Caches"
    else:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache"))
    return base / "HeOCR" / "models-v1"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def canonical(number, files):
    return (json.dumps({"version": number, "format": 1, "files": files},
                       sort_keys=True, separators=(",", ":")) + "\n").encode()


def checked(pack):
    if not isinstance(pack, dict) or not updates.version(pack.get("version")):
        raise ValueError("Missing model version")
    files = pack["files"]
    if not isinstance(files, dict) or set(files) != FILES:
        raise ValueError("Incomplete model pack")
    for item in files.values():
        if (type(item["size"]) is not int or not 0 < item["size"] <= MAX_SIZE
                or not re.fullmatch("[a-f0-9]{64}", item["sha256"])):
            raise ValueError("Invalid model pin")
    if hashlib.sha256(canonical(pack["version"], files)).hexdigest() != pack["digest"]:
        raise ValueError("Manifest digest mismatch")
    return pack


def manifest(release):
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name", "")
    if not tag.startswith("v") or not updates.version(tag[1:]):
        return None
    assets = {}
    for asset in release.get("assets", []):
        name = asset["name"]
        if name not in FILES and name != MANIFEST:
            continue
        if name in assets or asset.get("state") != "uploaded":
            return None
        pin = asset.get("digest") or ""
        if not pin.startswith("sha256:"):
            return None
        assets[name] = {"size": asset["size"], "sha256": pin[7:]}
    if MANIFEST not in assets:
        return None
    marker = assets.pop(MANIFEST)
    if marker["size"] != len(canonical(tag[1:], assets)):
        return None
    return checked({"version": tag[1:], "digest": marker["sha256"], "files": assets})


def state():
    path = cache() / "current.json"
    return json.loads(path.read_bytes()) if path.exists() else {}


def preference(value=None):
    path = updates.directory() / "model-policy.json"
    if value in ("always", "ask", "off"):
        path.parent.mkdir(parents=True, exist_ok=True)
        updates.save(path, value)
    try:
        saved = json.loads(path.read_bytes())
        if saved in ("always", "ask", "off"):
            return saved
    except (OSError, ValueError):
        pass
    return "ask"


def installed_sources():
    from heocr.models import bundled_dir
    from heocr_desktop.models import MODELS_DIR

    return {name: next(p for p in (MODELS_DIR / name, bundled_dir() / name) if p.is_file())
            for name in FILES}


def snapshot(pack):
    return cache() / checked(pack)["digest"]


def matches(path, item):
    return (not path.is_symlink() and path.is_file() and path.stat().st_size == item["size"]
            and digest(path) == item["sha256"])


def validate(pack):
    folder = snapshot(pack)
    if folder.is_symlink() or not all(matches(folder / n, item) for n, item in pack["files"].items()):
        raise ValueError("Incomplete model snapshot")
    return folder


def plan(pack):
    saved = state()
    folders = []
    for key in ("active", "previous"):
        candidate = saved.get(key)
        if candidate:
            path = snapshot(candidate)
            if not path.is_symlink():
                folders.append(path)
    sources = {}
    for name, bundled in installed_sources().items():
        options = [folder / name for folder in folders] + [bundled]
        sources[name] = next((path for path in options if matches(path, pack["files"][name])), None)
    return sources


def offer(release, current):
    if not updates.enabled() or preference() == "off":
        return None
    pack = manifest(release)
    if not pack or not updates.version(current):
        return None
    if updates.version(pack["version"]) <= max(updates.version(current), updates.version(state().get("seen"))):
        return None
    sources = plan(pack)
    size = sum(pack["files"][n]["size"] for n, p in sources.items() if p is None)
    # A newer pack can revert a file to a locally available version with no transfer.
    active = state().get("active")
    changed = (active and updates.version(active.get("version")) > updates.version(current)
               and active.get("files") != pack["files"])
    return (pack, size) if size or changed else None


def download(number, name, size, target):
    if name not in FILES or not updates.version(number):
        raise ValueError("Unknown model")
    updates.download_asset(number, name, size, target)


def install(pack):
    with updates.exclusive("models.lock"):
        checked(pack)
        old = state()
        if (not updates.enabled() or preference() == "off"
                or updates.version(pack["version"]) <= updates.version(old.get("seen"))):
            return False
        dest = snapshot(pack)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=cache()) as temp:
                staging = Path(temp) / "pack"
                staging.mkdir()
                for name, source in plan(pack).items():
                    item = pack["files"][name]
                    if source:
                        shutil.copyfile(source, staging / name)
                    else:
                        if not updates.enabled() or preference() == "off":
                            return False
                        download(pack["version"], name, item["size"], staging / name)
                    if not matches(staging / name, item):
                        raise ValueError("Model digest mismatch")
                os.replace(staging, dest)
        validate(pack)
        if not updates.enabled() or preference() == "off":
            return False
        updates.save(cache() / "current.json",
                     {"seen": pack["version"], "active": pack, "previous": old.get("active")})
        return True


def rollback():
    with updates.exclusive("models.lock"):
        old = state()
        if not old.get("active"):
            return False
        previous = old.get("previous")
        if previous:
            validate(previous)
        # Keep the high-water mark so "always" cannot reinstall a rejected release.
        updates.save(cache() / "current.json", {"active": previous, "seen": old["seen"]})
        return True


def activate(current):
    """Bind the whole validated pack once, before a document can enter the pipeline."""
    global _ACTIVE
    from heocr import models as registry

    try:
        saved = state()
    except (OSError, ValueError):
        return
    if not isinstance(saved, dict):
        return
    for pack in (saved.get("active"), saved.get("previous")):
        try:
            if not pack or updates.version(checked(pack)["version"]) <= updates.version(current):
                continue
            path = validate(pack)
            replacements = {}
            for name, item in pack["files"].items():
                model = (getattr(registry, READERS[name]) if name in READERS
                         else registry.MODELS[Path(name).stem])
                if model.name + model.suffix != name:
                    raise ValueError("Incompatible model")
                replacements[name] = dataclasses.replace(
                    model, sha256=item["sha256"], size=item["size"], bundled=False)
            lines = {key: (replacements.get(m.name + m.suffix, m), cutoff)
                     for key, (m, cutoff) in registry.LINE_READERS.items()}
        except (ValueError, OSError, KeyError, AttributeError, TypeError):
            continue
        registry.MODELS.update({Path(k).stem: replacements[k] for k in PRINT})
        registry.LINE_READERS.update(lines)
        for name, attr in READERS.items():
            setattr(registry, attr, replacements[name])
        _ACTIVE = path
        os.environ["HEOCR_MODELS"] = str(path)
        return


def active_path():
    return _ACTIVE


def can_rollback():
    try:
        return bool(state().get("active"))
    except (OSError, AttributeError, ValueError):
        return False
