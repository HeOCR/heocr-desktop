"""Use the released HeOCR line decoder with the bundled mobile CPU model."""

from __future__ import annotations

import copy
import ctypes
import hashlib
import json
import os
import weakref
from functools import lru_cache

import numpy as np
from heocr.ocr.bidi import logical_left_to_right, logical_with_order
from heocr.ocr.handwriting_reader import HandwritingLineReader, load_alphabet, load_priors

from heocr_desktop import engine


def configure(runtime, bridge, resources):
    pins_path = resources / "pins.json"
    files = (runtime, bridge, pins_path, resources / "reader.ort", resources / "priors.json.gz")
    if not all(path.is_file() for path in files):
        return
    pins = json.loads(pins_path.read_bytes())

    def load_reader():
        from heocr.models import bundled_dir

        return reader(runtime, bridge, resources, pins["model_sha256"],
                      pins["alphabet_sha256"], pins["priors_sha256"], bundled_dir())

    engine.configure_mobile_handwriting(load_reader, pins["model_sha256"])
    # Whole manuscript pages: the bundled page segmenter beside the reader's files, with the same reader for the lines.
    from heocr_mobile import page_segmenter

    page_segmenter.configure(runtime, bridge, resources.parent / "segmenter", lambda: page_reader(load_reader()),
                             (resources / "reader.ort", pins["model_sha256"]))


PAGE_SCALES = (1.0,)  # whole pages read each line at one width (a third of the time; CER on Pinkas DEV: 27.94 vs 28.00)


def hebrew_order(visual):
    """The line's text as it is written: a sign or number that ends a Hebrew line stays at its end."""
    return logical_with_order(visual)[0]


def page_reader(line_reader):
    """The line reader for whole pages: the same session and decoder, reading one width view per line.

    A copy, so the single-line route keeps its three views. heocr's reader takes its views from ``scales``."""
    page = copy.copy(line_reader)
    page.scales = PAGE_SCALES
    return page


@lru_cache(maxsize=1)
def reader(runtime, bridge, resources, model_pin, alphabet_pin, priors_pin, bundled_models):
    return MobileReader(runtime, bridge, resources, model_pin, alphabet_pin, priors_pin, bundled_models)


class MobileReader(HandwritingLineReader):
    def __init__(self, runtime, bridge, resources, model_pin, alphabet_pin, priors_pin, bundled_models):
        path = resources / "reader.ort"
        with path.open("rb") as model:
            if hashlib.file_digest(model, "sha256").hexdigest() != model_pin:
                raise ValueError("Mobile handwriting model differs from its pin")
        self.logical = hebrew_order  # for the finished line only: the word list below keeps the order it is looked up in
        self.chars = ["", *load_alphabet(
            bundled_models / "heocr_lines_handwriting.alphabet.json", alphabet_pin)]
        # The priors this graph was tested with. heocr's own copy belongs to its desktop reader.
        self.char_lm, self.word_prior = load_priors(resources / "priors.json.gz", logical_left_to_right, priors_pin)
        if len(self.chars) != 55:
            raise ValueError("Mobile handwriting model requires 55 CTC classes")

        # Preload by absolute path before opening the bridge's ORT dependency.
        self._ort = ctypes.CDLL(str(runtime))
        self._api = api = ctypes.CDLL(str(bridge))
        pointer, string, size = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t
        api.heocr_hw_open.argtypes = string, string, size
        api.heocr_hw_open.restype = pointer
        api.heocr_hw_run.argtypes = pointer, pointer, ctypes.c_int, pointer, string, size
        api.heocr_hw_run.restype = ctypes.c_int
        api.heocr_hw_close.argtypes = (pointer,)
        api.heocr_hw_close.restype = None

        error = ctypes.create_string_buffer(512)
        self._session = api.heocr_hw_open(os.fsencode(path), error, len(error))
        if not self._session:
            raise RuntimeError(error.value.decode(errors="replace") or "Could not load mobile handwriting reader")
        weakref.finalize(self, api.heocr_hw_close, self._session)

    def logprobs(self, pixels):
        image = np.ascontiguousarray(pixels, dtype=np.float32)
        width = image.shape[-1]
        if image.shape != (1, 1, 64, width) or not 4 <= width <= 2048:
            raise ValueError("Expected one 64-pixel-high handwriting line")
        scores = np.empty((width // 4, len(self.chars)), dtype=np.float32)
        error = ctypes.create_string_buffer(512)
        if self._api.heocr_hw_run(self._session, image.ctypes.data, width, scores.ctypes.data, error, len(error)):
            raise RuntimeError(error.value.decode(errors="replace") or "Mobile handwriting inference failed")
        return scores
