"""The phones' whole-page handwriting route: the bundled segmenter graph, its runtime operators and the native session."""
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pytest

from heocr_mobile import page_segmenter

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "android" / "segmenter"
HEOCR_SEGMENTER_ONNX_SHA256 = "da590ab68fa879aef0c360c2f1427fe94dd7d10379d99123b235c0da037ce1bd"


def operators(path):
    found = {}
    for line in path.read_text("utf-8").splitlines():
        if line and not line.startswith("#"):
            domain, opset, ops = line.split(";", 2)
            found[(domain, int(opset))] = ops
    return found


def test_graph_matches_its_pins():
    pins = json.loads((GRAPH / "pins.json").read_bytes())
    assert hashlib.sha256((GRAPH / "segmenter.ort").read_bytes()).hexdigest() == pins["model_sha256"]
    assert pins["source_onnx_sha256"] == HEOCR_SEGMENTER_ONNX_SHA256
    handwriting = json.loads((ROOT / "android/handwriting/pins.json").read_bytes())
    for key in ("format", "onnxruntime_version", "onnxruntime_commit"):
        assert pins[key] == handwriting[key]
    assert (GRAPH / "NOTICE").read_text("utf-8").startswith("HeOCR handwriting line segmenter v1")
    assert (GRAPH / "segmenter.ort").stat().st_size < 6_000_000


def test_runtime_config_adds_only_the_segmenter_operators_to_the_student_config():
    student = operators(ROOT / "android/ort-min/configs/student.required_operators_and_types.config")
    page = operators(ROOT / "android/ort-min/configs/page.required_operators_and_types.config")
    assert "InstanceNormalization" in page[("ai.onnx", 6)]
    assert "LSTM" in page[("ai.onnx", 14)]
    assert 'ConstantOfShape{"outputs": {"0": ["float"]}}' in page[("ai.onnx", 9)]
    assert ("ai.onnx", 6) not in student and ("ai.onnx", 9) not in student
    for key, ops in student.items():  # every student operator, with its types, is still listed
        assert all(op in page[key] for op in re.findall(r"[A-Za-z]+(?:\{.*?\}\})?(?=,|$)", ops))


def test_session_gives_maps_at_a_quarter_of_the_input(monkeypatch):
    seen = {}

    class Native:
        def __init__(self, *args, threaded=False):
            seen["args"], seen["threaded"] = args, threaded

        def _run(self, in_names, arrays, out_names, outputs):
            seen["shapes"] = (arrays[0].shape, outputs[0].shape, in_names, out_names)
            outputs[0][:] = 1.0

        def close(self):
            seen["closed"] = True

    monkeypatch.setattr(page_segmenter, "_Native", Native)
    session = page_segmenter.PageSession("rt", "bridge", GRAPH / "segmenter.ort", "sha")
    (maps,) = session.run(None, {"image": np.zeros((1, 3, 1800, 1285), dtype=np.float64)})
    assert maps.shape == (1, 4, 450, 322) and maps.dtype == np.float32
    assert seen["shapes"] == ((1, 3, 1800, 1285), (1, 4, 450, 322), ("image",), ["maps"])
    assert seen["closed"] and seen["threaded"] and seen["args"][-1] == "page segmenter"
    with pytest.raises(ValueError):
        session.run(None, {"pixels": np.zeros((1, 3, 8, 8), dtype=np.float32)})
    with pytest.raises(ValueError):
        session.run(None, {"image": np.zeros((1, 1, 8, 8), dtype=np.float32)})


def test_maps_do_not_change_with_the_number_of_threads():
    ort = pytest.importorskip("onnxruntime")
    image, maps = np.random.default_rng(0).random((1, 3, 480, 332), np.float32), []
    for threads in (1, 2, 3, 4):
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_DISABLE_ALL
        options.add_session_config_entry("mlas.disable_kleidiai", "1")  # as in the phones' runtime
        session = ort.InferenceSession(str(GRAPH / "segmenter.ort"), options, providers=["CPUExecutionProvider"])
        maps.append(session.run(None, {"image": image})[0])
    assert all(np.array_equal(maps[0], other) for other in maps[1:])


def test_graph_runs_in_onnxruntime_with_the_expected_output_shape():
    ort = pytest.importorskip("onnxruntime")
    if ort.__version__ != "1.32.0":
        pytest.skip("the ORT graph runs only with the onnxruntime it was converted with")
    session = ort.InferenceSession(str(GRAPH / "segmenter.ort"), providers=["CPUExecutionProvider"])
    for height, width in ((64, 64), (101, 67), (130, 99)):
        (maps,) = session.run(None, {"image": np.zeros((1, 3, height, width), dtype=np.float32)})
        assert maps.shape == (1, 4, -(-height // 4), -(-width // 4))


def test_configure_registers_the_route_when_heocr_supports_it(tmp_path, monkeypatch):
    from heocr import handwriting_page

    if not hasattr(handwriting_page, "register_phone_runtime"):
        assert page_segmenter.configure(tmp_path / "rt", tmp_path / "bridge", GRAPH, object, (tmp_path / "r", "0" * 64)) is False
        return
    for name in ("rt", "bridge"):
        (tmp_path / name).write_bytes(b"x")
    monkeypatch.setattr(handwriting_page, "_phone", None)
    try:
        assert page_segmenter.configure(tmp_path / "rt", tmp_path / "bridge", GRAPH, object, (tmp_path / "r.ort", "a" * 64))
        config = handwriting_page.manuscript_config()
        assert config.segmenter_model == GRAPH / "segmenter.ort"
        assert config.segmenter_sha256 == json.loads((GRAPH / "pins.json").read_bytes())["model_sha256"]
        assert config.reader_sha256 == "a" * 64
        assert getattr(handwriting_page._phone, "segmenter_height", page_segmenter.HEIGHT) == page_segmenter.HEIGHT
        assert page_segmenter.configure(tmp_path / "missing", tmp_path / "bridge", GRAPH, object, (tmp_path / "r", "0" * 64)) is False
    finally:
        handwriting_page.register_phone_runtime(None)


def test_page_reader_reads_one_width_view_and_leaves_the_line_reader_alone():
    from heocr_mobile import handwriting

    class Reader:
        scales = (1.0, 0.9, 1.1)

    line = Reader()
    page = handwriting.page_reader(line)
    assert page.scales == (1.0,) and line.scales == (1.0, 0.9, 1.1) and page is not line
