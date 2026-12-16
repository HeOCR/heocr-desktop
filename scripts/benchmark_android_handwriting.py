"""Measure a local ORT graph with the native bridge from a verified arm64 APK."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import struct
import subprocess
import tempfile
import zipfile

from check_android_handwriting_apk import check_apk

ROOT = Path(__file__).resolve().parents[1]
HW = ROOT / "android/handwriting"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fixtures(manifest, target):
    from PIL import Image
    from heocr.ocr.handwriting_reader import SCALES, line_pixels

    spec = json.loads(manifest.read_bytes())
    if spec["split"] != "TRAIN" or not spec["lines"] or len(SCALES) != 3:
        raise ValueError("Expected a nonempty TRAIN smoke set and three views")
    widths = []
    with target.open("wb") as output:
        for row in spec["lines"]:
            path = (manifest.parent / row["image"]).resolve()
            if (row["split"] != "TRAIN" or not path.is_relative_to(manifest.parent.resolve())
                    or digest(path) != row["sha256"]):
                raise ValueError("Unverified TRAIN fixture")
            with Image.open(path) as image:
                for scale in SCALES:
                    pixels = line_pixels(image, scale)
                    width = pixels.shape[-1]
                    if scale == 1.0:
                        widths.append(width)
                    output.write(struct.pack("<I", width))
                    output.write(pixels.astype("<f4", copy=False).tobytes())
    return widths


def summary(raw, widths, passes):
    rows = [line.split() for line in raw.splitlines()]
    if [int(w) for w, _ in rows] != widths * passes:
        raise ValueError("Missing or reordered timing samples")
    values = sorted(float(ms) for _, ms in rows)
    if not values or not all(math.isfinite(v) and v > 0 for v in values):
        raise ValueError("Invalid latency")
    return {"samples": len(values), "width_range": [min(widths), max(widths)],
            "p50_ms": values[math.ceil(len(values) * .50) - 1],
            "p95_ms": values[math.ceil(len(values) * .95) - 1]}


def measure(args):
    if not re.fullmatch(r"emulator-[0-9]+", args.serial):
        raise ValueError("Use an Android emulator serial")
    if digest(args.apk) != args.apk_sha256:
        raise ValueError("APK digest mismatch")
    check_apk(args.apk)
    if not 1 <= args.passes <= 100:
        raise ValueError("Expected 1 to 100 timed passes")

    def adb(*cmd):
        return subprocess.run([args.adb, "-s", args.serial, *cmd], check=True,
                              capture_output=True, text=True, timeout=900).stdout.strip()

    if adb("shell", "getprop", "ro.product.cpu.abi") != "arm64-v8a":
        raise ValueError("Expected an arm64-v8a emulator")
    remote = "/data/local/tmp/heocr-hw-" + secrets.token_hex(8)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        widths = fixtures(args.manifest, work / "views.bin")
        with zipfile.ZipFile(args.apk) as apk:
            for name in ("libheocr_handwriting.so", "libonnxruntime.so"):
                (work / name).write_bytes(apk.read("lib/arm64-v8a/" + name))
        subprocess.run([args.cc, "-O2", "-Wall", "-Wextra", "-Werror", HW / "benchmark.c",
                        "-ldl", "-o", work / "probe"], check=True)
        models = [HW / "reader.ort"]
        if args.candidate:
            models.append(args.candidate)
        results = []
        files = [path.name for path in work.iterdir()] + ["model.ort"]
        adb("shell", "mkdir", remote)
        try:
            for path in work.iterdir():
                adb("push", str(path), remote + "/" + path.name)
            adb("shell", "chmod", "700", remote + "/probe")
            for model in models:
                pin = digest(model)
                adb("push", str(model), remote + "/model.ort")
                if adb("shell", "sha256sum", remote + "/model.ort").split()[0] != pin:
                    raise ValueError("Emulator model digest mismatch")
                raw = adb("shell", f"cd {remote} && LD_LIBRARY_PATH=. ./probe model.ort views.bin {args.passes}")
                results.append({"sha256": pin, "bytes": model.stat().st_size,
                                **summary(raw, widths, args.passes)})
        finally:
            adb("shell", "rm", "-f", *(remote + "/" + name for name in files))
            adb("shell", "rmdir", remote)
        return {"apk": args.apk_sha256, "api": adb("shell", "getprop", "ro.build.version.sdk"),
                "views_sha256": digest(work / "views.bin"), "models": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apk", required=True, type=Path)
    parser.add_argument("--apk-sha256", required=True)
    parser.add_argument("--serial", required=True)
    parser.add_argument("--cc", required=True, help="NDK aarch64-linux-android24-clang")
    parser.add_argument("--adb", default="adb")
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--passes", type=int, default=3)
    try:
        print(json.dumps(measure(parser.parse_args()), indent=2))
    except subprocess.CalledProcessError as exc:
        if exc.stderr:
            raise SystemExit(exc.stderr.strip()) from exc
        raise


if __name__ == "__main__":
    main()
