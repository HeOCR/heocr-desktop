"""Offline Android/iPhone settings, model pins and HeOCR routing."""
import ctypes
import hashlib
import json
import shutil
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import heocr
import numpy as np
import pytest
from PIL import Image, ImageDraw
from heocr.models import bundled_dir
from heocr.ocr import handwriting_lines, tesseract
from heocr.ocr.bidi import display

from heocr_desktop import engine, models
from heocr_mobile import handwriting, ios_tesseract, preferences, screens

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("platform, expected_size, expected_pin", [
    ("android", 7_788_280, "49e6658d2e445a0039b2d8392366a6089210a3acfa992d8c0ef242d9af96a407"),
    ("ios", 8_054_968, "28775dc92a94c50fbdeaec26148920435533af69a356779abc680541487248b9"),
])
def test_platform_graph_and_released_decoder(platform, expected_size, expected_pin):
    directory = ROOT / platform / "handwriting"
    pins = json.loads((directory / "pins.json").read_bytes())
    graph = directory / "reader.ort"
    if platform == "android":
        assert graph.stat().st_size <= 8_000_000
        assert pins["source_onnx_sha256"] == "69533587daabe4a47a522c4ef29e09fe48daedf054961b9d819b261010ac9b73"
    assert graph.stat().st_size == expected_size
    assert hashlib.sha256(graph.read_bytes()).hexdigest() == pins["model_sha256"] == expected_pin
    # heocr's own priors may change with its desktop reader; the phones keep the ones their graphs were tested with.
    for key, asset in (("alphabet", bundled_dir() / "heocr_lines_handwriting.alphabet.json"),
                       ("priors", directory / "priors.json.gz")):
        assert hashlib.sha256(asset.read_bytes()).hexdigest() == pins[f"{key}_sha256"]


def test_mobile_runtime_pins_stay_in_sync():
    android, ios = (json.loads((ROOT / platform / "handwriting/pins.json").read_bytes())
                    for platform in ("android", "ios"))
    for key in ("format", "onnxruntime_version", "onnxruntime_commit"):
        assert android[key] == ios[key]


@pytest.mark.parametrize("platform, variant", [("android", "v1.4A QAT"), ("ios", "v1.0")])
def test_mobile_provenance(monkeypatch, platform, variant):
    pin = json.loads((ROOT / platform / "handwriting/pins.json").read_bytes())["model_sha256"]
    doc = SimpleNamespace(components={})
    monkeypatch.setattr(engine.sys, "platform", platform)
    engine._attach_mobile_handwriting(doc, (lambda: SimpleNamespace(read=lambda image: ("", 0.0)), pin))
    assert doc._handwriting_lines_tool == f"heocr-reader-handwriting-mobile {variant} INT8"
    assert not doc.components
    doc._handwriting_lines_reader.read(None)
    assert doc.components == {f"handwriting_reader:heocr-{platform}-int8": f"sha256:{pin}"}


@pytest.mark.parametrize("lang", ["he", "en"])
def test_android_default_and_platform_isolation(tmp_path, lang, monkeypatch):
    monkeypatch.setattr(engine, "supports_auto_line", lambda: True)
    default = preferences.read_choices(tmp_path, android=True)
    assert default == preferences.Choices(handwriting=True)
    assert preferences.read_choices(tmp_path, android=False) == preferences.Choices()
    assert not (tmp_path / "reading.json").exists()
    options = screens.settings(screens.strings(lang), lang, default, [("handwriting", 7_788_280)], 0, 0, False)
    assert 'set-handwriting?value=on" role="radio" aria-checked="true"' in options
    for saved in (preferences.Choices(), default, replace(default, handwriting_auto_line=True)):
        preferences.save_choices(tmp_path, saved)
        assert preferences.read_choices(tmp_path, android=True) == saved


@pytest.mark.parametrize("state,enabled", [
    ('{"kind":"pointed"}', True),
    ('{"handwriting":true}', True),
    ('{"handwriting":false}', False),
    ('{"handwriting":false,"handwriting_auto_line":true}', False),
    ('{"handwriting_auto_line":true}', True),
    ('invalid', True),
])
def test_android_upgrade_respects_previous_choice(tmp_path, state, enabled):
    (tmp_path / "reading.json").write_text(state, encoding="utf-8")
    choice = preferences.read_choices(tmp_path, android=True)
    assert choice.handwriting is enabled
    assert not choice.handwriting_auto_line
    if "pointed" in state:
        assert choice.kind == "pointed"


@pytest.mark.parametrize("lang", ["he", "en"])
def test_handwriting_order(tmp_path, monkeypatch, lang):
    def menu(choices, installed=True):
        files = [("handwriting", 7_788_280)] if installed else []
        return screens.settings(screens.strings(lang), lang, choices, files, 0, 0, False)

    (tmp_path / "reading.json").write_text('{"handwriting":true}')
    previous = preferences.read_choices(tmp_path)
    assert previous == preferences.Choices(handwriting=True)
    first = replace(previous, handwriting_auto_line=True)
    preferences.save_choices(tmp_path, first)
    assert preferences.read_choices(tmp_path) == first
    monkeypatch.setattr(engine, "supports_auto_line", lambda: True)
    selected = '" role="radio" aria-checked="true"'
    assert "set-handwriting?value=on" + selected in menu(previous)
    assert "set-handwriting?value=auto" + selected in menu(first)
    assert "set-handwriting" not in menu(first, installed=False)
    for choice in (replace(first, language="heb+eng"), replace(first, kind="pointed")):
        assert "set-handwriting?value=auto" not in menu(choice)
        assert "set-handwriting?value=on" + selected in menu(choice)
    monkeypatch.setattr(engine, "supports_auto_line", lambda: False)
    assert "set-handwriting?value=auto" not in menu(first)
    assert "set-handwriting?value=on" + selected in menu(first)


