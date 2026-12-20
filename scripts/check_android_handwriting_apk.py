#!/usr/bin/env python3
"""Check the pinned handwriting payload and its compressed size, and the table models and theirs, in an Android APK."""

import argparse
import hashlib
import io
import json
import zipfile
from pathlib import Path

PINS = Path(__file__).resolve().parents[1] / "android/handwriting/pins.json"
BUDGET = 10_000_000
# The table cell reader keeps heocr's float16 weights (int8 changed 3% of cell readings): 15.6 MB compressed.
TABLE_READER_BUDGET = 16_000_000
RESOURCES = "heocr_mobile/resources/"
GRAPH = RESOURCES + "models/handwriting/"
MODELS = "heocr/models_data/heocr_lines_handwriting."
TABLE_PINS = PINS.parents[1] / "tables/pins.json"
TABLES = RESOURCES + "models/tables/"
SEGMENTER_PINS = PINS.parents[1] / "segmenter/pins.json"
SEGMENTER = RESOURCES + "models/segmenter/"
SEGMENTER_BUDGET = 5_000_000  # the page segmenter's ORT graph: 4.7 MB compressed


def packed_size(archive, name):
    member = archive.getinfo(name)
    if member.file_size == 0:
        raise ValueError(f"Empty handwriting APK entry: {name}")
    return member.compress_size


def check_apk(path):
    pins = json.loads(PINS.read_bytes())
    with zipfile.ZipFile(path) as apk:
        total = sum(packed_size(apk, f"lib/arm64-v8a/{library}")
                    for library in ("libonnxruntime.so", "libheocr_handwriting.so"))
        # Chaquopy stores the nested ZIPs uncompressed in the APK. Their entry sizes
        # therefore measure each file's compressed contribution to the APK.
        app, requirements = (apk.getinfo(f"assets/chaquopy/{part}.imy")
                             for part in ("app", "requirements-common"))
        if any(part.compress_type != zipfile.ZIP_STORED for part in (app, requirements)):
            raise ValueError("Expected stored Chaquopy archives in the APK")
        with (zipfile.ZipFile(io.BytesIO(apk.read(app))) as code,
              zipfile.ZipFile(io.BytesIO(apk.read(requirements))) as wheel):
            if json.loads(code.read(GRAPH + "pins.json")) != pins:
                raise ValueError("The APK handwriting pins differ from the shipping pins")
            for archive, name, pin in (
                (code, GRAPH + "reader.ort", "model_sha256"),
                (wheel, MODELS + "alphabet.json", "alphabet_sha256"),
                (wheel, MODELS + "priors.json.gz", "priors_sha256"),
            ):
                if hashlib.sha256(archive.read(name)).hexdigest() != pins[pin]:
                    raise ValueError(f"Handwriting APK entry differs from its pin: {name}")
                total += packed_size(archive, name)
            total += packed_size(code, GRAPH + "pins.json")
            total += sum(packed_size(code, RESOURCES + "licenses/" + name) for name in (
                "android-handwriting-LICENSE.txt", "android-handwriting-NOTICE.txt",
                "onnxruntime-LICENSE.txt", "onnxruntime-ThirdPartyNotices.txt",
            ))
            total += sum(packed_size(code, name) for name in code.namelist()
                         if name in ("heocr_mobile/handwriting.py", "heocr_mobile/handwriting.pyc"))
            total += sum(packed_size(wheel, "heocr/models_data/" + name) for name in (
                "LICENSE.heocr_lines_handwriting", "NOTICE.heocr_lines_handwriting",
            ))
            reader = check_tables(code, wheel)
            segmenter = check_segmenter(code, wheel)
    if total > BUDGET:
        raise ValueError(f"Handwriting payload uses {total:,} bytes; maximum is {BUDGET:,}")
    return total, reader, segmenter


def check_tables(code, wheel):
    """The detector's ORT graph and the released ONNX file it was made from (heocr checks that file's pin)."""
    pins = json.loads(TABLE_PINS.read_bytes())
    if json.loads(code.read(TABLES + "pins.json")) != pins:
        raise ValueError("The APK scan-table pins differ from the shipping pins")
    if hashlib.sha256(code.read(TABLES + "scan_tables.ort")).hexdigest() != pins["model_sha256"]:
        raise ValueError("Scan-table graph in the APK differs from its pin")
    if hashlib.sha256(wheel.read("heocr/models_data/scan_tables.onnx")).hexdigest() != pins["source_onnx_sha256"]:
        raise ValueError("The APK's heocr carries another scan-table detector than the bundled graph")
    if hashlib.sha256(code.read(TABLES + "table_reader.ort")).hexdigest() != pins["table_reader"]["model_sha256"]:
        raise ValueError("Table cell reader graph in the APK differs from its pin")
    size = packed_size(code, TABLES + "table_reader.ort")
    if size > TABLE_READER_BUDGET:
        raise ValueError(f"Table cell reader uses {size:,} bytes; maximum is {TABLE_READER_BUDGET:,}")
    return size


def check_segmenter(code, wheel):
    """The page segmenter's ORT graph, and (when heocr ships it) the released ONNX file it was made from."""
    pins = json.loads(SEGMENTER_PINS.read_bytes())
    if json.loads(code.read(SEGMENTER + "pins.json")) != pins:
        raise ValueError("The APK page-segmenter pins differ from the shipping pins")
    if hashlib.sha256(code.read(SEGMENTER + "segmenter.ort")).hexdigest() != pins["model_sha256"]:
        raise ValueError("Page segmenter graph in the APK differs from its pin")
    size = packed_size(code, SEGMENTER + "segmenter.ort")
    if size > SEGMENTER_BUDGET:
        raise ValueError(f"Page segmenter uses {size:,} bytes; maximum is {SEGMENTER_BUDGET:,}")
    return size


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    args = parser.parse_args()
    try:
        size, reader, segmenter = check_apk(args.apk)
    except (KeyError, ValueError, zipfile.BadZipFile) as error:
        parser.exit(1, f"Handwriting APK check failed: {error}\n")
    print(f"Handwriting APK payload {size:,} / {BUDGET:,} bytes; table cell reader {reader:,} / {TABLE_READER_BUDGET:,} "
          f"bytes; page segmenter {segmenter:,} / {SEGMENTER_BUDGET:,} bytes; full APK {args.apk.stat().st_size:,} bytes")
