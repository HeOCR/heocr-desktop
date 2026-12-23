"""Read whole handwritten pages on the phone: heocr's manuscript route with the bundled segmenter and line reader.

heocr's default route for manuscript pages (geometry gate, then the line segmenter, then the line reader) needs the
segmenter network. The phones have no Python ONNX Runtime, so the network runs in the reduced native runtime that
already serves the handwriting reader, through the same bridge (``heocr_ort_run``). The gate and the baseline and
polygon post-processing are heocr's own NumPy code. The line reader is the phone's bundled student.

The network's working memory is about a gigabyte at the page height it needs, so each page opens its own native session
and closes it before the post-processing starts.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from heocr_mobile.tables import _Native

STRIDE = 4  # the maps are a quarter of the input size, rounded up
# The network's input height. 1800 is what it was trained at; 1600 takes a fifth less memory and time, and on Pinkas DEV
# (4 pages, the bundled student reading one view) its CER is 26.60 against 26.71 at 1800.
HEIGHT = 1600


def configure(runtime, bridge, segmenter_resources, reader, reader_pin):
    """Register the phone's segmenter and line reader with heocr. False when heocr, the runtime or a file is missing.

    ``reader`` returns the phone's line reader; ``reader_pin`` is its model's SHA-256 and graph path as a pair."""
    from heocr import handwriting_page

    register = getattr(handwriting_page, "register_phone_runtime", None)
    graph, pins_path = segmenter_resources / "segmenter.ort", segmenter_resources / "pins.json"
    if register is None or not all(path.is_file() for path in (runtime, bridge, graph, pins_path)):
        return False
    pins = json.loads(pins_path.read_bytes())
    reader_model, reader_sha256 = reader_pin
    register(handwriting_page.PhoneRuntime(
        segmenter_model=graph, segmenter_sha256=pins["model_sha256"],
        session=lambda path: PageSession(runtime, bridge, Path(path), pins["model_sha256"]),
        reader_model=reader_model, reader_sha256=reader_sha256, reader=reader,
        **({"segmenter_height": HEIGHT} if "segmenter_height" in handwriting_page.PhoneRuntime.__dataclass_fields__ else {})))
    return True


class PageSession:
    """The part of ``onnxruntime.InferenceSession.run`` the segmenter calls: ``image`` (1, 3, H, W) to ``maps``."""

    def __init__(self, runtime, bridge, graph, model_sha256):
        self._args = (runtime, bridge, graph, model_sha256)

    def run(self, output_names, feeds, *_):
        if set(feeds) != {"image"} or list(output_names or ["maps"]) != ["maps"]:
            raise ValueError("The page segmenter takes image and gives maps")
        image = np.ascontiguousarray(feeds["image"], dtype=np.float32)
        if image.ndim != 4 or image.shape[:2] != (1, 3) or min(image.shape[2:]) < STRIDE:
            raise ValueError("Expected one RGB page image for the page segmenter")
        maps = np.empty((1, 4, -(-image.shape[2] // STRIDE), -(-image.shape[3] // STRIDE)), dtype=np.float32)
        native = _Native(*self._args, "page segmenter", threaded=True)
        try:
            native._run(("image",), [image], ["maps"], [maps])
        finally:
            native.close()
        return [maps]
