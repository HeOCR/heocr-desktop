"""Run the packaged scan-table detector through the native bridge on an invented ruled table."""

import numpy as np
from PIL import Image, ImageDraw
from heocr.pdf import scantables

from heocr_mobile import device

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
