"""Find and read tables on scanned pages with bundled ORT copies of heocr's table models.

The phones have no Python ONNX Runtime. The released detector (``heocr/models_data/scan_tables.onnx``) stays in
the mobile wheel so heocr's own pin check holds, and its session is served by the reduced runtime and the native
bridge that already run the handwriting reader. The ORT graph is pinned to the wheel's ONNX hash: when heocr ships
another detector, the phones turn it off until a matching graph is bundled.

heocr's table cell reader (heocr-reader-table, ``heocr.ocr.crnn.table_document``) is a download on the desktop.
The phones bundle an ORT copy of it with the same float16 weights, pinned to the released ONNX hash, and hand it to
heocr in place of the download. heocr then decides, as on the desktop, which tables it reads with it.
"""

from __future__ import annotations

import ctypes
import functools
import hashlib
import json
import weakref
from functools import lru_cache

import numpy as np
from heocr.ocr.crnn import STRIDE, CrnnReader

INPUTS = ("page_ink", "pair_features")
OUTPUTS = ("center_logits", "box_ltrb", "continuation_logit")


READER = "table_reader.ort"


def configure(runtime, bridge, resources):
    """Serve ``heocr.pdf.scantables`` from the bundled graph, or turn the detector off; also offer the cell reader."""
    from heocr.pdf import scantables

    configure_reader(runtime, bridge, resources)

    model, pins_path = resources / "scan_tables.ort", resources / "pins.json"
    if not all(path.is_file() for path in (runtime, bridge, model, pins_path)):
        return _off(scantables)
    pins = json.loads(pins_path.read_bytes())
    if pins.get("source_onnx_sha256") != scantables.SHA256 or pins.get("name") != scantables.NAME:
        return _off(scantables)
    expected = pins["model_sha256"]

    @lru_cache(maxsize=1)
    def session(path):
        if path != scantables.PATH:
            raise ValueError("The phone serves only heocr's pinned scan-table detector")
        return Session(runtime, bridge, model, expected, grid=_grid(scantables))

    scantables._session = session
    return True


def _off(scantables):
    scantables.available = lambda: False
    return False


def _grid(scantables):
    return scantables.HEIGHT // scantables.STRIDE, scantables.WIDTH // scantables.STRIDE


class _Native:
    """A float32 graph run by the reduced runtime through the native bridge (``heocr_ort_run``).

    ``threaded``: on several cores, for a graph whose output does not change with their number."""

    def __init__(self, runtime, bridge, model, model_sha256, what, threaded=False):
        with open(model, "rb") as graph:
            if hashlib.file_digest(graph, "sha256").hexdigest() != model_sha256:
                raise ValueError(f"Mobile {what} graph differs from its pin")
        # Preload by absolute path before opening the bridge's ORT dependency.
        self._ort = ctypes.CDLL(str(runtime))
        self._api = api = ctypes.CDLL(str(bridge))
        pointer, string, size = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t
        floats, longs, ints = ctypes.POINTER(pointer), ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_int)
        names = ctypes.POINTER(string)
        open_graph = api.heocr_ort_open_threaded if threaded else api.heocr_hw_open
        open_graph.argtypes = string, string, size
        open_graph.restype = pointer
        api.heocr_hw_close.argtypes = (pointer,)
        api.heocr_ort_run.argtypes = (pointer, ctypes.c_int, names, floats, longs, ints,
                                      ctypes.c_int, names, floats, longs, ints, string, size)
        api.heocr_ort_run.restype = ctypes.c_int
        error = ctypes.create_string_buffer(512)
        self._session = open_graph(str(model).encode(), error, len(error))
        if not self._session:
            raise RuntimeError(f"Cannot open the mobile {what} graph: {error.value.decode(errors='replace')}")
        self._finalizer = weakref.finalize(self, api.heocr_hw_close, self._session)
        self._what = what

    def close(self):
        """Release the native session and its memory now rather than when the object is collected."""
        self._finalizer()

    def _run(self, in_names, arrays, out_names, outputs):
        error = ctypes.create_string_buffer(512)
        failed = self._api.heocr_ort_run(
            self._session, len(arrays), _names(in_names), _buffers(arrays), _shapes(arrays), _ranks(arrays),
            len(outputs), _names(out_names), _buffers(outputs), _shapes(outputs), _ranks(outputs), error, len(error))
        if failed:
            raise RuntimeError(f"Mobile {self._what} failed: {error.value.decode(errors='replace')}")
        return outputs


class Session(_Native):
    """The part of ``onnxruntime.InferenceSession.run`` the detector calls, for float32 tensors."""

    def __init__(self, runtime, bridge, model, model_sha256, *, grid):
        super().__init__(runtime, bridge, model, model_sha256, "scan-table")
        self.grid = grid

    def _shape(self, name, feeds):
        rows, cols = self.grid
        if name == "center_logits":
            return feeds["page_ink"].shape[0], 1, rows, cols
        if name == "box_ltrb":
            return feeds["page_ink"].shape[0], 4, rows, cols
        return feeds["pair_features"].shape[0], 1

    def run(self, output_names, feeds):
        if set(feeds) != set(INPUTS):
            raise ValueError("The scan-table detector takes page_ink and pair_features")
        names = list(OUTPUTS if output_names is None else output_names)
        if not names or len(set(names)) != len(names) or not set(names) <= set(OUTPUTS):
            raise ValueError("Unknown scan-table detector output")
        arrays = [np.ascontiguousarray(feeds[name], dtype=np.float32) for name in INPUTS]
        if arrays[0].ndim != 4 or arrays[1].ndim != 2:
            raise ValueError("Unexpected scan-table detector input shape")
        outputs = [np.empty(self._shape(name, feeds), dtype=np.float32) for name in names]
        return self._run(INPUTS, arrays, names, outputs)


