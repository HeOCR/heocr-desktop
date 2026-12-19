#!/usr/bin/env python3
"""Put the built Tesseract and its models into ``src/heocr_desktop/resources`` before Briefcase.

    # macOS: both architectures become one universal binary
    python scripts/assemble_resources.py build/tess/macos-arm64 build/tess/macos-x86_64
    # Windows
    python scripts/assemble_resources.py build/tess/windows-x64
    # Android: models into src/heocr_mobile/resources, Tesseract into build/android/jniLibs
    python scripts/assemble_resources.py --android build/tess/android-arm64

It also fetches the two models (``heb`` from tessdata_best 4.1.0, ``eng`` from tessdata_fast
4.1.0) and checks their sha256 against ``tesseract/pins.json``. The resources folder is generated,
never committed.

``--models`` also bundles HeOCR's four released models (``heocr_models`` in the pins: Hugging Face
files at pinned revisions, each with its NOTICE and LICENSE, every file checked by sha256) into
``resources/models``, which turns on the app's model menu (docs/plan-models.md).

On Android an app may run executables only from its native-library folder, so ``--android``
puts Tesseract at ``build/android/jniLibs/arm64-v8a/libtesseract_exec.so``; the Android build
copies that folder into the Gradle project.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESOURCES = ROOT / "src" / "heocr_desktop" / "resources"
MOBILE_RESOURCES = ROOT / "src" / "heocr_mobile" / "resources"
JNILIBS = ROOT / "build" / "android" / "jniLibs"
PINS = json.loads((ROOT / "tesseract" / "pins.json").read_text("utf-8"))
CACHE = ROOT / "build" / "tessdata-cache"

CROSCORE = {
    "url": "https://commondatastorage.googleapis.com/chromeos-localmirror/distfiles/croscorefonts-1.31.0.tar.bz2",
    "sha256": "672c3487883ec1ef83d9254240d4327b014212abc823d06d15816095867315e1",
}
ARIMO_SHA256 = "a5cb71302ce735698dfc756943c5bbcfbcc734e117ad452ccb3cb036e07dbd36"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def model(name: str, pin: dict) -> Path:
    cached = CACHE / name
    if not cached.is_file() or sha256(cached) != pin["sha256"]:
        CACHE.mkdir(parents=True, exist_ok=True)
        print("fetch", pin["url"], flush=True)
        with urllib.request.urlopen(pin["url"], timeout=120) as response:  # noqa: S310 - pinned https
            cached.write_bytes(response.read())
    if sha256(cached) != pin["sha256"]:
        sys.exit(f"sha256 mismatch for {name}")
    return cached


def published_heocr_wheel(pin):
    """Require the pinned public source tag and resolve the exact release wheel."""
    import urllib.error

    tag = f"refs/tags/v{pin['version']}"
    peeled = f"{tag}^{{}}"
    listing = subprocess.run(
        ["git", "ls-remote", "https://github.com/HeOCR/heocr.git", tag, peeled],
        check=True, capture_output=True, text=True, timeout=30,
    )
    refs = {}
    for line in listing.stdout.splitlines():
        commit, ref = line.split("\t")
        refs[ref] = commit
    if tag not in refs:
        sys.exit(f"HeOCR v{pin['version']} has no public release tag")
    if refs.get(peeled, refs[tag]) != pin["commit"]:
        sys.exit(f"The public HeOCR v{pin['version']} tag does not match the pinned commit")
    name = f"heocr-{pin['version']}-py3-none-any.whl"
    endpoint = f"https://pypi.org/pypi/heocr/{pin['version']}/json"
    try:
        with urllib.request.urlopen(endpoint, timeout=20) as response:  # noqa: S310 - PyPI HTTPS
            files = json.load(response)["urls"]
    except urllib.error.HTTPError as error:
        if error.code == 404:
            sys.exit(f"HeOCR {pin['version']} is not published on PyPI")
        raise
    for file in files:
        if file["filename"] == name and file["digests"]["sha256"] == pin["sha256"]:
            return {"url": file["url"], "sha256": pin["sha256"]}
    sys.exit(f"The published {name} does not match the staged candidate")


COMPANION_REQUIREMENT = re.compile(rb"^Requires-Dist: (heocr-models-[a-z]+)==([0-9][0-9a-z.]*)\s*$")


def with_companions(wheel: Path) -> Path:
    """Read the app wheel when heocr requires companion packages at exact versions (``heocr-models-*``, pinned here in pins.json ``heocr_companions``). This puts each
    companion's files back into ``heocr/models_data/`` and drops those requirements, so the recipes below read every
    file from one wheel, as before, and a mobile build installs no companion (the desktop app installs heocr from PyPI,
    which brings them). heocr finds a file there too: it looks in its own package after the companion's. The original
    wheel is returned when it requires no companion (including heocr 0.4.15)."""
    import base64
    import csv
    import io

    with zipfile.ZipFile(wheel) as source:
        dist_info = wheel.name.removesuffix("-py3-none-any.whl") + ".dist-info"
        metadata = source.read(f"{dist_info}/METADATA").splitlines(keepends=True)
        required = {m.group(1).decode(): m.group(2).decode() for line in metadata if (m := COMPANION_REQUIREMENT.match(line))}
        if not required:
            return wheel
        pins = PINS.get("heocr_companions", {})
        for name, version in sorted(required.items()):
            if pins.get(name, {}).get("version") != version:
                sys.exit(f"heocr requires {name}=={version}; pins.json heocr_companions has {pins.get(name, {}).get('version')}")
        out = CACHE / "with-companions" / sha256(wheel)[:16] / wheel.name
        if out.is_file():
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        members = {}
        for info in source.infolist():
            if info.filename != f"{dist_info}/RECORD":
                members[info.filename] = source.read(info)
        members[f"{dist_info}/METADATA"] = b"".join(line for line in metadata if not COMPANION_REQUIREMENT.match(line))
        for name in sorted(required):
            package = name.replace("-", "_")
            companion = model(f"{package}-{required[name]}-py3-none-any.whl", pins[name])
            with zipfile.ZipFile(companion) as archive:
                for member in archive.namelist():
                    folder, _, filename = member.partition("/")
                    if folder != package or "/" in filename or filename in ("", "__init__.py"):
                        continue
                    target = "heocr/models_data/" + ("manifest." + package + ".json" if filename == "manifest.json" else filename)
                    body = archive.read(member)
                    if target in members and members[target] != body:
                        sys.exit(f"{name}'s {filename} differs from heocr's own copy")
                    members[target] = body
    records = io.StringIO(newline="")
    writer = csv.writer(records, lineterminator="\n")
    part = out.with_suffix(".part")
    with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as merged:
        for name, body in members.items():
            merged.writestr(name, body)
            digest = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b"=").decode("ascii")
            writer.writerow((name, f"sha256={digest}", len(body)))
        writer.writerow((f"{dist_info}/RECORD", "", ""))
        merged.writestr(f"{dist_info}/RECORD", records.getvalue())
    part.replace(out)
    return out


def heocr_wheel(*, mobile: bool = False) -> Path:
    """Resolve the hash-pinned HeOCR release wheel, with its companions' model files in it (``with_companions``)."""
    import re

    key = "heocr_mobile_wheel" if mobile else "heocr_wheel"
    pin = PINS[key]
    name = f"heocr-{pin['version']}-py3-none-any.whl"
    if mobile:
        return with_companions(model(name, published_heocr_wheel(pin)))
    project = (ROOT / "pyproject.toml").read_text("utf-8").split("[tool.briefcase.app.heocr_mobile]")[0]
    required = set(re.findall(r'"heocr==([^"]+)"', project))
    if required != {pin["version"]}:
        sys.exit(f"pyproject.toml requires heocr {sorted(required)}; pins.json {key} is {pin['version']}")
    wheel = ROOT / "build" / "wheels" / name if "commit" in pin else model(name, pin)
    if not wheel.is_file():
        sys.exit(f"{wheel} is missing: run scripts/prebuild_wheels.py first")
    if "sha256" in pin and sha256(wheel) != pin["sha256"]:
        sys.exit(f"{wheel.name} differs from the {key} hash")
    return with_companions(wheel)


