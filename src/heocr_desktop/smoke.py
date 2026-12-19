"""Headless smoke conversion, run inside the packaged app (CI and local release checks).

``HEOCR_DESKTOP_SMOKE=<fixtures folder>`` makes the app read every fixture with exactly the
code path the window uses (bundled Tesseract, no conversion), write ``smoke-report.json`` next
to them, and exit 0 only if each fixture meets its expectation. No window opens.

Expectations come from ``expect.json`` in the folder: ``{"file": {"kind": "ok", "route": "ocr",
"contains": ["..."]}}``. The fixtures hold invented text only.

Every reading also records the Tesseract models it used and the document's flags. A document flagged
``bundled_model_unavailable`` (heocr's own model missing, stock Tesseract read instead) always fails.
The structured PDF and Word fixtures also round-trip through the app's Word exporter.
Fixtures with a ``batch_name`` also run together in a folder to check Word copies and the batch report.
OCR must use the shipped stock ``heb`` model. ``eng`` may also be used for number checks.

Fixtures marked ``photo`` are phone photos. They are skipped when heocr has no photo reader (before 0.4.0,
the Android app). Otherwise each is read with the app's starting choice (heocr keeps its ordinary reading of a photo when stock
``heb`` reads it poorly) and must be read by it (page flag ``ocr_photo_pieces``), so onnxruntime, numpy
and the detector's file all work inside the packaged app. On Windows the app must also hold the C++ runtime
files onnxruntime loads: the build machine has its own copies, a clean PC may not.

When the build bundles HeOCR's four models (``--models``), one OCR fixture is also read with every menu
choice: each must be read by one of the four bundled models (the manual choices by their own), never by a
stock fallback, and the record must carry the model's sha256.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
import threading
from collections import Counter
from pathlib import Path

import heocr

from heocr_desktop import batch, engine, exports, i18n, licences, models as menu

# ``tesseract:<model>.traineddata``, or with a pass's role: ``tesseract:latin_review:<model>.traineddata``
# (heocr's second pass over Latin-script runs, since heocr#264's base). The model is what is checked.
_MODEL = re.compile(r"^tesseract:(?:[a-z_]+:)?([^:]+)\.traineddata$")


def models(doc) -> list[str]:
    """The Tesseract models a reading used, from its record (``heb``, ``eng``), whatever pass used them."""
    return sorted({m.group(1) for key in getattr(doc, "components", {}) or {} if (m := _MODEL.match(key))})


def _word_structure(doc) -> list[tuple]:
    """Compare ordered headings and tables, including direction and merged cells."""
    blocks = []
    for block in doc.blocks:
        if block.role not in ("body", "textbox"):
            continue
        if block.kind == "heading":
            blocks.append(("heading", block.level, block.text, block.direction))
        elif block.kind == "table":
            rows = [
                [(cell.text, cell.rowspan, cell.colspan) for cell in row]
                for row in block.cells or []
            ]
            blocks.append(("table", block.direction, rows))
    return blocks


def word_roundtrip_problems(doc, expected: dict[str, int], contains: list[str]) -> list[str]:
    """Check the Save as Word bytes against the reading and the fixture's expected structure."""
    if doc is None:
        return ["no document for Word export"]
    if exports.formats()[0] != "docx":
        return ["Word is unavailable as the first save format"]
    before = _word_structure(doc)
    counts = Counter(block[0] for block in before)
    problems = [
        f"expected {count} {kind} blocks before Word export, found {counts[kind]}"
        for kind, count in expected.items()
        if counts[kind] != count
    ]
    saved = heocr.extract(exports.export(doc, "docx"), ocr=False, convert=False, ocr_model=None)
    if saved.format != "docx":
        problems.append("Word export did not read back as DOCX")
    if _word_structure(saved) != before:
        problems.append("Word export changed headings or table structure")
    for needle in contains:
        if needle not in saved.text:
            problems.append(f"Word export missing {needle!r}")
    return problems


