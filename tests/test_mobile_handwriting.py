"""Offline Android/iPhone settings, model pins and HeOCR routing."""
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import heocr
import pytest
from PIL import Image, ImageDraw
from heocr.models import bundled_dir
from heocr.ocr import handwriting_lines, tesseract

from heocr_desktop import engine, models
from heocr_mobile import ios_tesseract, preferences, screens

ROOT = Path(__file__).resolve().parents[1]


def test_same_mobile_graph_and_released_decoder():
    pins = json.loads((ROOT / "android/handwriting/pins.json").read_bytes())
    for platform in ("android", "ios"):
        directory = ROOT / platform / "handwriting"
        assert json.loads((directory / "pins.json").read_bytes()) == pins
        assert hashlib.sha256((directory / "reader.ort").read_bytes()).hexdigest() == pins["model_sha256"]
    for key, suffix in (("alphabet", "alphabet.json"), ("priors", "priors.json.gz")):
        asset = bundled_dir() / f"heocr_lines_handwriting.{suffix}"
        assert hashlib.sha256(asset.read_bytes()).hexdigest() == pins[f"{key}_sha256"]


@pytest.mark.parametrize("lang", ["he", "en"])
def test_handwriting_order(tmp_path, monkeypatch, lang):
    def menu(choices, installed=True):
        files = [("handwriting", 8054968)] if installed else []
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
        assert result.doc.blocks[0].tool == "heocr-reader-handwriting-mobile v1.0 INT8"
        assert result.doc.pages[0].signals["handwriting_auto_line"]["chosen"]
    else:
        assert not result.doc.text.strip()
        assert not result.doc.pages[0].signals.get("handwriting_auto_line", {}).get("chosen")
    assert engine._hook_state.mobile_handwriting is None
