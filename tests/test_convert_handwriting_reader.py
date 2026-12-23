"""The checks around a new phone handwriting graph. The conversion itself needs onnx and runs by hand."""
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    import convert_handwriting_reader as tool
finally:
    sys.path.pop(0)

NEEDED = 'ai.onnx;13;Cast{"inputs": {"0": ["int32_t"]}, "outputs": {"0": ["float"]}},Erf,Unsqueeze\nai.onnx;14;Reshape'


def test_the_apps_runtime_covers_a_student_like_todays():
    built = tool.operators(tool.CONFIG.read_text("utf-8"))
    assert ("ai.onnx", "14", "LSTM") in built and ("ai.onnx", "13", "Unsqueeze") in built
    assert built["ai.onnx", "13", "Cast"]["outputs", "0"] == {"float"}
    assert tool.missing_operators(tool.operators(NEEDED), built) == []


@pytest.mark.parametrize("line, gap", [
    ("com.microsoft;1;Gelu", "com.microsoft;1;Gelu"),
    ("ai.onnx;18;Split", "ai.onnx;18;Split"),
    ('ai.onnx;13;Erf,Softmax{"inputs": {"0": ["MLFloat16", "float"]}}', "ai.onnx;13;Softmax inputs 0: MLFloat16"),
])
def test_an_operator_the_runtime_lacks_is_named(line, gap):
    built = tool.operators(tool.CONFIG.read_text("utf-8"))
    assert tool.missing_operators(tool.operators(line), built) == [gap]


def test_a_student_with_other_characters_is_refused(tmp_path):
    from heocr.models import bundled_dir

    pins = json.loads((tool.ROOT / "android/handwriting/pins.json").read_bytes())
    characters = json.loads((bundled_dir() / "heocr_lines_handwriting.alphabet.json").read_bytes())
    path = tmp_path / "alphabet.json"
    path.write_text(json.dumps(characters), "utf-8")
    assert tool.check_alphabet(path, pins) == 55
    path.write_text(json.dumps([*characters[:-1], "\u20bf"]), "utf-8")  # as many characters, one of them another
    with pytest.raises(ValueError, match="alphabet differs"):
        tool.check_alphabet(path, pins)


def apps(root):
    for platform in ("android", "ios"):
        folder = root / platform / "handwriting"
        folder.mkdir(parents=True)
        (folder / "reader.ort").write_bytes(b"old")
        (folder / "pins.json").write_text(json.dumps({"alphabet_sha256": "a", "source_onnx_sha256": "s", "model_sha256": "m"}))


def test_only_the_converted_file_is_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    apps(tmp_path)
    made = tmp_path / "made"
    made.mkdir()
    (made / "reader.ort").write_bytes(b"new")
    pins = {"alphabet_sha256": "a", "source_onnx_sha256": "t", "model_sha256": hashlib.sha256(b"new").hexdigest()}
    (made / "pins.json").write_text(json.dumps(pins))
    assert "android/handwriting/NOTICE" in tool.install(made, ["android"])
    assert (tmp_path / "android/handwriting/reader.ort").read_bytes() == b"new"
    assert (tmp_path / "ios/handwriting/reader.ort").read_bytes() == b"old"
    (made / "reader.ort").write_bytes(b"converted again")
    with pytest.raises(ValueError, match="not the file"):
        tool.install(made, ["ios"])
    (made / "reader.ort").write_bytes(b"new")
    (made / "pins.json").write_text(json.dumps(pins | {"alphabet_sha256": "b"}))
    with pytest.raises(ValueError, match="alphabet"):
        tool.install(made, ["ios"])
    assert (tmp_path / "ios/handwriting/reader.ort").read_bytes() == b"old"
