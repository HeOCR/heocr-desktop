"""The phones' table models: graph pins, runtime operators, the native session wrappers and the cell reader hook."""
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


# The table cell reader (heocr-reader-table), which heocr 0.4.17 downloads on the desktop and the phones bundle.

READER_PIN = json.loads((GRAPH / "pins.json").read_bytes())["table_reader"]


def test_cell_reader_graph_matches_its_pins_and_metadata():
    pins = json.loads((GRAPH / "pins.json").read_bytes())
    assert hashlib.sha256((GRAPH / "table_reader.ort").read_bytes()).hexdigest() == READER_PIN["model_sha256"]
    # The float16 weights stay as released: the APK check allows 16 MB compressed for this graph.
    assert (GRAPH / "table_reader.ort").stat().st_size < 17_500_000
    assert READER_PIN["heocr_name"] == "heocr_lines_table" and READER_PIN["optimization_level"] == "disable"
    models = pytest.importorskip("heocr.models")
    released = getattr(models, "TABLE_LINE_READER", None)
    if released is not None:  # heocr 0.4.17 and later: the graph is a copy of heocr's pinned reader
        assert (READER_PIN["source_onnx_sha256"], READER_PIN["source_revision"]) == (released.sha256, released.hf_revision)
    ort = pytest.importorskip("onnxruntime")
    session = ort.InferenceSession(str(GRAPH / "table_reader.ort"), providers=["CPUExecutionProvider"])
    metadata = session.get_modelmeta().custom_metadata_map
    assert metadata["heocr.crnn.schema"] == "heocr.crnn.line.v1"
    assert json.loads(metadata["heocr.crnn.alphabet"]) == list(READER_PIN["alphabet"])
    assert int(metadata["heocr.crnn.height"]) == READER_PIN["height"]
    assert float(metadata["heocr.crnn.min_confidence"]) == READER_PIN["min_confidence"]
    image, = session.get_inputs()
    logits, = session.get_outputs()
    assert (image.name, image.shape[:3], logits.name, logits.shape[2]) == (
        "image", [1, 1, READER_PIN["height"]], "logits", len(READER_PIN["alphabet"]) + 1)
    assert pins["onnxruntime_version"] == ort.__version__ or ort.__version__ < pins["onnxruntime_version"]
    for name in ("LICENSE", "NOTICE", "CREDITS"):
        assert (GRAPH / f"table_reader-{name}.txt").is_file()
    assert (GRAPH / "table_reader-NOTICE.txt").read_text("utf-8").startswith("heocr-reader-table v1.0")


def test_runtime_config_has_the_cell_reader_operators():
    config = (ROOT / "android/ort-min/configs/student.required_operators_and_types.config").read_text("utf-8")
    for needed in ('Cast{"inputs": {"0": ["MLFloat16", ', 'Split{"inputs": {"0": ["float"]}}',
                   'Sqrt{"inputs": {"0": ["float"]}}', "Squeeze", 'LayerNormalization', 'Erf'):
        assert needed in config


@pytest.fixture
def heocr_reader(monkeypatch):
    """heocr's table hook and pin as 0.4.17 has them, whichever heocr the tests run with."""
    from heocr import models
    from heocr.ocr import crnn

    calls = []

    def table_document(doc, engine):
        calls.append(doc._ocr_engines.get(("line_reader", "heocr_lines_table")))
        return doc

    monkeypatch.setattr(models, "TABLE_LINE_READER", type("Released", (), {
        "sha256": READER_PIN["source_onnx_sha256"], "name": "heocr_lines_table"}), raising=False)
    monkeypatch.setattr(crnn, "table_document", table_document, raising=False)
    return crnn, calls


def reader_install(tmp_path, source_pin=READER_PIN["source_onnx_sha256"]):
    tmp_path.mkdir(parents=True, exist_ok=True)
    runtime, bridge, resources = fake_install(tmp_path, scantables.SHA256)
    (resources / "table_reader.ort").write_bytes(b"invented reader graph")
    pins = json.loads((resources / "pins.json").read_bytes())
    pins["onnxruntime_version"] = "1.32.0"
    pins["table_reader"] = {**READER_PIN, "source_onnx_sha256": source_pin,
                            "model_sha256": hashlib.sha256(b"invented reader graph").hexdigest()}
    (resources / "pins.json").write_text(json.dumps(pins))
    return runtime, bridge, resources


