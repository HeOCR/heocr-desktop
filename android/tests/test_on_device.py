"""On the phone (the Android emulator in CI): the bundled Tesseract runs, the network is refused by
Android itself, and every fixture reads as on the desktop (``heocr_desktop.smoke``).

The fixtures (invented text only) are copied here from ``tests/fixtures`` by the CI job.
"""

import hashlib
import json
import socket
import subprocess
from collections import Counter
from importlib.metadata import version
from pathlib import Path

import pytest
from PIL import Image

from heocr_desktop import diagnostics, engine, exports, smoke
from heocr_mobile import device, view

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="module", autouse=True)
def prepared():
    device.prepare()


def test_bundled_tesseract_runs():
    exe = engine.tesseract_path()
    assert exe is not None and exe.is_file(), exe
    out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=60)
    print(out.stdout or out.stderr)
    assert "tesseract 5.5.3" in (out.stdout + out.stderr)
    assert "libcurl" not in out.stdout + out.stderr


def test_models_are_the_pinned_files():
    folder = engine.tessdata_path()
    info = json.loads((device.RESOURCES / "BUILD_INFO.json").read_text("utf-8"))
    for name, pin in info["tessdata"]["files"].items():
        assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == pin["sha256"], name



def test_preview_engine_and_modern_hebrew_model():
    from heocr.models import bundled_dir

    assert version("heocr") == "0.4.23"
    assert version("numpy") == "2.5.5"
    weights = bundled_dir() / "heocr_modern_measured.traineddata"
    assert hashlib.sha256(weights.read_bytes()).hexdigest() == (
        "17b957f3998d334efda3208bdd49e334e7c4d4da760291e73fec7b013d5ca680"
    )
    # The photo models (run with ncnn) and the scan-table detector (its pin; the phone runs an ORT copy).
    assert {path.stem for path in weights.parent.glob("*.onnx")} == {"ppocrv5_mobile_det", "orient-v1", "scan_tables"}
    result = engine.convert(FIXTURES / "garden-scan.jpg", model="modern")
    assert result.kind == "ok"
    assert "heocr_modern_measured" in view.ocr_models(result.doc)
    assert "הדקלים" in result.doc.text

def test_android_refuses_the_network():
    # No INTERNET permission in the manifest: the kernel refuses to create an internet socket.
    with pytest.raises(PermissionError):
        socket.socket(socket.AF_INET, socket.SOCK_STREAM)


def test_fixtures_read_as_on_the_desktop():
    code = smoke.run(str(FIXTURES), resources=device.RESOURCES, learned_photos=True)
    report = json.loads((FIXTURES / "smoke-report.json").read_text("utf-8"))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    assert code == 0 and report["ok"], report


# Byte-for-byte reference from the packaged desktop 0.4.7 engine with Modern print.
# The three photographs contain only the invented garden fixtures.
@pytest.mark.parametrize(("name", "expected_sha256"), [
    ("garden-photo.jpg", "3072dba5bc6cb3ee759b4076a0df4e0feee61e9bae13d1a1d8a32385154e5f12"),
    ("garden-photo-head.jpg", "83f15d987349ac78e9883e8e641eeb6800edbb999855b0560cfa8dbd43d8d25e"),
    ("garden-photo-side.jpg", "3fda23bffb6a26b30bce36ce204bd4d4c5fba44a3a75e79970ee28b3e1b4589e"),
])
def test_photo_text_matches_desktop(name, expected_sha256):
    result = engine.convert(FIXTURES / name, model="modern")
    assert result.kind == "ok"
    assert "ocr_photo_pieces" in result.doc.pages[0].flags
    assert "photo_detector:ppocrv5_mobile_det" in result.doc.components
    assert "orientation:orient-v1.onnx" in result.doc.components
    assert hashlib.sha256(result.doc.text.encode("utf-8")).hexdigest() == expected_sha256, result.doc.text


def test_a_heic_photo_is_decoded_upright_and_read(tmp_path):
    # garden-photo.jpg as a phone stores it: HEIC, the pixels on their side and a rotation in the file.
    photo = tmp_path / "incoming"
    photo.write_bytes((FIXTURES / "garden-photo.heic").read_bytes())
    device.make_readable(photo)
    with Image.open(photo) as image:
        assert (image.format, image.size, image.getexif().get(271)) == ("JPEG", (1760, 1443), "Invented")
    result = engine.convert(photo, model="modern")
    assert result.kind == "ok" and "הדקלים" in result.doc.text