def configure_reader(runtime, bridge, resources):
    """Hand heocr the bundled table cell reader when heocr's pinned reader is the one it was converted from.

    True when installed. With an older heocr (no cell reader), another released reader or a missing file, heocr is
    left as it is: its tables are read by the page reader, as without the download on the desktop."""
    from heocr import models
    from heocr.ocr import crnn

    released = getattr(models, "TABLE_LINE_READER", None)
    original = getattr(crnn, "table_document", None)
    pins_path = resources / "pins.json"
    if released is None or original is None or not all(
            path.is_file() for path in (runtime, bridge, resources / READER, pins_path)):
        return False
    pins = json.loads(pins_path.read_bytes())
    pin = pins.get("table_reader")
    if not pin or pin["source_onnx_sha256"] != released.sha256 or pin["heocr_name"] != released.name:
        return False
    original = getattr(original, "__wrapped__", original)  # configured again: wrap heocr's own function only
    key = ("line_reader", released.name)
    pin = {**pin, "onnxruntime_version": pins["onnxruntime_version"]}

    @lru_cache(maxsize=1)
    def load():
        return TableReader(runtime, bridge, resources / READER, pin)

    @functools.wraps(original)
    def table_document(doc, engine):
        # heocr loads the reader into the document's engines under this key; put the bundled one there first.
        # Only where heocr would read the table with it (its line reader on, its modern model), so other
        # documents never open the graph.
        settings = getattr(doc, "_ocr_settings", None) or {}
        if (key not in doc._ocr_engines and settings.get("line_reader") and not settings.get("crnn_model")
                and getattr(engine, "lang", None) == "heocr_modern_measured"):
            try:
                doc._ocr_engines[key] = load()
            except (OSError, RuntimeError, ValueError):
                doc._ocr_engines[key] = None
        return original(doc, engine)

    crnn.table_document = table_document
    return True


class TableReader(CrnnReader):
    """heocr's CRNN line reader with its session served by the bundled ORT graph.

    ``CrnnReader.__init__`` reads the ONNX file and opens a Python ONNX Runtime session, which the phones do not
    have; this sets the same attributes from the pins, which ``tests/test_mobile_tables.py`` checks against the
    graph's own metadata. Reading (``read_many``, ``_read``) is heocr's."""

    convention_aware = False
    convention = None
    pointing_prior = None
    _cantillation_router = None
    canonical_marks = False
    batchable = False  # the graph's batch axis is fixed to one line
    settles_words = True  # as heocr sets it on its table reader

    def __init__(self, runtime, bridge, graph, pin):  # not CrnnReader.__init__, which needs onnxruntime
        self.alphabet = tuple(pin["alphabet"])
        self.height = pin["height"]
        self.min_confidence = pin["min_confidence"]
        self.sha256 = pin["source_onnx_sha256"]
        self._input, self._output = "image", "logits"
        self._np = np
        self.version = f"onnxruntime {pin['onnxruntime_version']} (bundled ORT graph)"
        self._session = ReaderSession(runtime, bridge, graph, pin["model_sha256"], len(self.alphabet) + 1, self.height)


class ReaderSession(_Native):
    """``run`` for the cell reader: one line, ``image`` (1, 1, height, width) to ``logits`` (1, width / 4, classes)."""

    def __init__(self, runtime, bridge, graph, model_sha256, classes, height):
        super().__init__(runtime, bridge, graph, model_sha256, "table reader")
        self.classes, self.height = classes, height

    def run(self, output_names, feeds):
        if list(output_names or ["logits"]) != ["logits"] or set(feeds) != {"image"}:
            raise ValueError("The table reader takes image and gives logits")
        image = np.ascontiguousarray(feeds["image"], dtype=np.float32)
        if image.shape[:3] != (1, 1, self.height) or image.ndim != 4 or image.shape[3] < STRIDE:
            raise ValueError("Expected one line image for the table reader")
        logits = np.empty((1, image.shape[3] // STRIDE, self.classes), dtype=np.float32)
        return self._run(("image",), [image], ["logits"], [logits])


def _names(names):
    return (ctypes.c_char_p * len(names))(*(name.encode() for name in names))


def _buffers(arrays):
    return (ctypes.c_void_p * len(arrays))(*(array.ctypes.data for array in arrays))


def _shapes(arrays):
    dims = [dim for array in arrays for dim in array.shape]
    return (ctypes.c_int64 * len(dims))(*dims)


def _ranks(arrays):
    return (ctypes.c_int * len(arrays))(*(array.ndim for array in arrays))
