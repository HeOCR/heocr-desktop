"""Read selected files one at a time and save separate copies and a report."""

from __future__ import annotations

import json
import threading
import traceback
from dataclasses import dataclass
from itertools import count
from pathlib import Path
from typing import Callable

import heocr

from heocr_desktop import engine, exports, i18n, models

REPORT_NAME = "batch-report.txt"


@dataclass
class BatchResult:
    directory: Path | None
    items: list[dict]
    total: int
    cancelled: bool
    report: Path | None


def _new_directory(folder: Path) -> Path:
    for n in count(1):
        candidate = folder / ("HeOCR" if n == 1 else f"HeOCR ({n})")
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            continue


def _write_new_file(target: Path, data: bytes) -> None:
    stream = target.open("xb")
    try:
        with stream:
            stream.write(data)
    except OSError:
        target.unlink(missing_ok=True)
        raise


def _write_copy(directory: Path, source: Path, kind: str, data: bytes) -> str:
    for n in count(1):
        stem = source.stem if n == 1 else f"{source.stem} ({n})"
        target = directory / f"{stem}.{kind}"
        if target.name.casefold() == REPORT_NAME:
            continue
        try:
            _write_new_file(target, data)
        except FileExistsError:
            continue
        return target.name


def _report_bytes(items: list[dict], total: int, cancelled: bool, language: str) -> bytes:
    strings = i18n.STRINGS["en"] | i18n.STRINGS.get(language, {})
    read = [item for item in items if item["kind"] in ("ok", "batch_write_error")]
    failures = [item for item in items if item["kind"] != "ok"]
    lines = [
        strings["batch_report_title"],
        strings["m_cancelled_t" if cancelled else "batch_done"],
        "",
        strings["batch_report_read"].format(read=len(read), total=total),
        strings["batch_saved"].format(saved=len(items) - len(failures), total=total),
        strings["batch_report_pages"].format(pages=sum(item["pages"] for item in read)),
    ]
    if cancelled:
        lines.append(strings["batch_report_remaining"].format(n=total - len(items)))
    partial = [item for item in items if item["kind"] == "ok" and item["unread"]]
    if partial:
        lines.append("")
        for item in partial:
            name = json.dumps(item["name"], ensure_ascii=False)
            unread = item["unread"]
            warning = strings["unread_1" if unread == 1 else "unread_n"].format(n=unread)
            lines.append(f"- {name}: {warning}")
    for item in items:
        for kind, reason in item.get("skipped", {}).items():
            name = json.dumps(item["name"], ensure_ascii=False)
            lines.append(f"- {name} ({kind.upper()}): {strings[reason]}")
    chosen = [item for item in items if item.get("model")]
    if chosen:
        # The model menu (docs/plan-models.md): which model read each file, and with Automatic why.
        lines.extend(("", strings["batch_report_models"]))
        for item in chosen:
            name = json.dumps(item["name"], ensure_ascii=False)
            reason = f" ({item['route_reason']})" if item.get("route_reason") else ""
            lines.append(f"- {name}: {item['model']}{reason}")
    lines.extend(("", strings["batch_report_failures"].format(n=len(failures))))
    for item in failures:
        name = json.dumps(item["name"], ensure_ascii=False)
        if item.get("errors"):
            for kind, reason in item["errors"].items():
                lines.append(f"- {name} ({kind.upper()}): {strings[reason]}")
        else:
            lines.append(f"- {name}: {strings.get(item['kind'], strings['error'])}")
    return ("\n".join(lines) + "\n").encode("utf-8-sig", errors="backslashreplace")


def formats() -> tuple[str, ...]:
    """Use the desktop writers when installed, otherwise the shared formats."""
    return getattr(exports, "desktop_formats", exports.formats)()


def _collect(paths, cancel):
    """List the immediate children in the worker. Never follow a folder link."""
    seen = set()
    for path in paths:
        if cancel.is_set():
            return
        if path.is_symlink():
            continue
        if not path.is_dir():
            candidates = [path]
        else:
            candidates = []
            try:
                for entry in path.iterdir():
                    if cancel.is_set():
                        return
                    if not entry.name.startswith(".") and not entry.is_symlink() and entry.is_file():
                        candidates.append(entry)
            except OSError:
                # A dropped folder can disappear or become inaccessible.
                candidates = [path]
            candidates.sort(key=lambda p: (p.name.casefold(), p.name))
        for candidate in candidates:
            if candidate not in seen:
                seen.add(candidate)
                yield candidate