def test_reads_with_bundled_stock_hebrew():
    result = engine.convert(FIXTURES / "garden-scan.png")
    assert result.kind == "ok"
    used = view.ocr_models(result.doc)
    assert "heb" in used and used <= {"heb", "eng"}, used
    assert "bundled_model_unavailable" not in result.doc.flags


ITEXT = FIXTURES / "itext-style.pdf"  # invented, generated in CI by scripts/make_itext_style_pdf.py


def test_picker_intent_carries_a_java_string_array():
    # Built for real, as "Open a file" builds it: a Python list there made the button fail silently.
    intent = device.open_document_intent()
    types = intent.getStringArrayExtra(device._jclass("android.content.Intent").EXTRA_MIME_TYPES)
    assert types is not None and [str(t) for t in types] == list(device.MIME_TYPES)


def _provider_uri(path):
    context = device._android_context()
    # Toga's camera and the app's outgoing file shares both use the installed package ID.
    authority = f"{context.getPackageName()}.fileprovider"
    FileProvider = device._jclass("androidx.core.content.FileProvider")
    return FileProvider.getUriForFile(context, authority, device._jclass("java.io.File")(str(path)))


def test_a_shared_document_is_copied_byte_for_byte(tmp_path):
    # The share path: a content URI from a provider (the app's own FileProvider here), copied in.
    context = device._android_context()
    shared = Path(str(context.getCacheDir().getAbsolutePath())) / "shared"
    shared.mkdir(parents=True, exist_ok=True)
    source = shared / "copy-test.pdf"
    source.write_bytes(ITEXT.read_bytes())
    uri = _provider_uri(source)
    assert device.declared_size(uri) == source.stat().st_size
    copied, size = device.copy_to(uri, tmp_path)
    assert size == source.stat().st_size and copied.read_bytes() == source.read_bytes()


def test_an_itext_style_bill_recovers_both_pages_from_the_text_layer():
    # The Linux PDFium substitute can drop unembedded Hebrew. Use the fixture's
    # source text so the reference also catches that loss on Android.
    expected = json.loads((FIXTURES / "itext-style.expected.json").read_text("utf-8"))
    updates = []
    result = engine.convert(ITEXT, report=updates.append)
    assert result.kind == "ok"
    got = diagnostics.page_structure(result.doc)
    assert [p["route"] for p in got] == ["text_layer", "text_layer"], got
    assert [p["images"] for p in got] == [1, 0]
    for page, source in enumerate(expected):
        text = " ".join(b.text or "" for b in result.doc.blocks if b.page == page)
        assert Counter(c for c in text if not c.isspace()) == Counter(
            c for c in source if not c.isspace()
        )
    assert "הסברים לחשבון" in result.doc.text
    assert "Garden office" in result.doc.text
    assert [(p.done, p.total) for p in updates if p.stage == "pages"] == [(0, 2), (1, 2)]
    assert updates[-1] == engine.Progress(done=2, total=2, stage="finishing")


def test_a_saved_web_page_is_read_on_the_phone():
    result = engine.convert(FIXTURES / "garden.source.html")
    assert result.kind == "ok" and "הדקלים" in result.doc.text


def test_the_clipboard_takes_text_up_to_the_apps_limit():
    device.copy_text("א" * device.CLIPBOARD_LIMIT)
    with pytest.raises(Exception, match="TransactionTooLarge"):  # noqa: B017 - a Java exception
        device.copy_text("א" * 1_000_000)


def test_save_intent_carries_its_file_name():
    Intent = device._jclass("android.content.Intent")
    intent = device.create_document_intent("garden.txt", "text/plain")
    assert str(intent.getAction()) == str(Intent.ACTION_CREATE_DOCUMENT)
    assert str(intent.getStringExtra(Intent.EXTRA_TITLE)) == "garden.txt" and str(intent.getType()) == "text/plain"


@pytest.mark.parametrize("name", ("garden.pdf", "garden.docx"))
def test_word_export_is_written_through_an_android_content_uri(name):
    expected = json.loads((FIXTURES / "expect.json").read_text("utf-8"))[name]["docx_structure"]
    result = engine.convert(FIXTURES / name)
    assert result.kind == "ok" and "docx" in exports.formats()
    shared = Path(str(device._android_context().getCacheDir().getAbsolutePath())) / "shared"
    shared.mkdir(parents=True, exist_ok=True)
    path = shared / f"{name}.export.docx"
    path.touch()
    payload = exports.export(result.doc, "docx")
    device.write_to(_provider_uri(path), payload)
    assert path.read_bytes() == payload
    reread = engine.convert(path)
    assert reread.kind == "ok"
    counts = Counter(block.kind for block in reread.doc.blocks)
    assert {kind: counts[kind] for kind in expected} == expected
