"""The app's bridge to heocr: bundled Tesseract, progress, cancel, and the offline guard.

heocr itself is built from pinned upstream source. The bridge uses its document reading pipeline:

- **OCR** runs the Tesseract binary and models shipped inside the app (``resources/``), never
  one found on the system, so every user gets the same reading.
- **Conversion** (LibreOffice, for DOC/RTF/ODT/XLS/ODS/PPT/ODP) is off: the app ships no
  converter. On macOS, heocr can use the sandboxed system text reader for DOC and RTF.
- **Models** are the pinned stock Tesseract files: Hebrew ``heb`` and English ``eng`` for the numbers check.
  Passing ``ocr_model=None`` explicitly selects the stock language and never looks for a HeOCR model.
- **Mobile handwriting** supplies a bundled line reader when the user opts in. HeOCR decides which
  crops to try first and when to reconsider a weak print reading.
- **Progress** comes from wrapping heocr's per-page step. The wrapper calls the original with
  the same arguments, so the reading is byte for byte what ``heocr.extract`` gives.
"""

from __future__ import annotations

import hashlib
import inspect
import os
import socket
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field, replace
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from typing import Callable

import heocr

from heocr_desktop import models

RESOURCES = Path(__file__).resolve().parent / "resources"

# Formats that need a conversion hint when no local reader is available.
NEEDS_CONVERTER = {"doc", "rtf", "odt", "xls", "ods", "ppt", "odp"}

# The released desktop pin can predate the combined saved-file readers.
SAVED_FORMATS = all(find_spec("heocr." + name) is not None for name in ("html_source", "epub", "mail", "outlook"))
MAC_TEXT = sys.platform == "darwin" and find_spec("heocr.mac_text") is not None

# What the open dialog offers. heocr decides the format from the content, never the name.
SUPPORTED_SUFFIXES = (
    "pdf", "docx", "doc", "png", "jpg", "jpeg", "tif", "tiff",
    "xlsx", "pptx", "html", "htm", "gif", "bmp", "webp", "jp2",
) + (("epub", "mhtml", "mht", "eml", "msg") if SAVED_FORMATS else ()) + (("rtf",) if MAC_TEXT else ())


class Cancelled(Exception):
    """The user pressed Cancel before starting the next page."""

    def __init__(self, done: int = 0, total: int | None = None) -> None:
        super().__init__("Reading stopped")
        self.done = done
        self.total = total


# -- the offline guard ---------------------------------------------------------------------


class NetworkBlocked(OSError):
    pass


_LOOPBACK = ("127.0.0.1", "::1", "localhost")


def _is_loopback(address) -> bool:
    host = address[0] if isinstance(address, tuple) and address else address
    return isinstance(host, str) and (host in _LOOPBACK or host.startswith("127."))


def install_offline_guard() -> None:
    """Refuse every network connection from this process, except loopback.

    The document engine and web view have no network access. This turns that promise into a check: a library that
    tried would fail loudly instead of sending anything. Loopback stays open because some
    event loops build their wake-up pipe from a local socket pair.
    """
    os.environ["HEOCR_NO_UPDATE_CHECK"] = "1"  # including mobile and headless consumers
    if getattr(socket, "_heocr_offline", False):
        return
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def connect(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_loopback(address):
            raise NetworkBlocked(f"HeOCR is offline: refused a connection to {address!r}")
        return real_connect(self, address)

    def connect_ex(self, address):
        if self.family in (socket.AF_INET, socket.AF_INET6) and not _is_loopback(address):
            raise NetworkBlocked(f"HeOCR is offline: refused a connection to {address!r}")
        return real_connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):
        if host is not None and not _is_loopback(host if isinstance(host, str) else str(host)):
            raise NetworkBlocked(f"HeOCR is offline: refused to look up {host!r}")
        return real_getaddrinfo(host, *args, **kwargs)

    socket.socket.connect = connect
    socket.socket.connect_ex = connect_ex
    socket.getaddrinfo = getaddrinfo
    socket._heocr_offline = True


# -- Windows: no console window per Tesseract call -----------------------------------------


def hide_child_consoles() -> None:
    """On Windows a GUI app's console children each open a window; heocr runs Tesseract per line."""
    if sys.platform != "win32" or getattr(subprocess, "_heocr_hidden", False):
        return
    real_init = subprocess.Popen.__init__
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

    def __init__(self, *args, **kwargs):
        kwargs["creationflags"] = kwargs.get("creationflags", 0) | no_window
        return real_init(self, *args, **kwargs)

    subprocess.Popen.__init__ = __init__
    subprocess._heocr_hidden = True