def _batch_problems(base: Path, fixtures: dict) -> list[str]:
    problems = []
    with tempfile.TemporaryDirectory(prefix="תיקייה ", dir=base) as directory:
        folder = Path(directory)
        expected = {}
        for fixture, want in fixtures.items():
            name = want["batch_name"]
            shutil.copyfile(base / fixture, folder / name)
            expected[name] = want.get("kind", "ok")

        result = batch.convert_folder(folder, lambda *_: None, lambda _: None, threading.Event(), language="he")
        if {item["name"]: item["kind"] for item in result.items} != expected:
            problems.append("folder results differ from the expected file and error types")
        outputs = {item["output"] for item in result.items if "output" in item}
        saved = sum(kind == "ok" for kind in expected.values())
        if len(outputs) != saved or any(not (result.directory / name).is_file() for name in outputs):
            problems.append("folder run is missing Word copies")
        if result.report is None:
            return [*problems, "folder run did not save its batch report"]
        report = result.report.read_text("utf-8-sig")
        strings = i18n.STRINGS["he"]
        summary = strings["batch_saved"].format(saved=saved, total=len(expected))
        if summary not in report:
            problems.append("batch report has the wrong saved/total count")
        for name, kind in expected.items():
            if kind != "ok" and f"{json.dumps(name, ensure_ascii=False)}: {strings[kind]}" not in report:
                problems.append(f"batch report is missing the failure reason for {name!r}")
    return problems


def _reads_photos() -> bool:
    return importlib.util.find_spec("heocr.ocr.pieces") is not None


def _worksheet_runtime_problems() -> list[str]:
    """Exercise the native barcode check used before comparing handwritten responses."""
    try:
        import zxingcpp
        from PIL import Image

        if zxingcpp.read_barcodes(Image.new("L", (120, 80), 255), return_errors=True):
            return ["Unexpected code on blank worksheet"]
    except Exception as exc:
        return [f"Worksheet checks unavailable ({type(exc).__name__})"]
    return []


def _runtime_problems() -> list[str]:
    """On Windows, the C++ runtime files onnxruntime needs that the app does not ship (the build machine has
    its own copies, a clean PC may not)."""
    if sys.platform != "win32" or "onnxruntime" not in sys.modules:
        return []
    capi = Path(sys.modules["onnxruntime"].__file__).resolve().parent / "capi"
    return [f"{name} is not shipped with the app" for name in ("msvcp140.dll", "msvcp140_1.dll", "vcruntime140_1.dll")
            if not (capi / name).is_file()]


def _handwriting_problems(resources: Path) -> list[str]:
    """Manuscript pages read offline: heocr's handwriting-lite packages import and the ONNX segmenter is bundled."""
    problems = []
    for module in ("scipy", "skimage", "shapely"):
        try:
            __import__(module)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{module} does not import: {type(exc).__name__}: {exc}")
    try:  # the geometry gate every automatic read of a scan or photo runs first
        from heocr.handwriting_page import _gate_score
        from PIL import Image

        _gate_score(Image.effect_noise((160, 120), 40).convert("L"))
    except Exception as exc:  # noqa: BLE001
        problems.append(f"the handwriting gate fails: {type(exc).__name__}: {exc}")
    if not (resources / "models" / "heocr_seg_handwriting.onnx").is_file():
        problems.append("the handwriting segmenter heocr_seg_handwriting.onnx is not bundled")
    return problems


def line_reader_problem(reader, components: dict, not_shipped, shipped: dict) -> tuple[str | None, str | None]:
    """The line reader a menu choice used, and the problem with it if any.

    A reader that pins.json lists as not shipped (``heocr_line_readers_not_shipped``) must not be used; heocr's
    fallback must be a shipped reader read at its pin. Every other reader must be used at its own pin."""
    if reader.name not in not_shipped:
        digest = components.get(f"line_reader:{reader.name}")
        return digest, None if digest == f"sha256:{reader.sha256}" else f"missing pinned line reader {reader.name}"
    if f"line_reader:{reader.name}" in components:
        return components[f"line_reader:{reader.name}"], f"used {reader.name}, which the app does not ship"
    used = {key.split(":", 1)[1]: value for key, value in components.items() if key.startswith("line_reader:")}
    if not used:
        return None, f"no line reader in place of {reader.name}"
    pinned = {f"sha256:{model.sha256}" for model in shipped.values()}  # heocr records a reader by name and by versioned id
    wrong = sorted(name for name, digest in used.items() if digest not in pinned)
    return ", ".join(f"{name}={digest}" for name, digest in sorted(used.items())), (
        f"fallback for {reader.name} is not a shipped pinned reader: {wrong}" if wrong else None)


