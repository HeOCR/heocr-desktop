"""What a reading used, for the device log and the on-device test. The pages are in ``screens``."""

from __future__ import annotations

import re

# ``tesseract:<model>.traineddata``, or with a pass's role, e.g. heocr's Latin-run review pass:
# ``tesseract:latin_review:<model>.traineddata``. The model is what counts (as in heocr_desktop.smoke).
_MODEL = re.compile(r"^tesseract:(?:[a-z_]+:)?([^:]+)\.traineddata$")


def ocr_models(doc) -> set[str]:
    """The Tesseract models a reading used (``heb``, ``eng``), whatever pass used them, from its record."""
    return {m.group(1) for key in getattr(doc, "components", {}) if (m := _MODEL.match(key))}
