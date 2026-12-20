#!/usr/bin/env python3
"""Stage the pinned iOS dependencies and source packages before Briefcase create or update."""

import argparse
import csv
import hashlib
import io
import json
import shutil
import tarfile
from base64 import urlsafe_b64encode
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from assemble_resources import MOBILE_RESOURCES, PINS, ROOT, check_heocr_pins, heocr_models, heocr_wheel, model, sha256
from build_ios_handwriting import build as build_handwriting_runtime
from build_ios_photo_runtime import build as build_photo_runtime
from prepare_android_heocr import stage as stage_heocr, stage_handwriting_model, stage_photo_models, stage_segmenter_model, stage_tables_model

SOURCES = ROOT / "build/ios-sources"
WHEELS = ROOT / "build/ios-wheels"
FRAMEWORKS = ROOT / "build/ios-frameworks"
INPUTS = ROOT / "build/ios-native/sources"
PDFIUM_BUILD = 8152
PDFIUM_ARCHIVES = {
    "iphoneos": ("device", "720108deb507122b46ffc9478436790318a07fbeeb835275f140d99069ea2845"),
    "iphonesimulator": ("simulator", "4d5d0dfdf7465a249831c7c64ad40ea6c8d1fdad748b6db5ee581e18ebbf4884"),
}
NUMPY = {
    "iphoneos": "9fd06cac5ce4ba16decd52c189b5046cb727a36a9a1e50dbd3cc38c512cac1a3",
    "iphonesimulator": "ccd6094209e59b21a432e5815a790289abbbe7f4249f28895adceba2d01f037b",
}
PDF_BINDINGS = {
    "url": "https://files.pythonhosted.org/packages/e7/bb/bf88a781a53c905022b25b2d1fb742c908f86b8076403471f626cc41a508/pypdfium2-5.15.2-py3-none-macosx_13_0_arm64.whl",
    "sha256": "e71fe832e94421ac3c28d6a6ed4a9e61f22417089652d339f391c4ffc2a44c35",
}


def pinned(url, digest):
    """Reuse the hash-checking cache used by the app's other native dependencies."""
    name = url.rsplit("/", 1)[-1]
    staged = INPUTS / name
    if staged.is_file() and sha256(staged) == digest:
        return staged
    return model(name, {"url": url, "sha256": digest})


def stage_numpy():
    for sdk, digest in NUMPY.items():
        filename = f"numpy-2.5.2.post1-cp313-cp313-ios_17_0_arm64_{sdk}.whl"
        url = f"https://pypi.anaconda.org/beeware/simple/numpy/2.5.2.post1/{filename}"
        shutil.copyfile(pinned(url, digest), WHEELS / filename)


def stage_pdfium():
    for sdk, (target, digest) in PDFIUM_ARCHIVES.items():
        url = (f"https://github.com/bblanchon/pdfium-binaries/releases/download/chromium/{PDFIUM_BUILD}/"
               f"pdfium-ios-{target}-arm64.tgz")
        with tarfile.open(pinned(url, digest)) as archive:
            # Only embed the App Store-compatible framework, plus upstream notices.
            for member in archive.getmembers():
                if member.name.startswith("lib/pdfium.framework/"):
                    member.name = member.name.removeprefix("lib/")
                    archive.extract(member, FRAMEWORKS / sdk, filter="data")
                elif member.isfile() and (member.name == "LICENSE" or member.name.startswith("licenses/")):
                    target = FRAMEWORKS / "licenses" / "PDFium" / Path(member.name).name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.extractfile(member) as source, target.open("wb") as output:
                        shutil.copyfileobj(source, output)

    # Retain the released Python bindings. The original wheel embeds a macOS
    # dylib; the iOS build loads the separately embedded matching-major PDFium
    # framework instead. Briefcase places app_packages directly inside the app.
    url = PDF_BINDINGS["url"]
    wheel = pinned(url, PDF_BINDINGS["sha256"])
    dist = "pypdfium2-5.15.2.dist-info"
    records = io.StringIO(newline="")
    record = csv.writer(records, lineterminator="\n")
    with ZipFile(wheel) as old, ZipFile(WHEELS / "pypdfium2-5.15.2-py3-none-any.whl", "w", ZIP_DEFLATED) as new:
        for entry in old.infolist():
            name = entry.filename
            if name in (f"{dist}/RECORD", "pypdfium2_raw/libpdfium.dylib"):
                continue
            data = old.read(name)
            if name == "pypdfium2_raw/bindings.py":
                local_path = b"./{prefix}{name}.{suffix}"
                if data.count(local_path) != 2:
                    raise ValueError("Review the pinned PDFium loader's framework path")
                data = data.replace(local_path, b"../../Frameworks/pdfium.framework/pdfium")
            elif name == "pypdfium2_raw/version.json":
                info = json.loads(data)
                if (info["major"], info["build"]) != (159, 8149):
                    raise ValueError("Review the pinned PDFium bindings against the iOS framework")
                data = json.dumps({**info, "build": PDFIUM_BUILD, "origin": "bblanchon-ios"}).encode()
            elif name == f"{dist}/WHEEL":
                data = data.replace(b"Root-Is-Purelib: false", b"Root-Is-Purelib: true")
                data = data.replace(b"py3-none-macosx_13_0_arm64", b"py3-none-any")
            new.writestr(name, data)
            digest = urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
            record.writerow((name, f"sha256:{digest}", len(data)))
        record.writerow((f"{dist}/RECORD", "", ""))
        new.writestr(f"{dist}/RECORD", records.getvalue())


