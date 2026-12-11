"""Run the packaged ORT reader through heocr's opt-in line fallback."""

from PIL import Image, ImageDraw, ImageOps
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
    # Simulate a photo of an invented handwritten שלום line with uneven lighting.
    path = tmp_path / "invented-handwriting.jpg"
    lighting = Image.linear_gradient("L").rotate(90).resize((384, 64))
    image = ImageOps.colorize(lighting, "#aea69b", "#fcf8ec")
    draw = ImageDraw.Draw(image)
    strokes = (
        ((326, 23), (333, 43), (346, 45), (360, 35), (367, 21)),
        ((342, 22), (350, 36), (346, 44)),
        ((298, 12), (298, 29), (321, 28), (311, 46)),
        ((278, 24), (287, 26), (284, 43)),
        ((268, 29), (265, 44), (243, 46), (245, 28), (260, 26), (268, 29)),
    )
    for stroke in strokes:
        draw.line(stroke, fill="#322c26", width=3, joint="curve")
    image.rotate(-3, fillcolor="#dfd7cc").save(path, quality=88)
    # Check native model creation directly before heocr's fallback can handle an error.
    factory, _ = engine._mobile_handwriting
    reader = factory()
    with Image.open(path) as photo:
        text, confidence = reader.read(photo)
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
