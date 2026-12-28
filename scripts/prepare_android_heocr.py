#!/usr/bin/env python3
"""Stage the pinned HeOCR wheel for Briefcase's Android build."""

import csv
import hashlib
import io
import json
import platform
import re
import shutil
import subprocess
import tempfile
import zipfile
from base64 import urlsafe_b64encode
from pathlib import Path

from assemble_resources import JNILIBS, MOBILE_RESOURCES, PINS, ROOT, heocr_wheel, model, sha256

PHOTO_RUNTIME = json.loads((ROOT / "android/photo-runtime-pins.json").read_text("utf-8"))
PHOTO_MODELS = PHOTO_RUNTIME["models"]
TABLE_DETECTOR = "heocr/models_data/scan_tables.onnx"
HANDWRITING_FILES = ("reader.ort", "priors.json.gz", "pins.json")
# The phones carry the priors their own reader was tested with, and heocr's reader is left out: its priors go too.
DESKTOP_PRIORS = "heocr/models_data/heocr_lines_handwriting.priors.json.gz"
TABLE_FILES = ("scan_tables.ort", "table_reader.ort", "pins.json")


def mobile_metadata(metadata: bytes) -> bytes:
    """Remove only the reviewed native desktop requirements from the phone wheel."""
    # The phones run the INT8 line reader through their native bridge. The full
    # page reader and its ZXing check are desktop-only. Keep extras and the
    # description intact, including lines that look like dependency headers.
    lines = metadata.splitlines(keepends=True)
    end = next((i for i, line in enumerate(lines) if line in (b"\n", b"\r\n")), len(lines))
    headers = lines[:end]
    for package in (b"onnxruntime", b"zxing-cpp"):
        requirement = re.compile(rb"Requires-Dist: " + re.escape(package) + rb"(?=[\s<>=!~(]|$)")
        required = [line for line in headers if requirement.match(line) and b";" not in line]
        if not required and package == b"zxing-cpp":  # 0.4.15
            continue
        if len(required) != 1:
            raise ValueError(f"Review the mobile wheel recipe: {package.decode()} requirement changed")
        if package == b"zxing-cpp" and required[0].rstrip() != b"Requires-Dist: zxing-cpp<3,>=2.3":
            raise ValueError("Review the mobile wheel recipe: zxing-cpp requirement changed")
        headers.remove(required[0])
    return b"".join(headers + lines[end:])


def stage(output=ROOT / "build" / "android-wheels", *, source=None) -> None:
    source = source or heocr_wheel(mobile=True)
    destination = output / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    pin = PINS["heocr_models"]["files"]["modern"]
    model_path = f"heocr/models_data/{pin['heocr_name']}.traineddata"
    dist_info = source.name.removesuffix("-py3-none-any.whl") + ".dist-info"
    metadata_path = f"{dist_info}/METADATA"
    record_path = f"{dist_info}/RECORD"

    with zipfile.ZipFile(source) as original:
        if hashlib.sha256(original.read(model_path)).hexdigest() != pin["sha256"]:
            raise ValueError("HeOCR wheel contains the wrong modern Hebrew model")
        for name, expected in PHOTO_MODELS.items():
            if hashlib.sha256(original.read(f"heocr/models_data/{name}.onnx")).hexdigest() != expected["sha256"]:
                raise ValueError(f"HeOCR wheel contains the wrong {name}")
        metadata = mobile_metadata(original.read(metadata_path))
        # Both apps run the detector and classifier using ncnn, and the scan-table detector from an ORT copy
        # pinned to the wheel's file (heocr checks that file before using the detector). Keep the released
        # code and notices, and rewrite RECORD for the mobile wheel.
        records = io.StringIO(newline="")
        record = csv.writer(records, lineterminator="\n")
        temporary = destination.with_suffix(".tmp")
        with zipfile.ZipFile(temporary, "w") as android:
            for member in original.infolist():
                name = member.filename
                if name in (record_path, DESKTOP_PRIORS):
                    continue
                if (name.startswith("heocr/models_data/") and name.endswith(".onnx")
                        and name.rsplit("/", 1)[-1].removesuffix(".onnx") not in PHOTO_MODELS
                        and name != TABLE_DETECTOR):
                    continue
                data = metadata if name == metadata_path else original.read(member)
                android.writestr(member, data)
                digest = urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
                record.writerow((name, f"sha256={digest}", len(data)))
            record.writerow((record_path, "", ""))
            android.writestr(original.getinfo(record_path), records.getvalue())
        temporary.replace(destination)
    print(f"{destination.name} ({destination.stat().st_size} bytes): {sha256(destination)}")


def archive_member(archive, suffix):
    with zipfile.ZipFile(archive) as zipped:
        name, = (name for name in zipped.namelist() if name.endswith(suffix))
        return zipped.read(name)


def stage_photo_runtime(wheel):
    runtime = PHOTO_RUNTIME["ncnn"]
    archive = model(runtime["file"], runtime)
    library = JNILIBS / "arm64-v8a" / "libncnn.so"
    library.parent.mkdir(parents=True, exist_ok=True)
    library.write_bytes(archive_member(archive, "/arm64-v8a/lib/libncnn.so"))

    stage_photo_models(wheel, MOBILE_RESOURCES / "models/photo")


