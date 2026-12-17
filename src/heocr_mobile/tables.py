"""Find tables on scanned pages with the bundled ORT copy of heocr's scan-table detector.

The phones have no Python ONNX Runtime. The released detector (``heocr/models_data/scan_tables.onnx``) stays in
the mobile wheel so heocr's own pin check holds, and its session is served by the reduced runtime and the native
bridge that already run the handwriting reader. The ORT graph is pinned to the wheel's ONNX hash: when heocr ships
another detector, the phones turn it off until a matching graph is bundled.
"""

from __future__ import annotations

import ctypes
import hashlib
import json
import weakref
from functools import lru_cache

import numpy as np

INPUTS = ("page_ink", "pair_features")
OUTPUTS = ("center_logits", "box_ltrb", "continuation_logit")


def configure(runtime, bridge, resources):
    """Serve ``heocr.pdf.scantables`` from the bundled graph, or turn the detector off."""
    from heocr.pdf import scantables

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


class Session:
    """The part of ``onnxruntime.InferenceSession.run`` the detector calls, for float32 tensors."""

    def __init__(self, runtime, bridge, model, model_sha256, *, grid):
        with open(model, "rb") as graph:
            if hashlib.file_digest(graph, "sha256").hexdigest() != model_sha256:
                raise ValueError("Mobile scan-table graph differs from its pin")
        # Preload by absolute path before opening the bridge's ORT dependency.
        self._ort = ctypes.CDLL(str(runtime))
        self._api = api = ctypes.CDLL(str(bridge))
        pointer, string, size = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t
        floats, longs, ints = ctypes.POINTER(pointer), ctypes.POINTER(ctypes.c_int64), ctypes.POINTER(ctypes.c_int)
        names = ctypes.POINTER(string)
        api.heocr_hw_open.argtypes = string, string, size
        api.heocr_hw_open.restype = pointer
        api.heocr_hw_close.argtypes = (pointer,)
        api.heocr_ort_run.argtypes = (pointer, ctypes.c_int, names, floats, longs, ints,
                                      ctypes.c_int, names, floats, longs, ints, string, size)
        api.heocr_ort_run.restype = ctypes.c_int
        error = ctypes.create_string_buffer(512)
        self._session = api.heocr_hw_open(str(model).encode(), error, len(error))
        if not self._session:
            raise RuntimeError(f"Cannot open the mobile scan-table graph: {error.value.decode(errors='replace')}")
        self._finalizer = weakref.finalize(self, api.heocr_hw_close, self._session)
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
        error = ctypes.create_string_buffer(512)
        failed = self._api.heocr_ort_run(
            self._session, len(arrays), _names(INPUTS), _buffers(arrays), _shapes(arrays), _ranks(arrays),
            len(outputs), _names(names), _buffers(outputs), _shapes(outputs), _ranks(outputs), error, len(error))
        if failed:
            raise RuntimeError(f"Mobile scan-table detector failed: {error.value.decode(errors='replace')}")
        return outputs


def _names(names):
    return (ctypes.c_char_p * len(names))(*(name.encode() for name in names))


def _buffers(arrays):
    return (ctypes.c_void_p * len(arrays))(*(array.ctypes.data for array in arrays))


def _shapes(arrays):
    dims = [dim for array in arrays for dim in array.shape]
    return (ctypes.c_int64 * len(dims))(*dims)


def _ranks(arrays):
    return (ctypes.c_int * len(arrays))(*(array.ndim for array in arrays))
