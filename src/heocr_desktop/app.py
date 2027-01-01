"""The HeOCR window: drop a file or open one, read it with heocr, copy or save the result.

The interface is one local HTML page inside the system web view (WebKit on macOS, WebView2 on
Windows), passed as a string: no web server, no URL, and a content security policy that lets it
load nothing at all. Python does the reading; the page only shows it.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from importlib import metadata
from pathlib import Path
from uuid import uuid4

from heocr_desktop import batch, engine, exports, i18n, licences, menus, model_updates, models, problem, render, report, result_image, reveal, self_update, updates

UI = Path(__file__).resolve().parent / "ui"
APP_NAME = "HeOCR"
PROJECT_LINKS = {
    "website": "https://heocr.org",
    "github": "https://github.com/HeOCR/heocr-desktop",
}


def app_version() -> str:
    try:
        return metadata.version("heocr-desktop")
    except metadata.PackageNotFoundError:
        from heocr_desktop import __version__

        return __version__


def tesseract_version() -> str:
    path = engine.tesseract_path()
    if path is None:
        return "—"
    try:
        out = subprocess.run([str(path), "--version"], capture_output=True, timeout=20, check=False)
        first = (out.stdout or out.stderr).decode("utf-8", "replace").splitlines()
        return first[0].replace("tesseract", "").strip() if first else "?"
    except (OSError, subprocess.SubprocessError):
        return "?"


def bundled_models() -> list[dict]:
    """List the licensed stock models in the app resources."""
    try:
        info = json.loads((engine.RESOURCES / "BUILD_INFO.json").read_text("utf-8"))
        files = info["tessdata"]["files"]
    except (OSError, ValueError, KeyError):
        return []
    stock = [
        {"name": Path(name).stem, "origin": pin.get("origin", ""), "licence": "Apache-2.0"}
        for name, pin in sorted(files.items())
    ]
    # HeOCR's own models, when the build bundled them (docs/plan-models.md): name, version, DOI, and the
    # model they derive from. No accuracy figures here; those are the site's held-out tables.
    own = [
        {"name": pin["name"],  # a model version without a Zenodo DOI yet shows none
         "origin": " · ".join(x for x in (pin["repo"], pin.get("doi") and f"doi:{pin['doi']}", f"from {pin['derived_from']}") if x),
         "licence": pin.get("licence", "Apache-2.0")}
        for pin in models.bundled().values()
    ]
    return own + stock


def page_html(language: str) -> str:
    """The whole interface as one HTML string, styles and script inline."""
    import heocr

    version = app_version()
    boot = {
        "language": language,
        "strings": i18n.STRINGS,
        "version": version,
        "report_details": problem.details(version),
        "report_address": report.EMAIL,
        "report_text": {lang: report.draft(lang, version)[1] for lang in i18n.STRINGS},
        "updates": updates.enabled(),
        "automatic_install": self_update.opted_in(),
        "model_policy": model_updates.preference(),
        "can_rollback": model_updates.can_rollback(),
        "heocr": heocr.__version__,
        "tesseract": tesseract_version(),
        "platform": sys.platform,
        "suffixes": list(engine.SUPPORTED_SUFFIXES),
        "models": bundled_models(),
        # The model menu (docs/plan-models.md): off until the four models ship with the app.
        "model_menu": list(models.CHOICES) if models.enabled() else [],
        "model_default": models.DEFAULT,
    }
    html = (UI / "index.html").read_text("utf-8")
    html = html.replace("/*STYLE*/", (UI / "app.css").read_text("utf-8"))
    html = html.replace("/*APP_STYLE*/", (UI / "runtime.css").read_text("utf-8"))
    html = html.replace("/*SCRIPT*/", (UI / "app.js").read_text("utf-8"))
    return html.replace("/*BOOT*/", "window.HEOCR_BOOT = " + json.dumps(boot, ensure_ascii=False) + ";")


PROGRESS_SECONDS = 0.15  # the least time between two progress updates of one file


class Api:
    """Methods the page calls (``window.pywebview.api.*``). Private state only: pywebview
    exposes every public attribute to the page."""

    def __init__(self) -> None:
        self._window = None
        self._update = None
        self._model_pack = None
        self._installer = None
        self._result: engine.Result | None = None
        self._source: Path | None = None
        self._previews = {}
        self._checks = []
        self._saved: tuple[str, Path] | None = None
        self._folder: Path | None = None
        self._cancel = threading.Event()
        self._busy = threading.Lock()
        self._sending_report = threading.Lock()
        self._report_id = uuid4().hex
        self._last_push = 0.0
        self._last_progress: engine.Progress | None = None
        self._late: threading.Timer | None = None  # shows an update the throttle held back
        self._progress_lock = threading.Lock()
        self._language = i18n.load_language()
        # The model menu's choice. Not remembered: every launch starts on models.DEFAULT (the lead, 2026-11-28).
        self._model = models.DEFAULT

    # -- page -> app -------------------------------------------------------------------

    def _check_updates(self) -> None:
        try:
            if not updates.enabled():
                return
            release = updates.latest()
            number = updates.available(release, app_version(), sys.platform)
            if number and updates.enabled():
                self._update = number
                self._push("heocr.updateAvailable", {"version": number})
                try:
                    self._installer = self_update.prepare(release, app_version())
                except Exception:
                    pass  # Unsigned or unavailable installers leave manual updates enabled.
                if self._installer:
                    self._push("heocr.installerReady", {})
                    return  # The matching installer already contains these models.
            offer = model_updates.offer(release, app_version())
            if offer and updates.enabled():
                self._model_pack, size = offer
                if model_updates.preference() == "always":
                    if self.install_models():
                        self._push("heocr.modelsReady", {})
                else:
                    self._push("heocr.modelOffer", {"mb": (size + 999999) // 1000000})
        except Exception:
            # Offline, malformed or unsupported responses never interrupt a document.
            return

    def model_policy(self, value: str) -> str:
        try:
            return model_updates.preference(value)
        except OSError:
            return model_updates.preference()

    def install_models(self) -> bool:
        try:
            if self._model_pack and model_updates.install(self._model_pack):
                self._model_pack = None
                return True
        except Exception:
            pass
        return False

    def rollback_models(self) -> bool:
        try:
            return model_updates.rollback()
        except Exception:
            return False

    def set_automatic_install(self, value: bool) -> bool:
        return self_update.opted_in(value)

    def set_updates(self, value: bool) -> bool:
        return updates.set_enabled(value)

    def open_update(self, action: str) -> bool:
        url = updates.link(self._update, action, self._language)
        return bool(url and updates.enabled() and self._open_url(url))

    def set_language(self, language: str) -> None:
        if language in i18n.STRINGS:
            self._language = language
            i18n.save_language(language)

    def set_model(self, choice: str) -> str:
        """The page's model menu: Automatic or one of the four. Returns the choice kept."""
        self._model = models.normalise(choice)
        return self._model

    def read_again(self, choice: str) -> bool:
        """Read the same file again with another model (the result's "Read again with…")."""
        self.set_model(choice)
        return self.retry()

    def _menu_choice(self) -> str | None:
        return self._model if models.enabled() else None

    def _note(self, r: engine.Result) -> dict | None:
        """What Markdown, Word and JSON say about the model (not plain text), when the menu is on."""
        if r.chose is None:
            return None
        import heocr

        return {**r.used, "choice": r.chose, "line": models.read_with_line(r.used, heocr.__version__, r.chose)}

    def open_file(self) -> None:
        import webview

        patterns = ";".join(f"*.{s}" for s in engine.SUPPORTED_SUFFIXES)
        documents = i18n.text(self._language, "file_dialog_documents")
        all_files = i18n.text(self._language, "file_dialog_all_files")
        chosen = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=False,
            file_types=(f"{documents} ({patterns})", f"{all_files} (*.*)"),
        )
        if chosen:
            self.start(chosen[0] if isinstance(chosen, (list, tuple)) else chosen)

    def start(self, path: str) -> bool:
        if not path or not self._begin():
            return False
        self._source = Path(path)
        self._push("heocr.started", {"name": self._source.name})
        threading.Thread(target=self._run, args=(self._source,), daemon=True).start()
        return True

    def open_folder(self) -> str | None:
        import webview

        chosen = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        self._folder = Path(chosen[0] if isinstance(chosen, (list, tuple)) else chosen) if chosen else None
        return (self._folder.name or self._folder.anchor) if self._folder is not None else None

    def start_folder(self) -> bool:
        folder = self._folder
        if folder is None or not self._begin():
            return False
        self._folder = None
        self._source = None
        self._push("heocr.started", {"name": folder.name or folder.anchor})
        threading.Thread(target=self._run_folder, args=(folder,), daemon=True).start()
        return True

    def cancel(self) -> None:
        self._cancel.set()

    def retry(self) -> bool:
        return self.start(str(self._source)) if self._source is not None else False

    def result(self) -> dict:
        r = self._result
        if r is None or r.doc is None:
            return {}
        doc = r.doc
        return {
            "kind": r.kind,
            "format": r.format,
            "pages": doc.page_count if doc.page_count is not None else len(doc.pages),
            "routes": r.routes,
            "sources": r.sources,
            "unread": r.unread,
            "checks": self._checks,
            "seconds": max(0.1, round(r.seconds, 1)),
            "ocr_blocks": r.sources.get("ocr", 0),
            "ocr_available": r.ocr_available,
            "notes": r.notes,
            "direction": render.document_direction(doc.text),
            "html": render.document_html(doc) if r.kind == "ok" else "",
            "text": doc.text if r.kind == "ok" else "",
            "markdown": doc.markdown if r.kind == "ok" else "",
            "formats": list(exports.desktop_formats(doc)),
            "chose": r.chose,
            "model": r.used.get("model"),
            "model_choice": r.used.get("choice"),
            "route_reason": r.used.get("route_reason"),
        }

    def _locations(self, path, doc):
        groups = result_image.locations(doc)
        # Folder results outlive each document. Keep only affected page text, never bitmaps.
        text = {}
        for group in groups:
            position = group.pop("position")
            if position is None:
                continue
            page = doc.pages[position]
            token = uuid4().hex
            group["token"] = token
            text[page.index] = []
            self._previews[token] = (path, doc.sha256, doc.format, page, text[page.index])
        if text:
            for block in doc.blocks:
                if block.page in text:
                    lines = text[block.page]
                    if block.cells:
                        lines.extend("\t".join(cell.text for cell in row) for row in block.cells)
                    elif block.text:
                        lines.append(block.text)
        return groups

    def preview(self, token: str) -> dict | None:
        # Never accept a path or a page number from the view. Serialize PDFium with OCR.
        if not isinstance(token, str) or token not in self._previews:
            return None
        self._busy.acquire()
        try:
            if token not in self._previews:
                return None
            path, digest, fmt, page, lines = self._previews[token]
            with path.open("rb") as source:
                if hashlib.file_digest(source, "sha256").hexdigest() != digest:
                    return None  # The original was replaced. Its old boxes would mislead.
                source.seek(0)
                with result_image.raster(source, page, fmt) as image:
                    return {"image": result_image.image_uri(image), "text": "\n".join(lines)}
        except Exception:
            return None  # Missing, inaccessible or no longer renderable.
        finally:
            self._busy.release()

    def save(self, kind: str) -> dict | None:
        import webview

        r = self._result
        if r is None or r.doc is None or kind not in exports.desktop_formats(r.doc):
            return None
        stem = self._source.stem if self._source else "heocr"
        if kind == "xlsx" and self._source and self._source.suffix.lower() == ".xlsx":
            stem += "-tables"
        target = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=f"{stem}.{kind}",
            directory=str(self._source.parent) if self._source else "",
        )
        if not target:
            return None
        target = target[0] if isinstance(target, (list, tuple)) else target
        target = Path(target)
        target.write_bytes(exports.export(r.doc, kind, self._note(r)))
        path = reveal.local_file(target)
        token = None
        if self._result is r:
            self._saved = None
            if path is not None:
                token = uuid4().hex
                self._saved = (token, path)
        return {"name": target.name, "reveal": token}

    def reveal_saved(self, token: str) -> bool:
        saved = self._saved
        return bool(saved and saved[0] == token and reveal.show(saved[1]))

    def open_project_link(self, link: str) -> bool:
        """Send a known project URL to the system's browser."""
        if not isinstance(link, str) or link not in PROJECT_LINKS:
            return False
        return self._open_url(PROJECT_LINKS[link])

    def send_report(self, message: str, email: str) -> str | None:
        """pywebview runs each bridge call on a worker thread. Never overlap two sends."""
        if not self._sending_report.acquire(blocking=False):
            return None
        try:
            number = problem.send(message, email, app_version(), self._report_id)
            if number is not None:
                self._report_id = uuid4().hex
            return number
        finally:
            self._sending_report.release()

    def report_problem(self, how: str) -> bool:
        """Only open a fixed destination. Never accept a URL or document content from the page."""
        if how == "mail":
            return self._open_url(report.letter(self._language, app_version()))
        if how == "privacy":
            return self._open_url("https://heocr.org/" + ("en/" if self._language == "en" else "") + "privacy")
        if how == "gmail":
            return self._open_url(report.gmail(self._language, app_version()))
        return how == "page" and self._open_url(report.PAGE["en" if self._language == "en" else "he"])

    def _open_url(self, url: str) -> bool:
        try:
            if sys.platform == "darwin":
                return subprocess.run(["/usr/bin/open", url], check=False, timeout=5).returncode == 0
            if sys.platform == "win32":
                os.startfile(url)
                return True
        except (OSError, subprocess.SubprocessError):
            pass
        return False

    def third_party(self) -> str:
        return licences.about_text(engine.RESOURCES)

    # -- app -> page -------------------------------------------------------------------

    def _begin(self) -> bool:
        if not self._busy.acquire(blocking=False):
            return False
        self._cancel.clear()
        self._forget_progress()
        self._result = None
        self._checks = []
        self._previews.clear()
        self._saved = None
        return True

    def _push(self, function: str, payload: dict) -> None:
        if self._window is not None:
            self._window.evaluate_js(f"{function}({json.dumps(payload, ensure_ascii=False)})")

    def _progress(self, progress: engine.Progress) -> None:
        with self._progress_lock:
            now = time.monotonic()
            previous = self._last_progress
            if self._late is not None:
                self._late.cancel()
                self._late = None
            if (previous is not None and previous.stage == progress.stage == "pages"
                    and (progress.done + 1 != progress.total or previous.done == progress.done)
                    and now - self._last_push < PROGRESS_SECONDS):
                # Always announce the first and last page, even for fast text-layer PDFs. Anything else held back
                # is shown a moment later, unless a newer update comes first: the next step may be a long one.
                self._late = threading.Timer(PROGRESS_SECONDS, self._show_late, (progress,))
                self._late.daemon = True
                self._late.start()
                return
            self._show_progress(progress, now)

    def _show_progress(self, progress: engine.Progress, now: float) -> None:
        self._last_push = now
        self._last_progress = progress
        self._push("heocr.progress", {"stage": progress.stage, "done": progress.done, "total": progress.total,
                                      "step": progress.step, "line": progress.line, "lines": progress.lines})

    def _show_late(self, progress: engine.Progress) -> None:
        with self._progress_lock:
            if self._late is threading.current_thread():  # else a newer update, or the end, came first
                self._late = None
                self._show_progress(progress, time.monotonic())

    def _forget_progress(self) -> None:
        with self._progress_lock:
            if self._late is not None:
                self._late.cancel()
            self._late = self._last_progress = None

    def _start_batch_file(self, name: str, index: int, total: int) -> None:
        self._forget_progress()
        self._push("heocr.batchFile", {"name": name, "current": index, "total": total})

    def _run_folder(self, folder: Path) -> None:
        payload = {"kind": "batch_read_error"}
        try:
            result = batch.convert_folder(
                folder, self._start_batch_file, self._progress, self._cancel, language=self._language,
                model=self._menu_choice(), locations=self._locations,
            )
            files = [item["output"] for item in result.items if "output" in item]
            token = None
            target = result.report
            if target is None and files and result.directory is not None:
                target = result.directory / files[0]
            first = reveal.local_file(target) if target is not None else None
            if first is not None:
                token = uuid4().hex
                self._saved = (token, first)
            payload = {
                "kind": "batch",
                "name": folder.name or folder.anchor,
                "items": result.items,
                "total": result.total,
                "saved": len(files),
                "cancelled": result.cancelled,
                "directory": result.directory.name if result.directory is not None else None,
                "report_error": result.report is None,
                "reveal": token,
            }
        except Exception:
            traceback.print_exc()
        finally:
            self._forget_progress()
            self._busy.release()
        self._push("heocr.finished", payload)

    def _run(self, path: Path) -> None:
        try:
            result = engine.convert(path, report=self._progress, cancel=self._cancel, model=self._menu_choice())
            if self._cancel.is_set():
                # Unpaginated formats may complete without reaching a cancel checkpoint.
                raise engine.Cancelled()
            if result.kind == "ok":
                self._checks = self._locations(path, result.doc)
            self._result = result
            self._forget_progress()
            payload = {"kind": result.kind}
            if result.kind == "needs_converter":
                payload["hint"] = i18n.converter_hint(result.format)
            self._push("heocr.finished", payload)
        except engine.Cancelled as stopped:
            self._forget_progress()
            self._push("heocr.finished", {"kind": "cancelled", "done": stopped.done, "total": stopped.total})
        except Exception:  # noqa: BLE001 - shown to the user, never crashes the window
            traceback.print_exc()
            self._forget_progress()
            self._push("heocr.finished", {"kind": "error"})
        finally:
            self._busy.release()


