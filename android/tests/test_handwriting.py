"""Run the packaged ORT reader through heocr's opt-in line fallback."""

from PIL import Image, ImageDraw
from heocr.ocr import handwriting_lines

from heocr_desktop import engine
from heocr_mobile import device, preferences, screens


def test_packaged_handwriting_fallback(tmp_path, monkeypatch):
    device.prepare()
    assert engine.mobile_handwriting_available()
    options = screens.settings(screens.strings("en"), "en", preferences.Choices(),
                               device.model_files(), 10_000_000, 0, True)
    assert 'heocr:set-handwriting?value=on' in options
    assert 'heocr:set-handwriting?value=off" role="radio" aria-checked="true"' in options
    # Ink marks on one line exercise the weak print path without using any corpus image.
    path = tmp_path / "invented-line.png"
    image = Image.new("RGB", (480, 64), "white")
    draw = ImageDraw.Draw(image)
    for x in range(30, 450, 28):
        draw.line((x, 40, x + 7, 18, x + 14, 41, x + 18, 24), fill="black", width=3)
    image.save(path)
    # Check native model creation directly before heocr's fallback can handle an error.
    factory, _ = engine._mobile_handwriting
    reader = factory()
    text, confidence = reader.read(image)
    assert isinstance(text, str) and 0 <= confidence <= 1
    # Supply a weak single-line decision independently of Tesseract's fixture reading.
    # Keep the released fallback, decoder and native inference on their normal paths.
    monkeypatch.setattr(handwriting_lines, "_one_line",
                        lambda *_: {"reason": "line_crop_weak", "weak": True, "print_score": 0.0})
    component = "handwriting_reader:heocr-android-int8"
    off = engine.convert(path, handwriting_lines=False)
    on = engine.convert(path, handwriting_lines=True)
    assert component not in off.doc.components
    assert component in on.doc.components, (on.doc.flags, on.doc.pages[0].signals)
    assert on.doc.pages[0].signals["handwriting_lines"]["reason"] == "line_crop_weak"
    assert not any("handwriting_reader_failed" in page.flags for page in on.doc.pages)