def stage_photo_models(wheel, target):
    converter = PHOTO_RUNTIME["pnnx"][f"{platform.system()}-{platform.machine()}"]
    archive = model(converter["file"], converter)
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="photo-models-") as scratch, zipfile.ZipFile(wheel) as original:
        work = Path(scratch)
        pnnx = work / "pnnx"
        pnnx.write_bytes(archive_member(archive, "/pnnx"))
        pnnx.chmod(0o755)
        for name, pin in PHOTO_MODELS.items():
            source = work / f"{name}.onnx"
            source.write_bytes(original.read(f"heocr/models_data/{source.name}"))
            shape, alternate = pin["input_shapes"]
            subprocess.run(
                [str(pnnx), source.name, f"inputshape={shape}", f"inputshape2={alternate}", "fp16=0"],
                cwd=work, check=True,
            )
            converted = name.replace("-", "_")
            for extension in ("bin", "param"):
                shutil.copyfile(work / f"{converted}.ncnn.{extension}", target / f"{name}.{extension}")


def stage_handwriting_model(resources, *, prefix):
    """Stage the platform's ORT graph and its decoder priors, and check their hashes."""
    target = resources / "models/handwriting"
    source = ROOT / prefix / "handwriting"
    pins = json.loads((source / "pins.json").read_text("utf-8"))
    if sha256(source / "reader.ort") != pins["model_sha256"]:
        raise ValueError(f"{prefix} handwriting model differs from its pin")
    if sha256(source / "priors.json.gz") != pins["priors_sha256"]:
        raise ValueError(f"{prefix} handwriting priors differ from their pin")
    target.mkdir(parents=True, exist_ok=True)
    for name in HANDWRITING_FILES:
        shutil.copyfile(source / name, target / name)
    licences = resources / "licenses"
    licences.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "android/handwriting/LICENSE", licences / f"{prefix}-handwriting-LICENSE.txt")
    shutil.copyfile(source / "NOTICE", licences / f"{prefix}-handwriting-NOTICE.txt")


def stage_tables_model(resources):
    """Stage the phones' ORT copies of the scan-table detector and the table cell reader; check their hashes."""
    source = ROOT / "android" / "tables"
    pins = json.loads((source / "pins.json").read_text("utf-8"))
    if sha256(source / "scan_tables.ort") != pins["model_sha256"]:
        raise ValueError("Scan-table detector graph differs from its pin")
    if sha256(source / "table_reader.ort") != pins["table_reader"]["model_sha256"]:
        raise ValueError("Table cell reader graph differs from its pin")
    target = resources / "models/tables"
    target.mkdir(parents=True, exist_ok=True)
    for name in TABLE_FILES:
        shutil.copyfile(source / name, target / name)
    licences = resources / "licenses"
    licences.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / "NOTICE", licences / "scan-tables-NOTICE.txt")
    for part in ("LICENSE", "NOTICE", "CREDITS"):
        shutil.copyfile(source / f"table_reader-{part}.txt", licences / f"table-reader-{part}.txt")


def stage_segmenter_model(resources):
    """Stage the phones' ORT copy of the handwriting page segmenter (shared by both phones); check its hash."""
    source = ROOT / "android" / "segmenter"
    pins = json.loads((source / "pins.json").read_text("utf-8"))
    if sha256(source / "segmenter.ort") != pins["model_sha256"]:
        raise ValueError("Page segmenter graph differs from its pin")
    target = resources / "models/segmenter"
    target.mkdir(parents=True, exist_ok=True)
    for name in ("segmenter.ort", "pins.json"):
        shutil.copyfile(source / name, target / name)
    licences = resources / "licenses"
    licences.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / "NOTICE", licences / "page-segmenter-NOTICE.txt")


def stage_handwriting():
    """Bundle the pinned ORT weights only when the reduced Android runtime was built."""
    jni = JNILIBS / "arm64-v8a"
    target = MOBILE_RESOURCES / "models" / "handwriting"
    libraries = [jni / name for name in ("libonnxruntime.so", "libheocr_handwriting.so")]
    if not any(path.is_file() for path in libraries):
        for name in HANDWRITING_FILES:
            (target / name).unlink(missing_ok=True)
        for name in TABLE_FILES:
            (MOBILE_RESOURCES / "models" / "tables" / name).unlink(missing_ok=True)
        for name in ("segmenter.ort", "pins.json"):
            (MOBILE_RESOURCES / "models" / "segmenter" / name).unlink(missing_ok=True)
        return
    if not all(path.is_file() for path in libraries):
        raise ValueError("Build both Android handwriting libraries before staging the reader")
    stage_handwriting_model(MOBILE_RESOURCES, prefix="android")
    stage_tables_model(MOBILE_RESOURCES)
    stage_segmenter_model(MOBILE_RESOURCES)
    licences = MOBILE_RESOURCES / "licenses"
    notices = ROOT / "build" / "ort-min" / "page" / "notices"
    for name in ("onnxruntime-LICENSE.txt", "onnxruntime-ThirdPartyNotices.txt"):
        shutil.copyfile(notices / name, licences / name)


if __name__ == "__main__":
    wheel = heocr_wheel(mobile=True)
    stage(source=wheel)
    stage_photo_runtime(wheel)
    stage_handwriting()