def _convert_one(path, directory, kinds, report, cancel, model):
    """Only the status leaves this function. Release the reading before opening the next file."""
    if path.is_dir():
        return {"name": path.name, "kind": "batch_read_error"}
    result = engine.convert(path, report=report, cancel=cancel, model=model)
    if cancel.is_set():
        raise engine.Cancelled()
    item = {"name": path.name, "kind": result.kind, "unread": result.unread}
    if result.chose is not None:
        item["model"] = result.used.get("model") or "unknown"
        item["route_reason"] = result.used.get("route_reason")
    if result.kind != "ok":
        if result.doc and any(u.reason == "pdf_encrypted" for u in result.doc.unread):
            item["kind"] = "batch_password"
        return item
    doc = result.doc
    note = None
    if result.chose is not None:
        note = {**result.used, "choice": result.chose,
                "line": models.read_with_line(result.used, heocr.__version__, result.chose)}
    item["pages"] = doc.page_count if doc.page_count is not None else len(doc.pages)
    outputs = []
    errors = {}
    skipped = {}
    options = exports.save_options(doc) if any(k not in exports.formats() for k in kinds) else None
    for kind in kinds:
        if cancel.is_set():
            break
        try:
            if kind in exports.formats():
                data = exports.export(doc, kind, note)
            elif kind == "xlsx" and not options["tables"]:
                skipped[kind] = "batch_no_table"
                continue
            elif kind == "pdf" and kind not in options["formats"]:
                skipped[kind] = "batch_no_pdf"
                continue
            else:
                data = exports.desktop_export(doc, kind, path, note)
            if cancel.is_set():
                break
            outputs.append(_write_copy(directory, path, kind, data))
            del data
        except ValueError:
            errors[kind] = "batch_bad_pdf" if kind == "pdf" else "batch_write_error"
        except Exception:
            errors[kind] = "batch_write_error"
    if not outputs and cancel.is_set():
        raise engine.Cancelled()
    if skipped:
        if outputs:
            item["skipped"] = skipped
        else:
            errors.update(skipped)
    if cancel.is_set():
        for kind in kinds:
            if kind not in errors and kind not in skipped and not any(name.endswith("." + kind) for name in outputs):
                errors[kind] = "batch_stopped"
    if outputs:
        item["output"] = outputs[0]
        item["outputs"] = outputs
    if errors:
        item.update(kind="batch_write_error", errors=errors)
    return item


def convert_folder(
    folder: Path,
    start_file: Callable[[str, int, int], None],
    report: Callable[[engine.Progress], None],
    cancel: threading.Event,
    *,
    language: str = "en",
    model: str | None = None,
    paths: tuple[Path, ...] | None = None,
    kinds: tuple[str, ...] = ("docx",),
    destination: Path | None = None,
    queued: Callable[[list[str]], None] | None = None,
    completed: Callable[[int, dict], None] | None = None,
) -> BatchResult:
    if not kinds or any(kind not in formats() for kind in kinds):
        raise ValueError("Choose a supported format")
    files = list(_collect(paths or (folder,), cancel))
    if queued:
        queued([p.name for p in files])
    if cancel.is_set():
        return BatchResult(None, [], len(files), True, None)
    directory = _new_directory(destination or folder)
    items = []
    for index, path in enumerate(files, 1):
        if cancel.is_set():
            break
        start_file(path.name, index, len(files))
        if cancel.is_set():
            break
        try:
            item = _convert_one(path, directory, kinds, report, cancel, model)
        except engine.Cancelled:
            break
        except Exception:
            traceback.print_exc()
            item = {"name": path.name, "kind": "error"}
        items.append(item)
        if completed:
            completed(index, item)
    cancelled = cancel.is_set() and (len(items) < len(files) or any(
        "batch_stopped" in item.get("errors", {}).values() for item in items
    ))
    report_path = None
    try:
        target = directory / REPORT_NAME
        _write_new_file(target, _report_bytes(items, len(files), cancelled, language))
        report_path = target
    except OSError:
        traceback.print_exc()
    return BatchResult(directory, items, len(files), cancelled, report_path)