# -- onnxruntime: no telemetry -------------------------------------------------------------


def handwriting_reader_available() -> bool:
    """onnxruntime is there to run heocr's handwriting line reader: in the desktop app, not in the phone apps."""
    import importlib.util

    return importlib.util.find_spec("onnxruntime") is not None


_mobile_handwriting: tuple[Callable, str] | None = None


def configure_mobile_handwriting(factory: Callable, model_sha256: str) -> None:
    global _mobile_handwriting
    from heocr.ocr import handwriting_lines

    with _hook_lock:
        if not getattr(handwriting_lines, "_heocr_mobile_hooked", False):
            released_enabled = handwriting_lines.enabled

            def enabled(doc):
                config = getattr(_hook_state, "mobile_handwriting", None)
                if config is not None and doc._ocr_settings is not None:
                    _attach_mobile_handwriting(doc, config)
                    return True
                return released_enabled(doc)

            # heocr enables its bundled reader only with its implicit print preset.
            # Honor the mobile toggle with the app's explicitly selected print preset too.
            handwriting_lines.enabled = enabled
            handwriting_lines._heocr_mobile_hooked = True
        _mobile_handwriting = factory, model_sha256


def mobile_handwriting_available() -> bool:
    return _mobile_handwriting is not None


def supports_auto_line() -> bool:
    """The released engine added the handwriting-first route in 0.4.16."""
    return "handwriting_auto_line" in inspect.signature(heocr.extract).parameters


def _attach_mobile_handwriting(doc, config) -> None:
    key = "_handwriting_lines_reader"
    if key in doc.__dict__:
        return
    factory, pin = config
    components = doc.components
    platform = "ios" if sys.platform == "ios" else "android"

    def read(image):
        result = factory().read(image)
        components[f"handwriting_reader:heocr-{platform}-int8"] = f"sha256:{pin}"
        return result

    doc.__dict__[key] = SimpleNamespace(read=read)
    # Block provenance follows the platform's bundled student. The component records its exact hash.
    doc.__dict__["_handwriting_lines_tool"] = (
        "heocr-reader-handwriting-mobile v1.0 INT8" if platform == "ios"
        else "heocr-reader-handwriting-mobile v1.4A QAT INT8"
    )


def quiet_onnxruntime() -> None:
    """Switch off the trace events Microsoft's onnxruntime builds emit on Windows (on by default there).

    heocr reads photos with onnxruntime. Windows may collect those events and send them to Microsoft, and
    the app promises that nothing is sent. Called before each reading, so before any model is loaded."""
    if sys.platform != "win32" or getattr(quiet_onnxruntime, "done", False):
        return
    try:
        import onnxruntime
    except ImportError:  # heocr then reads photos the ordinary way and says so (photo_detector_unavailable)
        return
    onnxruntime.disable_telemetry_events()
    quiet_onnxruntime.done = True


# -- bundled Tesseract ---------------------------------------------------------------------


_CONFIGURED: dict[str, Path] = {}


def configure(tesseract: str | os.PathLike[str] | None = None, tessdata: str | os.PathLike[str] | None = None) -> None:
    """Use a Tesseract and models from somewhere other than ``resources/``.

    For the Android app (``heocr_mobile``): Android runs an app's executables only from its
    native-library folder, so Tesseract ships there and its models in the app's own files.
    The desktop app never calls this.
    """
    if tesseract is not None:
        _CONFIGURED["tesseract"] = Path(tesseract)
    if tessdata is not None:
        _CONFIGURED["tessdata"] = Path(tessdata)


def tesseract_path() -> Path | None:
    """The Tesseract shipped in the app, or ``None`` in a development checkout without one."""
    if "tesseract" in _CONFIGURED:
        return _CONFIGURED["tesseract"]
    name = "tesseract.exe" if sys.platform == "win32" else "tesseract"
    candidate = RESOURCES / "tesseract" / name
    if candidate.is_file():
        return candidate
    # Development only: HEOCR_DESKTOP_DEV_TESSERACT points at a local build or a system one.
    dev = os.environ.get("HEOCR_DESKTOP_DEV_TESSERACT")
    return Path(dev) if dev else None