def heocr_model_table(wheel: Path) -> dict:
    """Load the release pins without installing the engine in the build job."""
    import importlib.util

    CACHE.mkdir(parents=True, exist_ok=True)
    source = CACHE / f"heocr-models-{sha256(wheel)[:16]}.py"
    with zipfile.ZipFile(wheel) as archive:
        source.write_bytes(archive.read("heocr/models.py"))
    spec = importlib.util.spec_from_file_location("heocr_pinned_models", source)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up while the class is built
    spec.loader.exec_module(module)
    return {**module.MODELS, **module.other_files()}


def check_heocr_pins(wheel: Path, files: dict) -> dict:
    """The app's model pins must be heocr's own: heocr checks each file's sha256 when it loads it."""
    MODELS = heocr_model_table(wheel)
    for key, pin in files.items():
        released = MODELS.get(pin["heocr_name"])
        if released is None or released.sha256 != pin["sha256"] or released.hf_revision != pin["revision"]:
            sys.exit(f"pins.json heocr_models.{key} differs from heocr's {pin['heocr_name']}")
    return MODELS


def line_readers(folder: Path, licences: Path, wheel: Path, table: dict) -> None:
    with zipfile.ZipFile(wheel) as archive:
        for name, pin in PINS["heocr_line_readers"].items():
            released = table[name]
            expected = (pin["revision"], pin["sha256"], pin["size"], pin["url"], pin["bundled"], pin["licence"])
            actual = (released.hf_revision, released.sha256, released.size, released.url, released.bundled, released.licence)
            if actual != expected:
                sys.exit(f"pins.json heocr_line_readers.{name} differs from the heocr wheel")
            filename = f"{name}.onnx"
            if released.bundled:
                data = archive.read(f"heocr/models_data/{filename}")
                if len(data) != released.size or hashlib.sha256(data).hexdigest() != released.sha256:
                    sys.exit(f"Bundled reader {filename} differs from its pin")
            else:
                source = model(filename, pin)
                if source.stat().st_size != released.size:
                    sys.exit(f"Incorrect size for {filename}")
                shutil.copy2(source, folder / filename)
            for part in ("license", "notice", "credits"):
                if part not in pin:  # the handwriting reader has no separate credits file
                    continue
                attribution = pin[part]
                target = licences / f"{name}-{part.upper()}.txt"
                if "file" in attribution:
                    text = archive.read(f"heocr/models_data/{attribution['file']}")
                    if hashlib.sha256(text).hexdigest() != attribution["sha256"]:
                        sys.exit(f"Incorrect {part} for {name}")
                    target.write_bytes(text)
                else:
                    shutil.copy2(model(target.name, attribution), target)
            print(f"Line reader {name}: {released.size} bytes, SHA-256 verified")


