"""Use the released HeOCR line decoder with the bundled Android CPU model."""

from __future__ import annotations

import ctypes
import hashlib
import os
import weakref
from functools import lru_cache

import numpy as np
from heocr.ocr.bidi import logical_left_to_right
from heocr.ocr.handwriting_reader import HandwritingLineReader, load_alphabet, load_priors


@lru_cache(maxsize=1)
def reader(native_dir, resources, model_pin, alphabet_pin, priors_pin, bundled_models):
    return AndroidReader(native_dir, resources, model_pin, alphabet_pin, priors_pin, bundled_models)


class AndroidReader(HandwritingLineReader):
    def __init__(self, native_dir, resources, model_pin, alphabet_pin, priors_pin, bundled_models):
        path = resources / "reader.ort"
        with path.open("rb") as model:
            if hashlib.file_digest(model, "sha256").hexdigest() != model_pin:
                raise ValueError("Android handwriting model differs from its pin")
        self.logical = logical_left_to_right
        self.chars = ["", *load_alphabet(
            bundled_models / "heocr_lines_handwriting.alphabet.json", alphabet_pin)]
        self.char_lm, self.word_prior = load_priors(
            bundled_models / "heocr_lines_handwriting.priors.json.gz", self.logical, priors_pin)
        if len(self.chars) != 55:
            raise ValueError("Android handwriting model requires 55 CTC classes")

        # Preload by absolute path so Android resolves the bridge's ORT SONAME.
        self._ort = ctypes.CDLL(str(native_dir / "libonnxruntime.so"))
        self._api = api = ctypes.CDLL(str(native_dir / "libheocr_handwriting.so"))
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
            raise RuntimeError(error.value.decode(errors="replace") or "Could not load Android handwriting reader")
        weakref.finalize(self, api.heocr_hw_close, self._session)

    def logprobs(self, pixels):
        image = np.ascontiguousarray(pixels, dtype=np.float32)
        width = image.shape[-1]
        if image.shape != (1, 1, 64, width) or not 4 <= width <= 2048:
            raise ValueError("Expected one 64-pixel-high handwriting line")
        scores = np.empty((width // 4, len(self.chars)), dtype=np.float32)
        error = ctypes.create_string_buffer(512)
        if self._api.heocr_hw_run(self._session, image.ctypes.data, width, scores.ctypes.data, error, len(error)):
            raise RuntimeError(error.value.decode(errors="replace") or "Android handwriting inference failed")
        return scores