def tessdata_path() -> Path | None:
    if "tessdata" in _CONFIGURED:
        return _CONFIGURED["tessdata"]
    folder = RESOURCES / "tessdata"
    if (folder / "heb.traineddata").is_file():
        return folder
    dev = os.environ.get("HEOCR_DESKTOP_DEV_TESSDATA")
    return Path(dev) if dev else None


# -- one conversion ------------------------------------------------------------------------


@dataclass
class Progress:
    done: int = 0
    total: int | None = None
    stage: str = "reading"  # reading | pages | finishing
    step: str | None = None  # inside a page: one of STEPS, or None when heocr did not say. heocr calls this ``stage``
    line: int = 0  # lines finished in this step
    lines: int | None = None  # and how many it has, when it counts them


# heocr's names for what it does to a page. A name this app does not know is shown as reading, without a step.
STEPS = ("layout", "ocr", "lines", "order", "tables")


@dataclass
class Result:
    doc: "heocr.Document | None"
    seconds: float
    kind: str  # ok | needs_converter | unsupported | unreadable | empty
    format: str = ""
    routes: dict[str, int] = field(default_factory=dict)  # page route -> pages
    sources: dict[str, int] = field(default_factory=dict)  # block source -> blocks
    unread: int = 0
    ocr_available: bool = True
    notes: list[str] = field(default_factory=list)  # the app's own notes, e.g. "numbers_not_rechecked"
    chose: str | None = None  # the model menu's choice (models.CHOICES), or None: stock heb, no menu
    used: dict = field(default_factory=dict)  # models.used(doc): model, route_reason, choice


_hook_lock = threading.Lock()
_hook_state = threading.local()


def _install_page_hook() -> bool:
    """Wrap heocr's per-page step once, so each conversion can report its pages."""
    try:
        from heocr.pdf import reader
    except ImportError:  # pragma: no cover - a heocr without this module: progress stays indefinite
        return False
    with _hook_lock:
        if getattr(reader, "_heocr_desktop_hooked", False):
            return True
        original_page = getattr(reader, "_read_page", None)
        original_ocr = getattr(reader, "_ocr_page", None)
        if original_page is None:
            return False

        def _read_page(doc, index, *args, **kwargs):
            _tick(doc, index, image=False)
            return original_page(doc, index, *args, **kwargs)

        reader._read_page = _read_page
        if original_ocr is not None:
            # Images (and TIFF frames) are read through _ocr_page directly.
            def _ocr_page(doc, index, *args, **kwargs):
                if doc.format != "pdf":
                    _tick(doc, index, image=True)
                return original_ocr(doc, index, *args, **kwargs)

            reader._ocr_page = _ocr_page
        reader._heocr_desktop_hooked = True
        return True


def _tick(doc, index: int, image: bool) -> None:
    report = getattr(_hook_state, "report", None)
    if report is None:
        return
    if getattr(_hook_state, "cancel", None) is not None and _hook_state.cancel.is_set():
        raise Cancelled(done=index, total=doc.page_count)
    report(Progress(done=index, total=doc.page_count, stage="pages"))


def _reports_progress() -> bool:
    """Whether the installed heocr reports its own progress (``heocr.extract(progress=...)``), line by line."""
    return "progress" in inspect.signature(heocr.extract).parameters


def _follow(report, cancel):
    """heocr's progress callback: pass it on, and return exactly False to stop the reading, also inside a page.

    heocr's own ``step`` (a counter that rises with each stage of a page) is not needed here: the screen shows each count
    by itself. A page may be gone over several times or send no count at all, and lines may come in groups."""
    def follow(at) -> bool:
        if cancel is not None and cancel.is_set():
            return False
        if report is not None and at.stage not in ("open", "finish"):
            step = at.stage if at.stage in STEPS else None
            report(Progress(done=at.page, total=at.pages, stage="pages", step=step,
                            line=at.line if at.lines else 0, lines=at.lines or None))
        return True

    return follow


def summarize(doc) -> tuple[dict[str, int], dict[str, int]]:
    routes: dict[str, int] = {}
    for page in doc.pages:
        routes[page.route] = routes.get(page.route, 0) + 1
    sources: dict[str, int] = {}
    for block in doc.blocks:
        sources[block.source] = sources.get(block.source, 0) + 1
    return routes, sources