def segmenters(folder: Path, table: dict) -> None:
    """The handwriting line segmenter (ONNX, 5 MB) kept out of heocr's wheel: bundled so handwriting pages read offline.
    heocr finds it in ``HEOCR_MODELS`` under the name ``heocr_seg_handwriting.onnx`` and checks its sha256 when it loads it."""
    for name, pin in PINS["heocr_segmenters"].items():
        released = table[name]
        if (released.hf_revision, released.sha256, released.size, released.url) != (pin["revision"], pin["sha256"], pin["size"], pin["url"]):
            sys.exit(f"pins.json heocr_segmenters.{name} differs from the heocr wheel")
        source = model(pin["file"], pin)
        if source.stat().st_size != released.size:
            sys.exit(f"Incorrect size for {pin['file']}")
        shutil.copy2(source, folder / pin["file"])
        print(f"Segmenter {name}: {released.size} bytes, SHA-256 verified")


def heocr_models(resources: Path, *, include_line_readers: bool = True, mobile: bool = False,
                 wheel: Path | None = None) -> None:
    """The four HeOCR models with their NOTICE and LICENSE, into ``resources/models`` and ``licenses``.

    Each file is saved under heocr's model name, so heocr finds it when the app sets ``HEOCR_MODELS``
    to that folder (``heocr_desktop.models``). A model heocr's own wheel holds (``bundled``) is not copied
    a second time: heocr looks in its package after that folder."""
    wheel = wheel or heocr_wheel(mobile=mobile)
    model_pins = PINS["heocr_models"]
    # The released desktop and Android wheels now use the same model revisions.
    refs = PINS["desktop_heocr_model_refs"]
    files = {key: {**pin, **refs[key]} for key, pin in model_pins["files"].items()}
    model_pins = {**model_pins, "files": files}
    table = check_heocr_pins(wheel, model_pins["files"])
    folder = resources / "models"
    folder.mkdir()
    for key, pin in model_pins["files"].items():
        if not table[pin["heocr_name"]].bundled:
            shutil.copy2(model(pin["file"], pin), folder / f"{pin['heocr_name']}.traineddata")
        for part in ("notice", "license"):
            text = model(f"{key}-{part.upper()}", pin[part])
            shutil.copy2(text, resources / "licenses" / f"heocr-model-{key}-{part.upper()}.txt")
    (folder / "models.json").write_text(json.dumps(model_pins, indent=2) + "\n", "utf-8")
    if include_line_readers:
        line_readers(folder, resources / "licenses", wheel, table)
        segmenters(folder, table)


