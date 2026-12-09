"""Run heocr's released photo weights with the Android ncnn CPU runtime."""

import ctypes as c
import hashlib
import os
import sys
import weakref
from functools import lru_cache
from types import SimpleNamespace

# The build converts exactly these graphs to ncnn, preserving their FP32 weights.
_MODELS = {
    "a431985659dc921974177a95adcfbb90fd9e51989a5e04d70d0b75f597b6e61d": "ppocrv5_mobile_det",
    "30fa4ea26ec2f50aee435c9ac90fb4d0ee349488d5e0e52d2be726ea16f96792": "orient-v1",
}
__version__ = "ncnn-20261020"
_library = None
_weights = None


def install(library, weights):
    global _library, _weights
    _library, _weights = library, weights
    # The released engine imports ONNX Runtime only in its model-loading paths.
    sys.modules["onnxruntime"] = sys.modules[__name__]


@lru_cache(maxsize=1)
def _runtime():
    ptr, integer, string = c.c_void_p, c.c_int, c.c_char_p
    api = c.CDLL(str(_library))
    signatures = {
        "option_create": (ptr,),
        "option_destroy": (None, ptr),
        "option_set_num_threads": (None, ptr, integer),
        "option_set_use_local_pool_allocator": (None, ptr, integer),
        "option_set_use_fp16_packed": (None, ptr, integer),
        "option_set_use_fp16_storage": (None, ptr, integer),
        "option_set_use_fp16_arithmetic": (None, ptr, integer),
        "option_set_use_bf16_storage": (None, ptr, integer),
        "net_create": (ptr,),
        "net_destroy": (None, ptr),
        "net_set_option": (None, ptr, ptr),
        "net_load_param": (integer, ptr, string),
        "net_load_model": (integer, ptr, string),
        "extractor_create": (ptr, ptr),
        "extractor_destroy": (None, ptr),
        "extractor_input": (integer, ptr, string, ptr),
        "extractor_extract": (integer, ptr, string, c.POINTER(ptr)),
        "mat_create_3d": (ptr, integer, integer, integer, ptr),
        "mat_get_dims": (integer, ptr),
        "mat_get_w": (integer, ptr),
        "mat_get_h": (integer, ptr),
        "mat_get_c": (integer, ptr),
        "mat_get_elemsize": (c.c_size_t, ptr),
        "mat_get_data": (ptr, ptr),
        "mat_get_channel_data": (ptr, ptr, integer),
        "mat_destroy": (None, ptr),
    }
    attributes = {}
    for name, (restype, *argtypes) in signatures.items():
        function = getattr(api, "ncnn_" + name)
        function.restype, function.argtypes = restype, argtypes
        attributes[name] = function
    return SimpleNamespace(**attributes)


class SessionOptions:
    intra_op_num_threads = 1
    log_severity_level = 3

    def add_session_config_entry(self, key, value):
        if (key, value) != ("session.intra_op.allow_spinning", "0"):
            raise ValueError(f"Unsupported photo session option: {key}")


class InferenceSession:
    def __init__(self, model, options=None, *, providers):
        name = _MODELS.get(hashlib.sha256(model).hexdigest()) if isinstance(model, bytes) else None
        if providers != ["CPUExecutionProvider"] or name is None:
            raise ValueError("Android photo OCR requires a bundled CPU model")
        rt = self._rt = _runtime()
        self._net = rt.net_create()
        weakref.finalize(self, rt.net_destroy, self._net)
        settings = rt.option_create()
        try:
            rt.option_set_num_threads(settings, (options or SessionOptions()).intra_op_num_threads)
            rt.option_set_use_local_pool_allocator(settings, 0)
            rt.option_set_use_fp16_packed(settings, 0)
            rt.option_set_use_fp16_storage(settings, 0)
            rt.option_set_use_fp16_arithmetic(settings, 0)
            rt.option_set_use_bf16_storage(settings, 0)
            rt.net_set_option(self._net, settings)
        finally:
            rt.option_destroy(settings)
        if (rt.net_load_param(self._net, os.fsencode(_weights / f"{name}.param"))
                or rt.net_load_model(self._net, os.fsencode(_weights / f"{name}.bin"))):
            raise ValueError(f"Unable to load Android photo model {name}")

    def get_inputs(self):
        return [SimpleNamespace(name="in0")]

    def run(self, output_names, feeds):
        import numpy as np

        if output_names is not None or feeds.keys() != {"in0"}:
            raise ValueError("Unexpected Android photo model inputs or outputs")
        values = np.ascontiguousarray(feeds["in0"], dtype=np.float32)
        batch, channels, height, width = values.shape
        if batch != 1:
            raise ValueError("Android photo models take one image at a time")
        rt = self._rt
        mat = rt.mat_create_3d(width, height, channels, None)
        if not mat or not rt.mat_get_data(mat):
            if mat:
                rt.mat_destroy(mat)
            raise MemoryError("Unable to allocate Android photo model input")
        output = c.c_void_p()
        extractor = rt.extractor_create(self._net)
        try:
            plane = height * width * values.itemsize
            for channel in range(channels):
                c.memmove(rt.mat_get_channel_data(mat, channel), values.ctypes.data + channel * plane, plane)
            if rt.extractor_input(extractor, b"in0", mat) or rt.extractor_extract(extractor, b"out0", c.byref(output)):
                raise ValueError("Android photo inference failed")
            dims = rt.mat_get_dims(output)
            shape = (rt.mat_get_w(output),)
            if dims > 1:
                shape = (rt.mat_get_h(output), *shape)
            if dims == 3:
                shape = (rt.mat_get_c(output), *shape)
            result = np.empty(shape, dtype=np.float32)
            if dims not in (1, 2, 3) or rt.mat_get_elemsize(output) != result.itemsize:
                raise ValueError("Unexpected Android photo inference output")
            if dims == 3:
                plane = result.nbytes // len(result)
                for channel in range(len(result)):
                    c.memmove(result.ctypes.data + channel * plane, rt.mat_get_channel_data(output, channel), plane)
            else:
                c.memmove(result.ctypes.data, rt.mat_get_data(output), result.nbytes)
            return [result[None]]
        finally:
            if output:
                rt.mat_destroy(output)
            rt.extractor_destroy(extractor)
            rt.mat_destroy(mat)
