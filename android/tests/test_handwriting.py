"""Run the packaged ORT reader through Android's default print-first fallback."""

from PIL import Image, ImageDraw, ImageOps
from heocr.ocr import handwriting_lines

from heocr_desktop import engine
from heocr_mobile import device, preferences, screens


def test_packaged_handwriting_fallback(tmp_path, monkeypatch):
    device.prepare()
    assert engine.mobile_handwriting_available()
    choices = preferences.read_choices(tmp_path, android=True)
    assert choices.handwriting and not choices.handwriting_auto_line
    options = screens.settings(screens.strings("en"), "en", choices, device.model_files(), 10_000_000, 0, True)
    assert 'heocr:set-handwriting?value=on" role="radio" aria-checked="true"' in options
    assert 'heocr:set-handwriting?value=off" role="radio" aria-checked="false"' in options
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
    factory, pin = engine._mobile_handwriting
    assert pin == "5f43e0ddb603a82d303202b3aa5e7a8efee45b673ce0514b61e6842b4899c9fc"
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
    on = engine.convert(path, **choices.engine_options(), handwriting_lines=choices.handwriting,
                        handwriting_auto_line=choices.handwriting_auto_line)
    assert component not in off.doc.components
    assert on.doc.components.get(component) == f"sha256:{pin}", (on.doc.flags, on.doc.pages[0].signals)
    assert on.doc.pages[0].signals["handwriting_lines"]["reason"] == "line_crop_weak"
    assert not any("handwriting_reader_failed" in page.flags for page in on.doc.pages)


def test_packaged_handwriting_first(tmp_path):
    device.prepare()
    if not engine.supports_auto_line():
        return
    choices = preferences.Choices(handwriting=True, handwriting_auto_line=True)
    options = screens.settings(screens.strings("he"), "he", choices, device.model_files(), 0, 0, False)
    assert 'heocr:set-handwriting?value=auto" role="radio" aria-checked="true"' in options
    image = Image.new("L", (512, 64), 255)
    draw = ImageDraw.Draw(image)
    for x in range(20, 490, 22):
        draw.line([(x, 20), (x + 8, 44), (x + 12, 24)], fill=0, width=3)
    path = tmp_path / "crop.png"
    image.save(path)
    result = engine.convert(path, **choices.engine_options(), handwriting_lines=True, handwriting_auto_line=True)
    assert "handwriting_reader:heocr-android-int8" in result.doc.components
    assert result.doc.pages[0].signals["handwriting_auto_line"]["chosen"]