def android_pdf_font(resources: Path) -> None:
    archive = model("croscorefonts-1.31.0.tar.bz2", CROSCORE)
    with tarfile.open(archive) as package:
        with package.extractfile("croscorefonts-1.31.0/Arimo-Regular.ttf") as font:
            data = font.read()
    if hashlib.sha256(data).hexdigest() != ARIMO_SHA256:
        sys.exit("Arimo font differs from the pinned ChromeOS font")
    folder = resources / "pdf-fonts"
    folder.mkdir()
    (folder / "Arimo-Regular.ttf").write_bytes(data)
    shutil.copy2(ROOT / "LICENSE", resources / "licenses" / "Arimo-LICENSE.txt")
    (resources / "licenses" / "Arimo-NOTICE.txt").write_text(
        "Arimo Regular, version 1.31. Copyright 2010-2014 Google Inc.\n"
        "Original unmodified font from ChromeOS Croscore Fonts. Apache License 2.0.\n"
        f"{CROSCORE['url']}\n", encoding="utf-8",
    )


def main(dirs: list[str]) -> None:
    android = "--android" in dirs
    with_models = "--models" in dirs
    builds = [Path(d).resolve() for d in dirs if d not in ("--android", "--models")]
    if not builds:
        sys.exit(__doc__)
    resources = MOBILE_RESOURCES if android else RESOURCES
    if resources.exists():
        shutil.rmtree(resources)
    resources.mkdir(parents=True)
    (resources / "tessdata").mkdir()
    windows = (builds[0] / "tesseract.exe").is_file()
    exe = "tesseract.exe" if windows else "tesseract"
    if android:
        abi = JNILIBS / "arm64-v8a"
        if JNILIBS.exists():
            shutil.rmtree(JNILIBS)
        abi.mkdir(parents=True)
        target = abi / "libtesseract_exec.so"
    else:
        (resources / "tesseract").mkdir()
        target = resources / "tesseract" / exe
    if len(builds) > 1:
        subprocess.run(["lipo", "-create", *[str(b / exe) for b in builds], "-output", str(target)], check=True)
        subprocess.run(["lipo", "-info", str(target)], check=True)
    else:
        shutil.copy2(builds[0] / exe, target)
    target.chmod(0o755)
    # The pinned heocr invokes Tesseract with the TSV output config. The other
    # CLI presets are for tools and output formats the app never invokes.
    configs = resources / "tessdata" / "configs"
    configs.mkdir()
    shutil.copy2(builds[0] / "configs" / "tsv", configs / "tsv")
    for name, pin in PINS["tessdata"]["files"].items():
        shutil.copy2(model(name, pin), resources / "tessdata" / name)
    shutil.copytree(builds[0] / "licenses", resources / "licenses")
    # Licence texts the bundled wheels do not carry themselves (third_party/<name>/). WebView2 is
    # Windows-only, and the NDK notice belongs only to Android.
    for folder in sorted((ROOT / "third_party").iterdir()):
        if folder.name in ({"webview2", "zxing-cpp"} if android else {"android"}):
            continue
        for text in sorted(folder.glob("*.txt")):
            shutil.copy2(text, resources / "licenses" / f"{folder.name}-{text.name}")
    info = [json.loads((b / "BUILD_INFO.json").read_text("utf-8")) for b in builds]
    not_shipped = sorted(PINS.get("heocr_line_readers_not_shipped", {}))  # the smoke test accepts heocr's fallback for these
    (resources / "BUILD_INFO.json").write_text(json.dumps({"tesseract_builds": info, "tessdata": PINS["tessdata"],
                                                           "heocr_line_readers_not_shipped": not_shipped}, indent=2) + "\n", "utf-8")
    if with_models:
        heocr_models(resources, include_line_readers=not android, mobile=android)
    shutil.copy2(ROOT / "THIRD_PARTY_LICENSES.md", resources / "THIRD_PARTY_LICENSES.md")
    if android:
        android_pdf_font(resources)
        # An invented sample page for the app's "Try a sample" button (the CI fixture, invented text).
        (resources / "sample").mkdir()
        shutil.copy2(ROOT / "tests" / "fixtures" / "garden-scan.png", resources / "sample" / "sample.png")
    print("resources ready:", sorted(str(p.relative_to(resources)) for p in resources.rglob("*") if p.is_file() and "configs" not in p.parts and "licenses" not in p.parts), "executable:", target)


if __name__ == "__main__":
    main(sys.argv[1:])
