"""The model menu: Automatic (heocr's router) or one of HeOCR's four released models.

docs/plan-models.md. The owner's decision of 2026-11-28: one app, automatic by default, manual override.

**heocr's router contract** (HeOCR/heocr#264, pinned at its merge commit). Everything heocr-specific lives
here:

- ``OCR_MODEL``: the ``ocr_model`` selector passed to ``heocr.extract`` for each menu choice: ``auto``, or a
  domain (``modern-documents``, ``modern-literature``, ``old-print``, ``pointed``), which bypasses the probe.
- ``HEOCR_NAME``: the model name heocr records for each choice, e.g. ``heocr_phist_measured``.
- ``used(doc)``: the record's decision, ``options.ocr.model_route`` (``model``, ``reason``, ``domain``), and
  ``unavailable`` when Automatic fell back to stock ``heb``.

The app ships the four files under those names, in ``resources/models``
(``scripts/assemble_resources.py --models``) or in heocr's own package, and points heocr's model cache, ``HEOCR_MODELS``, at that
folder or an active verified model snapshot. heocr checks each pin when loading a model.

The menu is shown only when ``enabled()``: when the build bundled the four models, or with the developer
switch ``HEOCR_DESKTOP_MODELS=1`` (then heocr's own cache is used). Otherwise the app reads with stock
Tesseract ``heb`` as before (#62), so nothing changes for users until the models ship.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent / "resources" / "models"

AUTO = "auto"
# The menu, in order. The keys are the app's own; the labels are i18n strings ``model_<key>``.
CHOICES = (AUTO, "modern", "literature", "oldprint", "pointed")
# What each launch starts on. Modern documents until heocr's automatic routing passes eval (0.3.1); Automatic
# stays in the menu, labelled experimental (the lead, 2026-11-28). Flip back to AUTO then. Since 0.4.14 this choice
# passes heocr's own default selector (``ocr_model`` below), not the named modern model.
DEFAULT = "modern"

# heocr's ocr_model selectors (heocr#264): auto = the router; the four domains bypass its probe.
OCR_MODEL: dict[str, str] = {
    AUTO: "auto",
    "modern": "modern-documents",
    "literature": "modern-literature",
    "oldprint": "old-print",
    "pointed": "pointed",
}
# The model name heocr records for each choice (its pinned measured models).
HEOCR_NAME: dict[str, str] = {
    "modern": "heocr_modern_measured",
    "literature": "heocr_literature",
    "oldprint": "heocr_phist_measured",
    "pointed": "heocr_pointed",
}
# heocr's model name -> the menu key, to label what Automatic chose.
CHOICE_OF_MODEL = {model: key for key, model in HEOCR_NAME.items()}


def _shipped(name: str) -> bool:
    """Whether a model's file is in the app: in ``MODELS_DIR``, inside heocr itself (0.4.0 holds the default
    recognizer, 0.4.14 all four; the mobile builds put them back there), or in the companion package heocr requires
    for it (heocr-models-*)."""
    from heocr import models as engine

    folders = [MODELS_DIR, engine.bundled_dir()]
    released = engine.MODELS.get(name)
    package = getattr(released, "package", None)
    if package and hasattr(engine, "companion_dir"):
        folder = engine.companion_dir(package)
        if folder is not None:
            folders.append(folder)
    return any((folder / f"{name}.traineddata").is_file() for folder in folders)


def bundled() -> dict:
    """The bundled models' pins (``resources/models/models.json``), by menu key; empty when none."""
    try:
        files = json.loads((MODELS_DIR / "models.json").read_text("utf-8"))["files"]
    except (OSError, ValueError, KeyError):
        return {}
    return {key: pin for key, pin in files.items() if _shipped(pin.get("heocr_name", ""))}


def enabled() -> bool:
    """Whether the menu is on: all four models bundled, or the developer switch."""
    return os.environ.get("HEOCR_DESKTOP_MODELS") == "1" or len(bundled()) == len(HEOCR_NAME)


def use_bundled() -> None:
    """Point heocr's model cache at the app's bundled models, when the build has them."""
    from heocr_desktop.model_updates import active_path

    if active_path() is not None:
        os.environ["HEOCR_MODELS"] = str(active_path())
    elif len(bundled()) == len(HEOCR_NAME):
        os.environ["HEOCR_MODELS"] = str(MODELS_DIR)


def ocr_model(choice: object) -> str:
    """The ``ocr_model`` selector heocr gets for a menu choice (and heocr's cache set to the bundled models).

    The starting choice, Modern documents, passes heocr's own default (``heocr.api.DEFAULT_MODEL``, which equals
    ``"modern-documents"``) rather than naming the model, so heocr's default reading applies as in a plain
    ``heocr.extract``: it may read a line of old, literary or pointed print with that kind's model, and switch a
    pointed document to the pointed model (lead 12-12, for 0.4.14). The other choices name their model.
    """
    use_bundled()
    key = normalise(choice)
    if key == DEFAULT:
        from heocr.api import DEFAULT_MODEL

        return DEFAULT_MODEL
    return OCR_MODEL[key]


def explicit_ocr_model(choice: object) -> str:
    """The plain selector of a choice, as before 0.4.14 (the smoke compares the starting choice with it)."""
    use_bundled()
    return OCR_MODEL[normalise(choice)]


def normalise(choice: object) -> str:
    """A menu key from the page, or the default for anything else."""
    return choice if isinstance(choice, str) and choice in CHOICES else DEFAULT


def used(doc) -> dict:
    """Which model read the document and why, from heocr's record (``options.ocr.model_route``).

    ``route_reason`` is heocr's reason code (``probe``, ``probe_unsure``, ``manual_override``,
    ``born_digital``…). ``unavailable`` names the model Automatic asked for when it fell back to stock
    ``heb``. Without a route the model comes from the Tesseract components the record lists.
    """
    record = doc.to_dict() if hasattr(doc, "to_dict") else {}
    route = ((record.get("options") or {}).get("ocr") or {}).get("model_route") or {}
    model, reason = route.get("model"), route.get("reason")
    if model is None:
        components = (record.get("producer") or {}).get("components", {}) or {}
        names = sorted(
            key[len("tesseract:"):-len(".traineddata")]
            for key in components
            if key.startswith("tesseract:") and key.endswith(".traineddata") and key != "tesseract:eng.traineddata"
        )
        model = names[0] if len(names) == 1 else (",".join(names) or None)
    return {"model": model, "route_reason": reason, "domain": route.get("domain"),
            "unavailable": route.get("unavailable"), "choice": CHOICE_OF_MODEL.get(model)}


def read_with_line(info: dict, heocr_version: str, chose: str) -> str:
    """The closing line for Markdown, Word and the JSON record (not plain text): the version, the
    model, and with Automatic the router's reason. Model names and reasons are heocr's own codes."""
    model = info.get("model") or "unknown"
    line = f"Read with HeOCR {heocr_version}, model {model}"
    if chose == AUTO:
        reason = info.get("route_reason")
        line += f" (automatic: {reason})" if reason else " (automatic)"
    line += "."
    if info.get("unavailable"):
        line += f" {info['unavailable']} was not available, so stock heb read it."
    return line
