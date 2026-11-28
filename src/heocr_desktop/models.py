"""The model menu: Automatic (heocr's router) or one of HeOCR's four released models.

docs/plan-models.md. The owner's decision of 2026-11-28: one app, automatic by default, manual override.

**Stub contract.** pipeline is building heocr's four-route ``auto`` router. Until its contract lands,
the values below are this app's stub, and everything heocr-specific lives here so that adopting the
real contract is a change to this file only:

- ``OCR_MODEL``: the ``ocr_model`` value passed to ``heocr.extract`` for each menu choice.
- ``used(doc)``: where the record says which model read a document, and why (``model``, ``route_reason``).

The menu is shown only when ``enabled()``: when the build bundled the four models
(``scripts/assemble_resources.py --models`` puts them in ``resources/models``), or with the developer
switch ``HEOCR_DESKTOP_MODELS=1``. Otherwise the app reads with stock Tesseract ``heb`` as before
(#62), so nothing changes for users until the models ship.

A manual choice passes heocr the bundled file's path when there is one (heocr reads any
``.traineddata`` path), so the four manual choices work before heocr's router knows their names.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent / "resources" / "models"

AUTO = "auto"
# The menu, in order. The keys are the app's own; the labels are i18n strings ``model_<key>``.
CHOICES = (AUTO, "modern", "literature", "oldprint", "pointed")

# STUB: heocr's ocr_model values. auto = heocr's router; the four = the released models' file stems
# (HeOCR/heocr-modern-measured, -literature-measured, -p-hist-measured, -pointed-measured on HF).
OCR_MODEL: dict[str, str] = {
    AUTO: "auto",
    "modern": "modern_measured",
    "literature": "heocr_literature",
    "oldprint": "phist_v2",
    "pointed": "heocr_pointed",
}
# heocr's model name -> the menu key, to label what Automatic chose.
CHOICE_OF_MODEL = {model: key for key, model in OCR_MODEL.items() if key != AUTO}


def bundled() -> dict:
    """The bundled models' pins (``resources/models/models.json``), by menu key; empty when none."""
    try:
        files = json.loads((MODELS_DIR / "models.json").read_text("utf-8"))["files"]
    except (OSError, ValueError, KeyError):
        return {}
    return {key: pin for key, pin in files.items() if (MODELS_DIR / pin["file"]).is_file()}


def enabled() -> bool:
    """Whether the menu is on: all four models bundled, or the developer switch."""
    return os.environ.get("HEOCR_DESKTOP_MODELS") == "1" or len(bundled()) == len(CHOICES) - 1


def ocr_model(choice: object) -> str:
    """The ``ocr_model`` value heocr gets for a menu choice: ``auto``, or a manual model as the
    bundled file's path when the app ships it, else heocr's name for it."""
    key = normalise(choice)
    if key == AUTO:
        return OCR_MODEL[AUTO]
    pin = bundled().get(key)
    return str(MODELS_DIR / pin["file"]) if pin else OCR_MODEL[key]


def normalise(choice: object) -> str:
    """A menu key from the page, or Automatic for anything else."""
    return choice if isinstance(choice, str) and choice in CHOICES else AUTO


def used(doc) -> dict:
    """Which model read the document and why, from heocr's record.

    STUB: the record fields are ``model`` and ``route_reason``, on the document (and, when the router
    decides page by page, on its pages). Without them the model comes from the Tesseract components
    the record lists, and the reason is unknown.
    """
    model = getattr(doc, "model", None)
    reason = getattr(doc, "route_reason", None)
    if isinstance(model, str) and model.endswith(".traineddata"):  # a path the app passed
        model = Path(model).stem
    if model is None:
        record = doc.to_dict() if hasattr(doc, "to_dict") else {}
        model = record.get("model")
        reason = reason or record.get("route_reason")
        if model is None:
            components = (record.get("producer") or {}).get("components", {}) or getattr(doc, "components", {}) or {}
            names = sorted(
                key[len("tesseract:"):-len(".traineddata")]
                for key in components
                if key.startswith("tesseract:") and key.endswith(".traineddata") and key != "tesseract:eng.traineddata"
            )
            model = names[0] if len(names) == 1 else (",".join(names) or None)
    return {"model": model, "route_reason": reason, "choice": CHOICE_OF_MODEL.get(model)}


def read_with_line(info: dict, heocr_version: str, chose: str) -> str:
    """The closing line for Markdown, Word and the JSON record (not plain text): the version, the
    model, and with Automatic the router's reason. Model names and reasons are heocr's own codes."""
    model = info.get("model") or "unknown"
    line = f"Read with HeOCR {heocr_version}, model {model}"
    if chose == AUTO:
        reason = info.get("route_reason")
        line += f" (automatic: {reason})" if reason else " (automatic)"
    return line + "."
