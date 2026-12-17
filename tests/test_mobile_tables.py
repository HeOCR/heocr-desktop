"""The phones' scan-table detector: its graph pins, runtime operators and the native session wrapper."""
import ctypes
import hashlib
import json
from pathlib import Path

import numpy as np
import pytest
from heocr.pdf import scantables

from heocr_mobile import tables

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / "android" / "tables"


@pytest.fixture
def detector(monkeypatch):
    # configure() replaces these module attributes; put heocr's own back after each test.
    monkeypatch.setattr(scantables, "available", scantables.available)
    monkeypatch.setattr(scantables, "_session", scantables._session)


def test_graph_matches_its_pins_and_the_released_detector():
    pins = json.loads((GRAPH / "pins.json").read_bytes())
    assert hashlib.sha256((GRAPH / "scan_tables.ort").read_bytes()).hexdigest() == pins["model_sha256"]
    # The app's heocr pin ships this detector. A new detector needs a new ORT copy before the phones use it.
    assert pins["source_onnx_sha256"] == scantables.SHA256
    assert pins["name"] == scantables.NAME
    handwriting = json.loads((ROOT / "android/handwriting/pins.json").read_bytes())
    for key in ("format", "onnxruntime_version", "onnxruntime_commit"):
        assert pins[key] == handwriting[key]
    assert (GRAPH / "NOTICE").read_text("utf-8").startswith("HeOCR scan-table detector v1.3")


def test_runtime_config_has_the_detector_operators():
    config = (ROOT / "android/ort-min/configs/student.required_operators_and_types.config").read_text("utf-8")
    for needed in ('QLinearConv{"inputs": {"0": ["int8_t"]}}', 'Sigmoid{"inputs": {"0": ["float"]}}',
                   'Gemm{"inputs": {"0": ["float"]}}', 'QuantizeLinear{"outputs": {"0": ["int8_t", "uint8_t"]}}',
                   'DequantizeLinear{"inputs": {"0": ["int32_t", "int8_t", "uint8_t"]}}'):
        assert needed in config


def test_missing_native_files_turn_the_detector_off(tmp_path, detector):
    assert tables.configure(tmp_path / "libonnxruntime.so", tmp_path / "libbridge.so", GRAPH) is False
    assert scantables.available() is False


def fake_install(tmp_path, source_pin):
    runtime, bridge = tmp_path / "libonnxruntime.so", tmp_path / "libbridge.so"
    runtime.write_bytes(b"")
    bridge.write_bytes(b"")
    resources = tmp_path / "tables"
    resources.mkdir()
    graph = resources / "scan_tables.ort"
    graph.write_bytes(b"invented graph")
    (resources / "pins.json").write_text(json.dumps({
        "name": scantables.NAME, "source_onnx_sha256": source_pin,
        "model_sha256": hashlib.sha256(graph.read_bytes()).hexdigest()}))
    return runtime, bridge, resources


def test_another_detector_pin_turns_it_off(tmp_path, detector):
    assert tables.configure(*fake_install(tmp_path, "0" * 64)) is False
    assert scantables.available() is False


class FakeBridge:
    """Stands in for the native bridge: records the packed shapes and fills each output with its index."""

    def __init__(self):
        self.calls = []
        self.heocr_hw_open = lambda path, error, size: 1
        self.heocr_hw_close = lambda session: None
        self.heocr_ort_run = lambda *args: self.run(*args)

    def run(self, session, n_in, in_names, in_data, in_shapes, in_ranks, n_out, out_names, out_data,
            out_shapes, out_ranks, error, size):
        def unpack(names, shapes, ranks, count):
            result, offset = [], 0
            for i in range(count):
                shape = tuple(shapes[offset:offset + ranks[i]])
                offset += ranks[i]
                result.append((names[i].decode(), shape))
            return result

        inputs, outputs = unpack(in_names, in_shapes, in_ranks, n_in), unpack(out_names, out_shapes, out_ranks, n_out)
        self.calls.append((inputs, outputs))
        for i, (_, shape) in enumerate(outputs):
            count = int(np.prod(shape))
            (ctypes.c_float * count).from_address(out_data[i])[:] = [float(i)] * count
        return 0


def test_configured_session_packs_shapes_and_serves_only_the_pinned_detector(tmp_path, monkeypatch, detector):
    bridge = FakeBridge()
    monkeypatch.setattr(tables.ctypes, "CDLL", lambda path: bridge)
    assert tables.configure(*fake_install(tmp_path, scantables.SHA256)) is True
    with pytest.raises(ValueError):
        scantables._session(str(tmp_path / "another.onnx"))
    session = scantables._session(scantables.PATH)
    ink = np.zeros((1, 1, scantables.HEIGHT, scantables.WIDTH), dtype=np.float32)
    heat, boxes = session.run(["center_logits", "box_ltrb"], {"page_ink": ink,
                                                               "pair_features": np.zeros((2, 68), np.float32)})
    rows, cols = scantables.HEIGHT // scantables.STRIDE, scantables.WIDTH // scantables.STRIDE
    assert heat.shape == (1, 1, rows, cols) and (heat == 0).all()
    assert boxes.shape == (1, 4, rows, cols) and (boxes == 1).all()
    assert bridge.calls == [(
        [("page_ink", (1, 1, scantables.HEIGHT, scantables.WIDTH)), ("pair_features", (2, 68))],
        [("center_logits", (1, 1, rows, cols)), ("box_ltrb", (1, 4, rows, cols))],
    )]
    links, = session.run(["continuation_logit"], {"page_ink": ink, "pair_features": np.ones((3, 68), np.float64)})
    assert links.shape == (3, 1)
    with pytest.raises(ValueError):
        session.run(["logits"], {"page_ink": ink, "pair_features": np.zeros((1, 68), np.float32)})
    with pytest.raises(ValueError):
        session.run(None, {"page_ink": ink})


def test_graph_pin_checked_before_the_bridge_opens(tmp_path, monkeypatch, detector):
    monkeypatch.setattr(tables.ctypes, "CDLL", lambda path: pytest.fail("opened a graph that differs from its pin"))
    runtime, bridge, resources = fake_install(tmp_path, scantables.SHA256)
    (resources / "scan_tables.ort").write_bytes(b"another graph")
    assert tables.configure(runtime, bridge, resources) is True
    with pytest.raises(ValueError):
        scantables._session(scantables.PATH)