class Doc:
    def __init__(self, **settings):
        self._ocr_settings = {"line_reader": True, **settings}
        self._ocr_engines = {}


MODERN = type("Engine", (), {"lang": "heocr_modern_measured"})()


def test_cell_reader_is_handed_to_heocr_only_where_it_reads_tables(tmp_path, monkeypatch, heocr_reader):
    crnn, calls = heocr_reader
    loaded = []
    monkeypatch.setattr(tables, "TableReader", lambda *args: loaded.append(args) or "bundled reader")
    assert tables.configure_reader(*reader_install(tmp_path)) is True
    crnn.table_document(Doc(), MODERN)
    crnn.table_document(Doc(), MODERN)
    crnn.table_document(Doc(), type("Engine", (), {"lang": "heb"})())
    crnn.table_document(Doc(line_reader=False), MODERN)
    crnn.table_document(Doc(crnn_model="another.onnx"), MODERN)
    assert calls == ["bundled reader", "bundled reader", None, None, None]
    assert len(loaded) == 1  # one graph for the app's lifetime
    # Configured twice (the iPhone and Android prepare steps may both run in tests): still one wrapper.
    assert tables.configure_reader(*reader_install(tmp_path / "again")) is True
    crnn.table_document(Doc(), MODERN)
    assert calls[-1] == "bundled reader" and crnn.table_document.__wrapped__.__name__ == "table_document"
    assert not hasattr(crnn.table_document.__wrapped__, "__wrapped__")


def test_cell_reader_that_fails_to_open_leaves_heocr_without_it(tmp_path, monkeypatch, heocr_reader):
    crnn, calls = heocr_reader

    def broken(*args):
        raise RuntimeError("cannot open")

    monkeypatch.setattr(tables, "TableReader", broken)
    assert tables.configure_reader(*reader_install(tmp_path)) is True
    crnn.table_document(Doc(), MODERN)
    assert calls == [None]


def test_cell_reader_needs_heocr_pinned_to_the_same_reader(tmp_path, monkeypatch, heocr_reader):
    crnn, _ = heocr_reader
    hook = crnn.table_document
    assert tables.configure_reader(*reader_install(tmp_path, "0" * 64)) is False
    assert crnn.table_document is hook
    from heocr import models
    monkeypatch.delattr(models, "TABLE_LINE_READER")  # heocr 0.4.16 and older
    assert tables.configure_reader(*reader_install(tmp_path / "old")) is False
    assert tables.configure_reader(tmp_path / "missing.so", tmp_path / "missing.so", GRAPH) is False


def test_cell_reader_runs_heocr_decoding_on_the_bridge(tmp_path, monkeypatch):
    from PIL import Image

    alphabet = READER_PIN["alphabet"]

    class Bridge(FakeBridge):
        def run(self, session, n_in, in_names, in_data, in_shapes, in_ranks, n_out, out_names, out_data,
                out_shapes, out_ranks, error, size):
            shape = tuple(out_shapes[:3])
            self.calls.append((tuple(in_shapes[:4]), shape))
            logits = np.full(shape, -10.0, dtype=np.float32)
            logits[0, :, 0] = 10.0
            logits[0, 1, alphabet.index("1") + 1] = 20.0
            logits[0, 3, alphabet.index("2") + 1] = 20.0
            (ctypes.c_float * logits.size).from_address(out_data[0])[:] = logits.ravel().tolist()
            return 0

    bridge = Bridge()
    monkeypatch.setattr(tables.ctypes, "CDLL", lambda path: bridge)
    runtime, native, resources = reader_install(tmp_path)
    pin = {**json.loads((resources / "pins.json").read_bytes())["table_reader"], "onnxruntime_version": "1.32.0"}
    reader = tables.TableReader(runtime, native, resources / "table_reader.ort", pin)
    assert reader.recognize_many([Image.new("L", (90, 30), 255)]) == ["12"]
    (image, logits), = bridge.calls
    assert image[:3] == (1, 1, 48) and logits == (1, image[3] // 4, len(alphabet) + 1)
    with pytest.raises(ValueError):
        reader._session.run(["logits"], {"image": np.zeros((2, 1, 48, 64), np.float32)})
    (resources / "table_reader.ort").write_bytes(b"another graph")
    with pytest.raises(ValueError):
        tables.TableReader(runtime, native, resources / "table_reader.ort", pin)
