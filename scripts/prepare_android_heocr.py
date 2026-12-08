#!/usr/bin/env python3
"""Stage the pinned HeOCR wheel for Briefcase's Tesseract-only Android build."""

import csv
import hashlib
import io
import zipfile
from base64 import urlsafe_b64encode

from assemble_resources import PINS, ROOT, heocr_wheel, sha256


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
        metadata = original.read(metadata_path).splitlines(keepends=True)
        dependencies = [
            line for line in metadata
            if line.startswith(b"Requires-Dist: onnxruntime") and b";" not in line
        ]
        if len(dependencies) != 1:
            raise ValueError("Review the Android wheel recipe: the ONNX requirement changed")
        metadata.remove(dependencies[0])
        # Retain the released Python code and notices. Android has no ONNX Runtime Python wheel.
        # Rewrite RECORD for the one changed metadata file and omit the unused ONNX weights.
        records = io.StringIO(newline="")
        record = csv.writer(records, lineterminator="\n")
        temporary = destination.with_suffix(".tmp")
        with zipfile.ZipFile(temporary, "w") as android:
            for member in original.infolist():
                name = member.filename
                if name == record_path or name.startswith("heocr/models_data/") and name.endswith(".onnx"):
                    continue
                data = b"".join(metadata) if name == metadata_path else original.read(member)
                android.writestr(member, data)
                digest = urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
                record.writerow((name, f"sha256={digest}", len(data)))
            record.writerow((record_path, "", ""))
            android.writestr(original.getinfo(record_path), records.getvalue())
        temporary.replace(destination)
    print(f"{destination.name} (Tesseract-only, {destination.stat().st_size} bytes): {sha256(destination)}")


if __name__ == "__main__":
    stage()