def _mac_text(path, doc):
    """Use only the engine's sandboxed text reader. Never discover or start LibreOffice."""
    from heocr.mac_text import read_text

    # Identification and the input size limit have already run. A replacement
    # between reads must not be passed to the importer under the old record.
    with open(path, "rb") as source:
        data = source.read(doc.size + 1)
    if hashlib.sha256(data).hexdigest() != doc.sha256:
        return doc
    result = replace(doc, blocks=[], components=dict(doc.components), options=dict(doc.options),
                     flags=[f for f in doc.flags if f != "not_read"],
                     unread=[u for u in doc.unread if u.reason != "converter_unavailable"])
    read_text(data, result)
    return result


def convert(
    path: str | os.PathLike[str],
    report: Callable[[Progress], None] | None = None,
    cancel: threading.Event | None = None,
    model: str | None = None,
    *,
    ocr_lang: str = "heb",
    handwriting_lines: bool | None = None,
    handwriting_auto_line: bool = False,
) -> Result:
    """Read one file with heocr, as the app does: bundled OCR, no conversion, no downloads.

    ``model`` is the model menu's choice (``models.CHOICES``: Automatic or one of the four). Without it
    the app reads with stock Tesseract ``heb``, as it has since #62."""
    own_progress = _reports_progress()
    if not own_progress:
        _install_page_hook()
    quiet_onnxruntime()
    tess = tesseract_path()
    tessdata = tessdata_path()
    if tessdata is not None:
        os.environ["TESSDATA_PREFIX"] = str(tessdata)
    _hook_state.report = None if own_progress else report
    _hook_state.cancel = None if own_progress else cancel
    at_page = Progress()
    _hook_state.mobile_handwriting = _mobile_handwriting if handwriting_lines else None
    started = time.monotonic()
    try:
        if report:
            report(Progress(stage="reading"))
        # Without a menu choice, select the stock model explicitly even if the upstream default changes.
        ocr_model = models.ocr_model(model) if model is not None else None
        options = dict(
            ocr=tess is not None, tesseract=str(tess) if tess else None,
            convert=False, ocr_lang=ocr_lang, ocr_model=ocr_model,
            # Mobile passes its saved setting or platform default. Desktop keeps the released reader.
            handwriting_lines=(handwriting_reader_available() if handwriting_lines is None
                               else handwriting_lines and mobile_handwriting_available()),
        )
        # The upstream first pass requires the implicit default Hebrew print preset.
        if (handwriting_auto_line and _hook_state.mobile_handwriting and tess is not None
                and model == models.DEFAULT and ocr_lang == "heb" and supports_auto_line()):
            options["handwriting_auto_line"] = True
        notes: list[str] = []
        if own_progress:
            def remember(progress):
                nonlocal at_page
                at_page = progress
                if report:
                    report(progress)

            options["progress"] = _follow(remember, cancel)
        try:
            doc = heocr.extract(str(path), **options)
            if (MAC_TEXT and doc.format in ("doc", "rtf")
                    and any(u.reason == "converter_unavailable" for u in doc.unread)):
                doc = _mac_text(path, doc)
            if "email_attachments_not_read" in doc.flags:
                notes.append("attachments")
            if "textutil_text_only" in doc.flags:
                notes.append("mac_text")
        except getattr(heocr, "Cancelled", ()):  # a BaseException: ``except Exception`` would miss it
            raise Cancelled(done=at_page.done, total=at_page.total) from None
    finally:
        _hook_state.report = None
        _hook_state.cancel = None
        _hook_state.mobile_handwriting = None
    if report:
        total = doc.page_count if doc.format == "pdf" else None
        report(Progress(done=total or 0, total=total, stage="finishing"))
    seconds = time.monotonic() - started
    routes, sources = summarize(doc)
    document_unread = {u.reason for u in doc.unread if u.scope == "document"}
    if doc.format in NEEDS_CONVERTER and document_unread & {"converter_unavailable", "conversion_failed"}:
        kind = "needs_converter"
    elif "format_not_supported" in document_unread:
        kind = "unsupported"
    elif "not_read" in doc.flags or document_unread & {"pdf_unreadable", "pdf_encrypted"}:
        kind = "unreadable"
    elif not doc.text.strip():
        kind = "empty"
    else:
        kind = "ok"
    return Result(
        doc=doc,
        seconds=seconds,
        kind=kind,
        format=doc.format,
        routes=routes,
        sources=sources,
        unread=len(doc.unread),
        ocr_available=tess is not None,
        notes=notes,
        chose=models.normalise(model) if model is not None else None,
        used=models.used(doc) if model is not None else {},
    )
