#!/usr/bin/env python3
"""Rebuild the unpublished, hash-pinned iOS wheel from public build inputs."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from assemble_resources import PINS, ROOT, model, sha256


def main():
    pin = PINS["heocr_ios_wheel"]
    model_pin = pin["candidate_model_wheel"]
    model_wheel = model(model_pin["url"].rsplit("/", 1)[-1], model_pin)
    wheels = ROOT / "build/wheels"
    wheels.mkdir(parents=True, exist_ok=True)
    name = f"heocr-{pin['version']}-py3-none-any.whl"
    with TemporaryDirectory(dir=wheels) as scratch:
        source = Path(scratch) / "source"
        subprocess.run(["git", "init", "-q", source], check=True)
        git = ["git", "-C", source]
        subprocess.run([*git, "fetch", "-q", "--depth=1", "https://github.com/HeOCR/heocr", pin["commit"]],
                       check=True)
        subprocess.run([*git, "-c", "core.autocrlf=false", "checkout", "-q", "--detach", "FETCH_HEAD"], check=True)
        models = source / "src/heocr/models_data"
        with ZipFile(model_wheel) as archive:
            for entry in archive.namelist():
                if entry.startswith("heocr/models_data/") and entry.endswith((".onnx", ".traineddata")):
                    (models / Path(entry).name).write_bytes(archive.read(entry))
        epoch = subprocess.check_output([*git, "show", "-s", "--format=%ct", "HEAD"], text=True).strip()
        subprocess.run([sys.executable, "-m", "pip", "wheel", "--no-build-isolation", "--no-deps", "-w", scratch, "."],
                       cwd=source, env={**os.environ, "SOURCE_DATE_EPOCH": epoch}, check=True)
        candidate = Path(scratch) / name
        if sha256(candidate) != pin["sha256"]:
            sys.exit(f"Rebuilt {name} differs from the pinned iOS wheel")
        candidate.replace(wheels / name)
        print(f"Verified candidate wheel {name}: {pin['sha256']}")


if __name__ == "__main__":
    os.umask(0o022)
    main()