def _not_shipped_readers(resources: Path) -> list[str]:
    try:
        info = json.loads((resources / "BUILD_INFO.json").read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return list(info.get("heocr_line_readers_not_shipped", []))


def _menu_checks(base: Path, expect: dict, not_shipped=()) -> dict:
    """Read one OCR fixture with each model-menu choice and check which model heocr used."""
    from heocr.models import LINE_READERS

    shipped = {reader.name: reader for reader, _ in LINE_READERS.values() if reader.name not in not_shipped}

    name = next(name for name, want in sorted(expect.items()) if want.get("route") == "ocr" and not want.get("photo"))
    checks = {}
    for choice in menu.CHOICES:
        entry: dict = {"file": name}
        try:
            result = engine.convert(base / name, model=choice)
            used = result.used
            components = result.doc.to_dict().get("producer", {}).get("components", {})
            entry.update(kind=result.kind, model=used.get("model"), reason=used.get("route_reason"))
            problems = []
            if result.kind != "ok":
                problems.append(f"kind {result.kind}")
            if used.get("unavailable") or "bundled_model_unavailable" in (result.doc.flags or []):
                problems.append(f"fell back to stock heb: {used.get('unavailable')}")
            if used.get("model") not in menu.CHOICE_OF_MODEL:
                problems.append(f"not a bundled model: {used.get('model')}")
            elif choice != menu.AUTO and used["model"] != menu.HEOCR_NAME[choice]:
                problems.append(f"{choice} read with {used['model']}")
            elif not str(components.get(f"tesseract:{used['model']}.traineddata", "")).startswith("sha256:"):
                problems.append("no sha256 for the model in the record")
            if choice != menu.AUTO:
                reader, _ = LINE_READERS[menu.HEOCR_NAME[choice]]
                entry["line_reader"], problem = line_reader_problem(reader, components, not_shipped, shipped)
                if problem:
                    problems.append(problem)
            entry["problems"] = problems
        except Exception as exc:  # noqa: BLE001
            entry["problems"] = [f"{type(exc).__name__}: {exc}"]
        checks[choice] = entry
        if sys.stdout is not None:
            print("model", choice, entry.get("model"), "OK" if not entry["problems"] else entry["problems"], flush=True)
    checks["default_vs_modern_documents"] = _default_no_worse(base / name)
    return checks


def _default_no_worse(path: Path) -> dict:
    """The starting choice passes heocr's default; on a modern document it must read as the named modern model does.

    No-regression rule (lead 12-12): one modern fixture, read both ways, outputs compared."""
    entry: dict = {"file": path.name}
    try:
        default = engine.convert(path, model=menu.DEFAULT)
        named, menu.ocr_model = menu.ocr_model, menu.explicit_ocr_model
        try:
            explicit = engine.convert(path, model=menu.DEFAULT)
        finally:
            menu.ocr_model = named
        problems = []
        if (default.kind, explicit.kind) != ("ok", "ok"):
            problems.append(f"kinds {default.kind} / {explicit.kind}")
        elif default.doc.text != explicit.doc.text:
            problems.append("the starting choice read the modern fixture differently from modern-documents")
        elif sorted(default.doc.flags or []) != sorted(explicit.doc.flags or []):
            problems.append(f"flags differ: {sorted(default.doc.flags or [])} / {sorted(explicit.doc.flags or [])}")
        entry.update(models=[models(default.doc), models(explicit.doc)], same_text=not problems, problems=problems)
    except Exception as exc:  # noqa: BLE001
        entry["problems"] = [f"{type(exc).__name__}: {exc}"]
    if sys.stdout is not None:
        print("default vs modern-documents", "OK" if not entry["problems"] else entry["problems"], flush=True)
    return entry


def run(folder: str, *, resources: Path | None = None, learned_photos: bool = True,
        check_worksheet: bool = False) -> int:
    """Run fixture and font licence checks using the packaged app's resources."""
    if resources is None:
        resources = engine.RESOURCES
    for stream in (sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    base = Path(folder)
    expect = json.loads((base / "expect.json").read_text("utf-8"))
    report: dict = {
        "tesseract": str(engine.tesseract_path()),
        "tessdata": str(engine.tessdata_path()),
        "files": {},
    }
    want_model = os.environ.get("HEOCR_SMOKE_MODEL", "heb")
    report["want_model"] = want_model
    missing = [
        name for name, filename in licences.FONT_NOTICES.items()
        if not (resources / "licenses" / filename).is_file()
    ]
    report["missing_font_licences"] = missing
    failures = len(missing)
    for name, want in sorted(expect.items()):
        if want.get("photo") and not _reads_photos():
            continue
        entry: dict = {"want": want}
        try:
            photo = bool(want.get("photo"))
            result = engine.convert(base / name, model=menu.DEFAULT if photo else None)
            default = menu.HEOCR_NAME[menu.DEFAULT]
            expected = {default, "eng"} if photo else {"heb", "eng"}  # since 0.4.1 heocr checks figures on photos with eng too
            text = result.doc.text if result.doc is not None else ""
            used = models(result.doc) if result.doc is not None else []
            flags = list(getattr(result.doc, "flags", []) or []) if result.doc is not None else []
            entry.update(kind=result.kind, routes=result.routes, sources=result.sources, unread=result.unread, chars=len(text), seconds=round(result.seconds, 2), models=used, flags=flags)
            problems = []
            if "bundled_model_unavailable" in flags:
                problems.append("bundled_model_unavailable")
            if learned_photos and "photo_detector_unavailable" in flags:
                problems.append("photo_detector_unavailable")
            if learned_photos and photo and not any("ocr_photo_pieces" in (page.flags or []) for page in result.doc.pages):
                problems.append("not read as a photo")
            if unexpected := set(used) - expected:
                problems.append(f"unexpected OCR model: {sorted(unexpected)}")
            if photo and default not in used:
                problems.append(f"read without {default}: {used}")
            if not photo and "ocr" in result.routes and want_model not in used:
                problems.append(f"read without {want_model}: {used}")
            if result.kind != want.get("kind", "ok"):
                problems.append(f"kind {result.kind}")
            route = want.get("route")
            if route and route not in result.routes and route not in result.sources:
                problems.append(f"no {route} route")
            for needle in want.get("contains", []):
                if needle not in text:
                    problems.append(f"missing {needle!r}")
            if "docx_structure" in want:
                word_problems = word_roundtrip_problems(result.doc, want["docx_structure"], want["contains"])
                entry["word_roundtrip"] = not word_problems
                problems.extend(word_problems)
            entry["problems"] = problems
        except Exception as exc:  # noqa: BLE001
            entry["problems"] = [f"{type(exc).__name__}: {exc}"]
        failures += bool(entry["problems"])
        report["files"][name] = entry
        if sys.stdout is not None:  # a Windows GUI app may have no console at all
            print(name, "OK" if not entry["problems"] else entry["problems"], flush=True)
    if problems := _runtime_problems() + (_handwriting_problems(resources) + _worksheet_runtime_problems() if check_worksheet else []):
        report["runtime"] = problems
        failures += 1
    if menu.enabled():
        report["model_menu"] = _menu_checks(base, expect, _not_shipped_readers(resources))
        failures += sum(bool(entry["problems"]) for entry in report["model_menu"].values())
    if batch_fixtures := {name: want for name, want in expect.items() if "batch_name" in want}:
        try:
            problems = _batch_problems(base, batch_fixtures)
        except Exception as exc:  # Include diagnostics even if the folder setup or report read fails.
            problems = [f"{type(exc).__name__}: {exc}"]
        report["batch"] = {"ok": not problems, "problems": problems}
        failures += bool(problems)
    report["ok"] = failures == 0
    out = base / "smoke-report.json"
    try:
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), "utf-8")
    except OSError:
        if sys.stderr is not None:
            print(json.dumps(report, ensure_ascii=False, indent=2), file=sys.stderr)
    return 0 if failures == 0 else 1
