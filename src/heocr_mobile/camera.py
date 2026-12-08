"""The Android capture activity and the mobile multipage handoff to the reader."""

import json
import shutil
from pathlib import Path

from PIL import Image, TiffImagePlugin

from heocr_mobile.device import _jclass

RESULT_OK = -1
RESULT_FALLBACK = 1
SESSION_PREFIX = "heocr-camera-"
DOCUMENT_NAME = "camera-pages.tiff"


def clear_abandoned_sessions(cache: Path):
    """After a cold start, there is no activity result that can resume these files."""
    for path in cache.glob(f"{SESSION_PREFIX}*"):
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path, ignore_errors=True)
    (cache / DOCUMENT_NAME).unlink(missing_ok=True)


def scan_intent(activity, session: Path, strings: dict, *, rtl: bool):
    Intent = _jclass("android.content.Intent")
    String = _jclass("java.lang.String")
    intent = Intent()
    intent.setClassName(activity.getPackageName(), "io.github.heocr.camera.ScanActivity")
    intent.putExtra("session", String(str(session)))
    intent.putExtra("strings", String(json.dumps({**strings, "rtl": rtl}, ensure_ascii=False)))
    return intent


def standalone_camera_intent():
    # A package declaring CAMERA cannot use ACTION_IMAGE_CAPTURE until permission is granted.
    # The Camera app can still be opened on its own and can share its photo back to HeOCR.
    return _jclass("android.content.Intent")(
        _jclass("android.provider.MediaStore").INTENT_ACTION_STILL_IMAGE_CAMERA
    )


def write_document(session: Path, count: int, output: Path, *, suffix=".jpg"):
    """Keep the confirmed order and encode one page at a time to bound memory use."""
    staged = session / output.name
    with staged.open("w+b") as stream:
        writer = TiffImagePlugin.AppendingTiffWriter(stream)
        try:
            for i in range(count):
                with Image.open(session / f"page-{i}{suffix}") as page:
                    page.save(writer, "TIFF", compression="tiff_adobe_deflate", dpi=(200, 200))
                    writer.newFrame()
        finally:
            # Pillow finalizes again when the writer is destroyed. Keep the stream open for it.
            del writer
    staged.replace(output)
