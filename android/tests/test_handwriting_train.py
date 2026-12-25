"""Optional Android parity check with the separately supplied TRAIN control."""

import copy
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image
from heocr.ocr.bidi import logical_left_to_right
from heocr.ocr.handwriting_reader import SCALES, line_pixels

from heocr_desktop import engine
from heocr_mobile import device

MANIFEST_SHA256 = "896f036d98946cbc97db6e0d490e92b6ce87e6a89f921e74f6fa20319a95d618"

# The control predates this graph and Android's Pillow 13 bilinear rounding.
# Pin the Pillow inputs and native ARM64 logical decodes in manifest order.
INPUTS_SHA256 = "85fa79663812204b2395c53c88009d4f192c8122e5557703ade0495afd843c7d"
DECODE_SHA256 = "95b85a9d12b58de63c522932150ab60a4a35e51456276688086a3750271d048f"


def check_train_smoke(directory: Path) -> None:
    manifest = (directory / "smoke.json").read_bytes()
    assert hashlib.sha256(manifest).hexdigest() == MANIFEST_SHA256, "Wrong TRAIN control manifest"
    control = json.loads(manifest)
    assert control["split"] == "TRAIN" and len(control["lines"]) == 20
    device.prepare()
    assert engine.mobile_handwriting_available()
    factory, _ = engine._mobile_handwriting
    reader = copy.copy(factory())
    # The digest is of the network and the decoder, and was recorded in this order. test_mobile_handwriting.py checks the
    # order that people see.
    reader.logical = logical_left_to_right
    inputs = hashlib.sha256()
    decodes = []

    for index, fixture in enumerate(control["lines"], 1):
        path = directory / fixture["image"]
        assert fixture["split"] == "TRAIN"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == fixture["sha256"], f"Line {index} input changed"
        assert tuple(row["scale"] for row in fixture["scales"]) == SCALES
        with Image.open(path) as line:
            for scale in fixture["scales"]:
                pixels = line_pixels(line, scale["scale"])
                assert pixels.shape == (1, 1, 64, scale["input_width"]), f"Line {index} input shape"
                inputs.update(pixels.astype("<f4", copy=False).tobytes())
                scores = reader.logprobs(pixels)
                assert scores.shape == (scale["frames"], 55), f"Line {index} CTC output shape"
                assert np.isfinite(scores).all(), f"Line {index} non-finite CTC output"
            text, confidence = reader.read(line)
        decodes.append(text)
        assert 0 <= confidence <= 1, f"Line {index} invalid confidence"

    assert inputs.hexdigest() == INPUTS_SHA256, "Android input tensors differ from host"
    encoded = json.dumps(decodes, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    assert hashlib.sha256(encoded).hexdigest() == DECODE_SHA256, "Android logical decodes changed"
    print("Android handwriting TRAIN native decodes 20/20, CTC shapes and input tensors 60/60", flush=True)


def test_handwriting_train_smoke():
    directory = Path(__file__).resolve().parent / "fixtures" / "handwriting-train"
    if not directory.exists():
        import pytest

        pytest.skip("The optional TRAIN control was not staged")
    check_train_smoke(directory)
