"""Run the packaged table models through the native bridge: the detector on an invented ruled table, the cell reader
on an invented Hebrew cell."""

import base64
import io
import json

import numpy as np
from PIL import Image, ImageDraw
from heocr.pdf import scantables

from heocr_mobile import device, tables

# heocr 0.4.16's detector (ONNX Runtime 1.32.0, macOS arm64) on this page: one table, score 0.718,
# box [83, 284, 1150, 899]. The ORT copy gives the same on that Mac; the margins allow for the phone's CPU.
EXPECTED_SCORE, EXPECTED_BOX = 0.718, (83, 284, 1150, 899)


def invented_table_page(rows=10, cols=3):
    page = Image.new("L", (1240, 1754), 255)
    draw = ImageDraw.Draw(page)
    for i in range(4):
        for j in range(6):
            draw.rectangle([970 - j * 160, 150 + i * 45, 1100 - j * 160, 150 + i * 45 + 18], fill=0)
    top, height, left, right = 400, 52, 140, 1100
    width = (right - left) // cols
    for i in range(rows + 1):
        draw.line([(left, top + i * height), (right, top + i * height)], fill=0, width=3)
    for c in range(cols + 1):
        draw.line([(left + c * width, top), (left + c * width, top + rows * height)], fill=0, width=3)
    for i in range(rows):
        for c in range(cols):
            word = 60 + (i * 37 + c * 53) % 90
            x = left + (c + 1) * width - 18
            draw.rectangle([x - word, top + i * height + 17, x, top + i * height + 35], fill=0)
    return page


def test_packaged_scan_table_detector():
    device.prepare()
    assert scantables.available()
    assert scantables.detect(Image.new("L", (1240, 1754), 255)) == []
    (score, box), = scantables.detect(invented_table_page())
    assert abs(score - EXPECTED_SCORE) < 0.01
    assert max(abs(a - b) for a, b in zip(box, EXPECTED_BOX)) < 6
    session = scantables._session(scantables.PATH)
    links, = session.run(["continuation_logit"], {
        "page_ink": np.zeros((1, 1, scantables.HEIGHT, scantables.WIDTH), dtype=np.float32),
        "pair_features": np.ones((3, 68), dtype=np.float32)})
    assert links.shape == (3, 1) and np.isfinite(links).all()


# One cell of an invented Hebrew table page (heocr 0.4.17's table path, 48 x 156, 8-bit grey). heocr 0.4.17 on the
# desktop app's ONNX Runtime 1.23.2 with the released heocr-reader-table v1.0 read it as below; the bridge with this
# graph read 1,053 such cells and 9,037 public-domain ones the same, with logits within 5e-5 (android/tables/README.md).
CELL_PNG = (
    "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"
)
CELL_TEXT, CELL_CONFIDENCE = "מחסן 5", 0.9690989


def test_packaged_table_cell_reader():
    device.prepare()
    resources = device.RESOURCES / "models/tables"
    pins = json.loads((resources / "pins.json").read_bytes())
    pin = {**pins["table_reader"], "onnxruntime_version": pins["onnxruntime_version"]}
    native = device.native_library_dir()
    reader = tables.TableReader(native / "libonnxruntime.so", native / "libheocr_handwriting.so",
                                resources / tables.READER, pin)
    grey = np.asarray(Image.open(io.BytesIO(base64.b64decode(CELL_PNG))), dtype=np.float32)
    image = (1.0 - grey / 255.0)[None, None]
    logits, = reader._session.run(["logits"], {"image": image})
    assert logits.shape == (1, grey.shape[1] // 4, len(pin["alphabet"]) + 1) and np.isfinite(logits).all()
    reading = reader._read(logits[0])
    assert reading.text == CELL_TEXT
    assert abs(reading.confidence - CELL_CONFIDENCE) < 1e-3
