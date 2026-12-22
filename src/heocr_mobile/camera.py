"""The Android capture activity and the mobile multipage handoff to the reader."""

import json
import shutil
from pathlib import Path

from PIL import Image, ImageOps, TiffImagePlugin

from heocr_mobile.device import _jclass

RESULT_OK = -1
RESULT_FALLBACK = 1
SESSION_PREFIX = "heocr-camera-"
DOCUMENT_NAME = "camera-pages.tiff"
PICTURES_NAME = {"he": "תמונות.tiff", "en": "Pictures.tiff"}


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
    write_pages([session / f"page-{i}{suffix}" for i in range(count)], session / output.name, output,
                dpi=(200, 200))


def write_pages(pages: list[Path], staged: Path, output: Path, *, dpi=None):
    """Pictures in the order given, as one multi-page document, upright and on white. Each keeps the resolution it names,
    or names none, so heocr reads it as it reads the picture alone; ``dpi`` sets one for all (the scanner's pages)."""
    with staged.open("w+b") as stream:
        writer = TiffImagePlugin.AppendingTiffWriter(stream)
        try:
            for path in pages:
                with Image.open(path) as picture:
                    named = dpi or picture.info.get("dpi")
                    page = ImageOps.exif_transpose(picture)  # phone photos are often stored sideways
                    if page.mode not in ("1", "L", "RGB"):
                        page = page.convert("RGBA")
                        page = Image.alpha_composite(Image.new("RGBA", page.size, "white"), page).convert("RGB")
                    page.save(writer, "TIFF", compression="tiff_adobe_deflate", **({"dpi": named} if named and named[0] >= 1 else {}))
                    writer.newFrame()
        finally:
            # Pillow finalizes again when the writer is destroyed. Keep the stream open for it.
            del writer
    staged.replace(output)