def cached_model(filename, pin, old_path):
    if old_path.is_file() and sha256(old_path) == pin["sha256"]:
        return old_path
    return model(filename, pin)


def stage_resources(resources, wheel, *, bundled_models):
    tessdata = resources / "tessdata"
    configs = tessdata / "configs"
    licenses = resources / "licenses"
    configs.mkdir(parents=True)
    licenses.mkdir()
    for name, pin in PINS["tessdata"]["files"].items():
        shutil.copyfile(cached_model(name, pin, MOBILE_RESOURCES / "tessdata" / name), tessdata / name)
    # The stock CLI's TSV config is also the verified installation marker in heocr.
    source = FRAMEWORKS / "tsv"
    if not source.is_file():
        source = MOBILE_RESOURCES / "tessdata/configs/tsv"
    shutil.copyfile(source, configs / "tsv")
    if bundled_models:
        # The smoke only needs the pinned modern model from the official wheel.
        with ZipFile(wheel) as archive:
            for part in ("notice", "license"):
                name = f"{part.upper()}.heocr_modern_measured"
                (licenses / f"heocr-model-modern-{part.upper()}.txt").write_bytes(
                    archive.read(f"heocr/models_data/{name}"))
    elif (MOBILE_RESOURCES / "models/models.json").is_file():
        # Reuse an earlier Android assembly only after checking every pin.
        models = resources / "models"
        models.mkdir()
        pins = PINS["heocr_models"]["files"]
        refs = PINS["desktop_heocr_model_refs"]
        table = check_heocr_pins(wheel, {mode: {**pin, **refs[mode]} for mode, pin in pins.items()})
        for mode, pin in pins.items():
            pin = {**pin, **refs[mode]}
            name = f"{pin['heocr_name']}.traineddata"
            # A model heocr's wheel holds (all four since 0.4.14) is not copied a second time (assemble_resources).
            if not table[pin["heocr_name"]].bundled:
                shutil.copyfile(cached_model(pin["file"], pin, MOBILE_RESOURCES / "models" / name), models / name)
            for part in ("notice", "license"):
                entry = f"heocr-model-{mode}-{part.upper()}.txt"
                source = cached_model(f"{mode}-{part.upper()}", pin[part], MOBILE_RESOURCES / "licenses" / entry)
                shutil.copyfile(source, licenses / entry)
    else:
        heocr_models(resources, include_line_readers=False, wheel=wheel)

    shutil.copytree(FRAMEWORKS / "licenses", licenses, dirs_exist_ok=True)
    for font in (ROOT / "third_party/fonts").glob("OFL-*.txt"):
        shutil.copyfile(font, licenses / font.name)
    (resources / "BUILD_INFO.json").write_text(
        json.dumps({"tesseract_builds": [{"tesseract": PINS["tesseract"]["version"]}]}), encoding="utf-8")
    shutil.copyfile(ROOT / "THIRD_PARTY_LICENSES.md", resources / "THIRD_PARTY_LICENSES.md")
    (resources / "sample").mkdir()
    shutil.copyfile(ROOT / "tests/fixtures/garden-scan.png", resources / "sample/sample.png")


def stage_brand():
    from PIL import Image

    assets = ROOT / "build/ios-assets"
    assets.mkdir(parents=True, exist_ok=True)
    with Image.open(ROOT / "icons/heocr-512.png") as source:
        for size in (20, 29, 40, 58, 60, 76, 80, 87, 120, 152, 167, 180, 1024):
            icon = source.convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
            background = Image.new("RGB", (size, size), "white")
            background.paste(icon, mask=icon.getchannel("A"))
            background.save(assets / f"heocr-{size}.png")
    with Image.open(ROOT / "design/android/splash/briefcase/heocr-square-1280.png") as source:
        for size in (640, 1280, 1920):
            source.resize((size, size), Image.Resampling.LANCZOS).save(assets / f"heocr-{size}.png")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundled-models", action="store_true",
                        help="Use the public release wheel's modern model for the CI smoke")
    args = parser.parse_args()
    WHEELS.mkdir(parents=True, exist_ok=True)
    wheel = heocr_wheel(mobile=True)
    stage_heocr(WHEELS, source=wheel)
    stage_numpy()
    stage_pdfium()
    for package in ("heocr_desktop", "heocr_mobile"):
        target = SOURCES / package
        if target.is_dir():
            shutil.rmtree(target)
        shutil.copytree(ROOT / "src" / package, target, ignore=shutil.ignore_patterns("resources", "__pycache__"))
    resources = SOURCES / "heocr_mobile/resources"
    build_handwriting_runtime()
    stage_resources(resources, wheel, bundled_models=args.bundled_models)
    stage_handwriting_model(resources, prefix="ios")
    stage_tables_model(resources)
    stage_segmenter_model(resources)
    stage_photo_models(wheel, resources / "models/photo")
    shutil.copyfile(ROOT / "third_party/android/ncnn-LICENSE.txt", resources / "licenses/ncnn-LICENSE.txt")
    build_photo_runtime()
    stage_brand()
    tests = ROOT / "build/ios-tests/tests"
    shutil.copytree(ROOT / "ios/tests", tests, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
    (tests / "fixtures").mkdir(exist_ok=True)
    for name in ("garden.pdf", "garden-scan.pdf", "garden-photo.jpg", "garden-photo-head.jpg", "garden-photo-side.jpg"):
        shutil.copyfile(ROOT / "tests/fixtures" / name, tests / "fixtures" / name)


if __name__ == "__main__":
    main()
