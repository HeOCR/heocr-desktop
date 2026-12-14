"""Optional Android parity check with the separately supplied TRAIN control."""

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from heocr.ocr.handwriting_reader import SCALES, line_pixels

from heocr_desktop import engine
from heocr_mobile import device

MANIFEST_SHA256 = "896f036d98946cbc97db6e0d490e92b6ce87e6a89f921e74f6fa20319a95d618"


def check_train_smoke(directory: Path) -> None:
    manifest = (directory / "smoke.json").read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == MANIFEST_SHA256, "Wrong TRAIN control manifest"
    control = json.loads(manifest)
    assert control["split"] == "TRAIN" and len(control["lines"]) == 20
    device.prepare()
    assert engine.mobile_handwriting_available()
    factory, _ = engine._mobile_handwriting
    reader = factory()
    matching_tensors = 0

    for index, fixture in enumerate(control["lines"], 1):
        path = directory / fixture["image"]
        assert fixture["split"] == "TRAIN"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == fixture["sha256"], f"Line {index} input changed"
        assert tuple(row["scale"] for row in fixture["scales"]) == SCALES
        with Image.open(path) as line:
            for scale in fixture["scales"]:
                pixels = line_pixels(line, scale["scale"])
                assert pixels.shape == (1, 1, 64, scale["input_width"]), f"Line {index} input shape"
                # Pillow versions can round bilinear pixels differently. Report digest matches
                # alongside the required input/output shapes and logical decode equality.
                digest = hashlib.sha256(pixels.astype("<f4", copy=False).tobytes()).hexdigest()
                matching_tensors += digest == scale["input_f32le_sha256"]
                scores = reader.logprobs(pixels)
                assert scores.shape == (scale["frames"], 55), f"Line {index} CTC output shape"
                assert np.isfinite(scores).all(), f"Line {index} non-finite CTC output"
            text, confidence = reader.read(line)
        assert text == fixture["expected_android_text"], f"Line {index} logical decode differs"
        assert 0 <= confidence <= 1, f"Line {index} invalid confidence"

    print(f"Android handwriting TRAIN parity 20/20; CTC shapes 60/60; "
          f"input tensor digests {matching_tensors}/60", flush=True)


def test_handwriting_train_smoke():
    directory = Path(__file__).resolve().parent / "fixtures" / "handwriting-train"
    if not directory.exists():
        import pytest

        pytest.skip("The optional TRAIN control was not staged")
    check_train_smoke(directory)