def _bind_drop(window, api: Api) -> None:
    from webview.dom import DOMEventHandler

    def on_drop(event) -> None:
        files = (event.get("dataTransfer") or {}).get("files") or []
        for item in files:
            path = item.get("pywebviewFullPath")
            if path:
                api.start(path)
                return
        if files:
            window.evaluate_js("heocr.dropFailed()")

    window.dom.document.events.drop += DOMEventHandler(on_drop, prevent_default=True)
    if not os.environ.get("HEOCR_DESKTOP_WINDOW_CHECK"):
        threading.Thread(target=api._check_updates, daemon=True).start()
    # A file named on the command line (Windows "Open with", release screenshots) opens at once.
    first = next((a for a in sys.argv[1:] if not a.startswith("-") and Path(a).is_file()), None)
    if first:
        api.start(first)


def main() -> None:
    os.environ["HEOCR_NO_UPDATE_CHECK"] = "1"  # desktop owns its one check
    engine.install_offline_guard()
    engine.hide_child_consoles()

    smoke = os.environ.get("HEOCR_DESKTOP_SMOKE")
    if smoke:
        from heocr_desktop.smoke import run

        sys.exit(run(smoke, check_worksheet=True))

    import webview

    check = os.environ.get("HEOCR_DESKTOP_WINDOW_CHECK")  # load the window without showing it (window_check.py)
    if not check:
        model_updates.activate(app_version())
    language = i18n.load_language()
    api = Api()
    window = webview.create_window(
        APP_NAME,
        html=page_html(language),
        js_api=api,
        width=1100,
        height=780,
        min_size=(720, 520),
        text_select=True,
        background_color="#F7F7F5",
        hidden=bool(check),
    )
    api._window = window
    if check:
        from heocr_desktop import window_check

        window_check.stay_behind()
        window_check.watch(window, Path(check))

    def menu_action(action: str) -> None:
        window.evaluate_js(f"heocr.action({json.dumps(action)})")

    webview.settings["SHOW_DEFAULT_MENUS"] = False
    menu = menus.build(language, menu_action, window.destroy, sys.platform)
    webview.start(_bind_drop, (window, api), private_mode=True, http_server=False, menu=menu)
    if not check:
        self_update.on_quit(api._installer)


if __name__ == "__main__":
    main()