def test_ios_runner(monkeypatch):
    native = Mock()
    install = Mock()
    monkeypatch.setattr(ios_tesseract, "NativeTesseract", lambda path: native)
    monkeypatch.setattr(tesseract, "_run", None)
    monkeypatch.setattr(ios_tesseract, "PINNED_VERSION", "0.4.15")
    monkeypatch.setattr(heocr, "__version__", "0.4.15")
    ios_tesseract.install("local")
    assert tesseract._run is native.run
    monkeypatch.setattr(tesseract, "set_runner", install, raising=False)
    monkeypatch.setattr(heocr, "__version__", "0.4.16")
    ios_tesseract.install("local")
    install.assert_called_once_with(native.run)
    monkeypatch.setattr(heocr, "__version__", "unknown")
    with pytest.raises(RuntimeError):
        ios_tesseract.install("local")


@pytest.mark.skipif(not engine.supports_auto_line(), reason="requires HeOCR 0.4.16")
@pytest.mark.parametrize("text", ["שלום", ""])
def test_mobile_first_pass(tmp_path, monkeypatch, text):
    # Use the engine's actual single-band gate on an invented crop.
    image = Image.new("L", (512, 64), 255)
    draw = ImageDraw.Draw(image)
    for x in range(20, 490, 22):
        draw.line([(x, 20), (x + 8, 44), (x + 12, 24)], fill=0, width=3)
    path = tmp_path / "crop.png"
    image.save(path)
    calls = []

    def read(frame):
        calls.append(frame.size)
        return text, 0.9

    from heocr.ocr import line_crop

    # The print route should be reached exactly when the initial read is empty.
    print_route = Mock(wraps=line_crop.accepts_settings)
    monkeypatch.setattr(line_crop, "accepts_settings", print_route)
    monkeypatch.setattr(engine, "tesseract_path", lambda: tmp_path / "tesseract")
    monkeypatch.setattr(engine, "_mobile_handwriting", None)
    monkeypatch.setattr(handwriting_lines, "enabled", handwriting_lines.enabled)
    monkeypatch.setattr(handwriting_lines, "_heocr_mobile_hooked", False, raising=False)
    engine.configure_mobile_handwriting(lambda: SimpleNamespace(read=read), "a" * 64)
    result = engine.convert(path, model=models.DEFAULT, handwriting_lines=True, handwriting_auto_line=True)
    assert calls[0] == image.size
    assert print_route.called == (not text)
    assert result.doc.options["ocr"]["handwriting_auto_line"]
    assert "handwriting_reader:heocr-android-int8" in result.doc.components
    if text:
        assert result.doc.text.strip() == text
        assert result.doc.blocks[0].tool == "heocr-reader-handwriting-mobile v1.4A QAT INT8"
        assert result.doc.pages[0].signals["handwriting_auto_line"]["chosen"]
    else:
        assert not result.doc.text.strip()
        assert not result.doc.pages[0].signals.get("handwriting_auto_line", {}).get("chosen")
    assert engine._hook_state.mobile_handwriting is None


@pytest.mark.parametrize("platform", ["android", "ios"])
@pytest.mark.parametrize("text", [
    "שלום לכולם.",
    "מה שלומך היום?",
    "נשאר לשלם 3806 שקל עד 13.10.2026",
    "חדר 109, קומה 1",
    "3 ילדים באו.",
    "שלום לכולם",
])
def test_signs_and_numbers_stay_at_their_end_of_the_line(monkeypatch, tmp_path, platform, text):
    """The whole phone reader but its network: the characters as seen on paper go in as scores, the written text comes out."""
    seen = display(text)
    chars = ["", *json.loads((bundled_dir() / "heocr_lines_handwriting.alphabet.json").read_bytes())]

    def run(session, pixels, width, scores, error, size):
        frames = np.full((width // 4, len(chars)), -20, dtype=np.float32)
        frames[:, 0] = -0.01
        for i, char in enumerate(seen):
            frames[2 * i + 1, 0], frames[2 * i + 1, chars.index(char)] = -20, -0.01
        ctypes.memmove(scores, frames.ctypes.data, frames.nbytes)
        return 0

    native = Mock()
    native.heocr_hw_open.return_value = 1
    native.heocr_hw_run.side_effect = run
    monkeypatch.setattr(handwriting.ctypes, "CDLL", lambda path: native)
    directory = ROOT / platform / "handwriting"
    pins = json.loads((directory / "pins.json").read_bytes())
    # A heocr whose own decoder priors are other ones, as when its desktop reader changes: the phones never read them.
    engine_models = tmp_path / "models_data"
    engine_models.mkdir()
    shutil.copy(bundled_dir() / "heocr_lines_handwriting.alphabet.json", engine_models)
    (engine_models / "heocr_lines_handwriting.priors.json.gz").write_bytes(b"another reader's priors")
    reader = handwriting.MobileReader(Path("runtime"), Path("bridge"), directory, pins["model_sha256"],
                                      pins["alphabet_sha256"], pins["priors_sha256"], engine_models)
    line = Image.new("L", (1200, 64), 255)
    assert reader.read(line)[0] == text
    assert handwriting.page_reader(reader).read(line)[0] == text
