"""HeOCR for Android: open, share or photograph a document and get its Hebrew text out.

The reading is the desktop's: the same ``heocr_desktop.engine`` around heocr, with the bundled
Tesseract and models. Documents come from the system picker, from another app's share sheet
("Share" → HeOCR), from "Open with", or from the camera (docs/mobile-design.md, section 5).

The whole screen is one WebView page (design/android/SPEC.md, approach B; ``heocr_mobile.screens``).
Every control is a link with an app address; ``navigate`` cancels the navigation and runs the action.
"""

from __future__ import annotations

import asyncio
import functools
import threading
import json
import re
import shutil
import sys
import time
import traceback
from functools import partial
from dataclasses import replace
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import parse_qs

import toga
from toga.style import Pack

from heocr_desktop import diagnostics, engine, exports, i18n, models, report
from heocr_mobile import __version__, back, camera, photo_quality, preferences, result_image, screens, unsure, view

IOS = sys.platform == "ios"
if IOS:
    from heocr_mobile import ios_device as device
else:
    from heocr_mobile import device

# heocr:<action> -> the HeOCR method that runs it (design/android/SPEC.md, section 9).
ACTIONS = {
    "photo": "take_photo", "gallery": "pick_picture", "open": "open_file",
    "sample": "read_sample", "cancel": "cancel", "save-xlsx": "save_xlsx",
    "home": "go_home", "back": "on_back", "about": "show_about", "save-docx": "save_docx", "save-txt": "save_txt",
    "copy": "copy", "diagnostics": "copy_diagnostics", "licences": "show_licences",
    "more": "open_sheet", "dismiss": "close_sheet", "next": "next_step",
    "share": "open_share_sheet", "share-text": "share", "share-txt": "share_txt",
    "share-docx": "share_docx", "share-json": "share_json",
    "side": "show_side", "unsure": "show_unsure", "open-saved": "open_saved", "retry": "retry",
    "settings": "show_settings", "set-kind": "set_kind", "set-reading-language": "set_reading_language",
    "set-handwriting": "set_handwriting",
    "app-language": "open_app_language", "saved-readings": "show_saved_readings", "view-saved": "view_saved_reading",
    "delete-saved": "delete_saved_part", "confirm-clear-saved": "confirm_clear_saved", "clear-saved": "clear_saved",
    "read-anyway": "read_anyway", "report": "report_problem",
}
TOAST_SECONDS = 4
TOAST_ACTION_SECONDS = 8  # a toast with an action (Open) stays longer (SPEC 8.10)


# A fixed-position sheet hides the result visually. Keep its controls out of Android's
# accessibility tree too, while leaving the sheet and its dismiss button reachable.
FOCUS_SHEET = "" if IOS else """
    document.querySelector('.sheet.open a')?.focus();
    document.querySelectorAll('body > header, body > main, body > footer, #toast')
        .forEach(el => el.inert = true);
"""
RESTORE_RESULT = "" if IOS else """
    document.querySelectorAll('body > header, body > main, body > footer, #toast')
        .forEach(el => el.inert = false);
    const trigger = document.querySelector('.unsure.active') ||
        document.querySelector('footer a[href="heocr:' + document.querySelector('.sheet.open')?.id + '"]');
    trigger?.focus({preventScroll: true});
"""


def guarded(handler):
    """An action that cannot fail silently: Toga drops exceptions from async handlers, so log the
    error's type and where it happened (never document text), and show the problem screen."""

    @functools.wraps(handler)
    async def run(self, *args, **kwargs):
        try:
            return await handler(self, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            where = traceback.extract_tb(exc.__traceback__)[-1]
            self.last_error = f"{handler.__name__}:{type(exc).__name__}"
            print(f"HeOCR {handler.__name__}: error {type(exc).__name__} at {Path(where.filename).name}:{where.lineno}", flush=True)
            self.problem("error")

    return run


OWN_NAMES = {"sample.png", "photo.jpg", "photo.png", camera.DOCUMENT_NAME, *camera.PICTURES_NAME.values()}


def save_formats(doc):
    """Android and desktop can save recognized tables. iOS saves through its share sheet."""
    return exports.formats() if IOS else exports.desktop_formats(doc)


def log_name(name: str) -> str:
    """A document in the device log: a name the app gave, or only its type. The user's own file name can say a lot."""
    if name in OWN_NAMES:
        return name
    suffix = Path(name).suffix.lower()
    return "document" + (suffix if re.fullmatch(r"\.[a-z0-9]{1,5}", suffix) else "")


def _plain(value, depth=0):
    """A signal's numbers, flags and short codes for the log; nothing that could be text."""
    if isinstance(value, dict) and depth < 3:
        return {str(k): _plain(v, depth + 1) for k, v in value.items()}
    if isinstance(value, (bool, int, float)) or value is None:
        return value
    if isinstance(value, str) and len(value) <= 24 and value.replace("_", "").replace("-", "").replace(".", "").isalnum() and value.isascii():
        return value
    return "<omitted>"


def base_name(name: str) -> str:
    """A file's name without its type. A date at the end ("letter 3.12.2026") is not a type."""
    path = Path(name)
    return path.stem if re.fullmatch(r"\.[A-Za-z][A-Za-z0-9]{1,5}", path.suffix) else path.name


cold_start = True  # until the app has started once in this process


class HeOCR(toga.App):
    def startup(self):
        global cold_start
        if IOS:
            device.prepare()
        else:
            # Stay offline from the first screen. Set up the readers on the reading worker.
            engine.install_offline_guard()
        if cold_start:  # else Android rebuilt the screen (dark theme, split screen), and a reading may still use its file
            camera.clear_abandoned_sessions(Path(self.paths.cache))
        cold_start = False
        self.private_storage = device.private_storage()
        self.choices = preferences.read_choices(self.private_storage, android=not IOS)
        self.saved_readings = preferences.SavedReadings(self.private_storage)
        self.active_saved_id = None
        self.before_settings = "home"
        self.before_saved = "settings"
        self.before_saved_item = "saved"

        self.lang = device.language()
        self.t = screens.strings(self.lang)  # the design's approved strings
        if IOS:
            self.t = device.apply_strings(self.t, self.lang)
            device.prepare_look()
        self.d = i18n.STRINGS[self.lang]  # the desktop's: counts, times, document labels
        self.doc = None
        self.name = "heocr"
        self.source = None  # (path, name, photo) of the last reading, for "next" on a problem screen
        self.problem_kind = ""
        self.problem_file = None
        self.reading = None  # a token for the reading in progress; Cancel drops it
        self.refresh_reading = None
        self.camera_active = False
        self.incoming = False  # a document is being copied in from another app
        if IOS:
            self.ios_importing = False
        self.last = None  # (engine result, input bytes, declared bytes) of the last reading, for diagnostics
        self.last_error = None
        self.screen = "home"
        self.before_about = "home"
        self.sheet = ""
        self.document_io = asyncio.Lock()
        self.annotations = unsure.Annotations()
        self.side_position = 0
        self.image_request = None
        self.result_name = ""
        self.result_page = ""
        self.reading_page = ""
        self.toast_id = 0
        self.saved = None  # (address, MIME type) of the last saved file, for Open
        self.stop = None  # the threading.Event that stops the reading in progress
        initial_page = {"content": self.home_html()} if IOS else {}
        self.webview = toga.WebView(style=Pack(flex=1), on_navigation_starting=self.navigate,
                                   on_webview_load=self.loaded, **initial_page)
        window = toga.Window if IOS else toga.MainWindow
        self.main_window = window(title=self.formal_name, on_gain_focus=self.on_focus)
        self.main_window.content = self.webview
        back.handler = self.on_back
        activity = self._impl.native
        # Before the first page: the WebView's scale and text size (SPEC 3.7).
        zoom = device.configure_webview(self.webview._impl.native, activity)
        if not IOS:
            self.go_home_now()
        self.main_window.show()
        if IOS:
            device.style_window(self)
            self.ios_activation = device.on_activation(self, self.ios_returned)
            self.ios_text_size = device.on_text_size(self, self.ios_text_size_changed)
            self.ios_back_swipe = device.add_back_swipe(self, self.webview._impl.native)
            self.check_ios_share()
        # The design draws its own app bar (SPEC 6.1): hide the Material one, colour the system bars.
        if not IOS:
            bar = activity.getSupportActionBar()
            if bar is not None:
                bar.hide()
            device.style_system_bars(activity)
            device.follow_configuration(self, self.configuration_changed)
        print(f"HeOCR screen: night={device.night(activity)} text_zoom={zoom}", flush=True)

    def configuration_changed(self):
        """Android: another theme, text size or window size. The page and a reading in progress stay as they are."""
        try:
            activity = self._impl.native
            zoom = device.configure_webview(self.webview._impl.native, activity)
            device.allow_zoom(self.webview._impl.native, self.screen in ("result", "licences"))
            device.restyle(activity)
            print(f"HeOCR configuration: screen={self.screen} night={device.night(activity)} text_zoom={zoom}", flush=True)
            self.loop.call_soon(self.loop.call_later, 1, lambda: self.measure(self.screen, "theme"))
        except Exception as exc:  # noqa: BLE001 - the page is still usable in its old look
            print(f"HeOCR configuration: error {type(exc).__name__}", flush=True)

    # -- the page and its links --------------------------------------------------------------

    def show(self, page: str, screen: str):
        self.screen = screen
        self.sheet = ""
        self.image_request = None
        # The reading can be pinch-zoomed (a document to read closely); the app's screens cannot.
        device.allow_zoom(self.webview._impl.native, screen in ("result", "licences"))
        # A long reading must not stop because the screen timed out and the phone slept.
        device.keep_awake(self._impl.native, self.reading is not None)
        self.webview.set_content("about:blank", page)
        print(f"HeOCR screen {screen}", flush=True)

    def loaded(self, widget, **kwargs):
        """Each page load: the page's own zoom and width in CSS pixels, measured in the page (for CI)."""
        screen = self.screen
        try:
            if IOS:  # a page kept from before may carry another text size
                self.apply_text_size()
            if screen == "reading" and self.refresh_reading is not None:
                self.refresh_reading()
            if screen == "side":
                self.js((screens.HERE / "side.js").read_text("utf-8"))
        except Exception as exc:  # noqa: BLE001 - the page itself is already shown
            print(f"HeOCR page {screen}: not refreshed ({type(exc).__name__})", flush=True)
        self.measure(screen, "page")
        # The first page can load before the WebView has its real size (width=100 on Android 15), so measure once more.
        # Toga's Android loop does not wake for a timer set from outside it, so the timer is set from inside.
        again = lambda: self.measure(screen, "size") if self.screen == screen else None  # noqa: E731
        self.loop.call_soon(self.loop.call_later, 2, again)

    def measure(self, screen: str, what: str):
        def report(result):
            print(f"HeOCR {what} {screen}: {result}", flush=True)

        try:
            self.webview.evaluate_javascript(
                "'zoom=' + (window.visualViewport ? visualViewport.scale : 0) + ' width=' + innerWidth + ' dpr=' + devicePixelRatio"
                " + ' dark=' + matchMedia('(prefers-color-scheme: dark)').matches",
                on_result=report,
            )
        except Exception as exc:  # noqa: BLE001 - diagnostics only
            print(f"HeOCR {what} {screen}: not measured ({type(exc).__name__})", flush=True)

    def js(self, code: str):
        """Change the page in place (a toast, the sheet, the elapsed time): the page itself has no script."""
        self.webview.evaluate_javascript(code)

    def navigate(self, widget, url: str, **kwargs) -> bool:
        """Every tap on a link: run the app action, open a website in the browser, never navigate."""
        url = str(url)
        if url.startswith("heocr:"):
            action, _, query = url[len("heocr:"):].partition("?")
            name = ACTIONS.get(action)
            print(f"HeOCR action {action}", flush=True)
            if name is not None:
                args = parse_qs(query, max_num_fields=2) if query else {}
                if action in ("side", "unsure"):
                    result = getattr(self, name)(**{key: int(values[0]) for key, values in args.items()
                                                   if key in ("mark", "page") and values[0].isascii()
                                                   and values[0].isdigit() and len(values[0]) <= 8
                                                   and (action == "side" or key == "mark")})
                elif action in ("set-kind", "set-reading-language", "set-handwriting", "view-saved", "delete-saved"):
                    result = getattr(self, name)(args.get("value", [""])[0])
                else:
                    result = getattr(self, name)()
                if asyncio.iscoroutine(result):
                    asyncio.get_running_loop().create_task(result)
        elif url.startswith("https://"):
            device.open_in_browser(self._impl.native, url)
        return False

    def on_back(self) -> bool:
        """System Back (SPEC 3.5): sheet → close; reading → cancel; any other screen → Home; Home → leave.
        About opened from a result goes back to that result rather than losing it."""
        if self.sheet:
            self.close_sheet()
        elif self.screen == "reading":
            self.cancel()
        elif self.screen == "side":
            self.show(self.result_page, "result")
        elif self.screen == "licences":
            self.show_about()
        elif self.screen == "about" and self.before_about == "settings":
            self.show_settings()
        elif self.screen == "settings" and self.before_settings == "reading" and self.reading is not None:
            self.show(self.reading_page, "reading")
        elif self.screen == "settings" and self.before_settings == "result" and self.result_page:
            self.show(self.result_page, "result")
        elif self.screen == "saved":
            if self.before_saved == "home":
                self.go_home()
            else:
                self.show_settings()
        elif self.screen == "saved-item" and self.before_saved_item == "home":
            self.go_home()
        elif self.screen in ("saved-item", "confirm-saved"):
            self.show_saved_readings()
        elif self.screen == "about" and self.before_about == "result" and self.result_page:
            self.show(self.result_page, "result")
        elif self.screen != "home":
            self.go_home()
        else:
            return False
        return True

    def back_swipe(self):
        """iPhone: a swipe from the edge is Back. It leaves a reading alone: only Cancel ends one."""
        if self.screen != "reading" and device.controller(self).presentedViewController is None:
            self.on_back()

    def ios_returned(self):
        """iPhone: back in the app, perhaps with another theme or something shared meanwhile."""
        device.style_window(self)
        self.check_ios_share()

    def ios_text_size_changed(self):
        """iPhone: the text size changed in Settings or Control Center. The page keeps its place."""
        screens.text_percent = device.text_percent()
        self.apply_text_size()

    def apply_text_size(self):
        percent = screens.text_percent
        large = str(percent >= screens.LARGE_TEXT).lower()
        self.js(f"document.documentElement.style.webkitTextSizeAdjust='{percent}%';"
                f"document.body.classList.toggle('ax',{large});")

    def toast(self, text: str, sub: str = "", action: tuple[str, str] | None = None):
        """A confirmation over the page (SPEC 8.10), gone after four seconds, eight with an action.
        ``text`` and ``sub`` are markup; ``action`` is (label, app address)."""
        self.toast_id += 1
        mine = self.toast_id
        markup = screens.toast(text, sub, low=self.screen != "result", action=action)
        def report(visible):
            # CI observes the WebView before the transient confirmation expires.
            if visible is True:
                print("HeOCR toast shown", flush=True)

        self.webview.evaluate_javascript(
            "(function(){var o=document.getElementById('toast');if(o)o.remove();"
            f"document.body.insertAdjacentHTML('beforeend',{json.dumps(markup)});"
            "return document.getElementById('toast').getBoundingClientRect().height > 0;})()",
            on_result=report,
        )

        async def leave():
            await asyncio.sleep(TOAST_ACTION_SECONDS if action else TOAST_SECONDS)
            if self.toast_id == mine:
                self.js("(function(){var o=document.getElementById('toast');if(o)o.remove();})()")

        asyncio.get_running_loop().create_task(leave())

    # -- screens -------------------------------------------------------------------------------

    def go_home_now(self):
        self.show(self.home_html(), "home")

    def home_html(self):
        handwriting = not IOS and self.choices.handwriting and device.handwriting_available()
        return screens.home(self.t, self.lang, self.saved_readings.entries()[:5], handwriting=handwriting)

    def go_home(self):
        """Home. A reading in progress stops at its next page: one left running would hold up the next document."""
        if self.reading is not None and self.stop is not None:
            self.stop.set()
        self.reading = None
        self.go_home_now()

    def show_settings(self):
        if self.screen in ("home", "reading", "result"):
            self.before_settings = self.screen
        self.show(screens.settings(
            self.t, self.lang, self.choices, device.model_files(), shutil.disk_usage(self.private_storage).free,
            self.saved_readings.size(), device.app_locale_available(),
        ), "settings")

    def set_kind(self, value=""):
        installed = {key for key, _ in device.model_files()}
        if self.screen == "settings" and self.choices.language == "heb" and value in preferences.KINDS:
            if value == "auto" or value in installed:
                self.choices = replace(self.choices, kind=value)
                preferences.save_choices(self.private_storage, self.choices)
                self.show_settings()

    def set_reading_language(self, value=""):
        if self.screen == "settings" and value in preferences.LANGS:
            self.choices = replace(self.choices, language=value)
            preferences.save_choices(self.private_storage, self.choices)
            self.show_settings()

    def set_handwriting(self, value=""):
        if self.screen != "settings" or not (engine.mobile_handwriting_available() if IOS else device.handwriting_available()):
            return
        if value in ("on", "off") or (value == "auto" and self.choices.can_try_handwriting_first()):
            self.choices = replace(self.choices, handwriting=value != "off", handwriting_auto_line=value == "auto")
            preferences.save_choices(self.private_storage, self.choices)
            self.show_settings()

    def open_app_language(self):
        if self.screen == "settings" and device.app_locale_available():
            device.open_app_locale(self._impl.native)

    def show_saved_readings(self):
        if self.screen in ("home", "settings"):
            self.before_saved = self.screen
        self.show(screens.saved_readings(self.t, self.lang, self.saved_readings.entries()), "saved")

    def confirm_clear_saved(self):
        if IOS:
            return self.confirm_clear_saved_ios()
        if self.screen == "saved":
            self.show(screens.saved_readings(self.t, self.lang, self.saved_readings.entries(), confirm=True),
                      "confirm-saved")

    @guarded
    async def confirm_clear_saved_ios(self):
        if self.screen != "saved":
            return
        if await device.choose(self, None, ((self.t["delete_all"], "all"),), message=self.t["delete_confirm"],
                               destructive=True):
            self.clear_saved()

    def forget_current_reading(self):
        if self.active_saved_id is None:
            return
        self.active_saved_id = self.doc = self.last = None
        self.result_page = ""
        self.before_settings = "home"
        if self.source is not None:
            path = self.source[0]
            cache = Path(self.paths.cache)
            if path in (cache / "photo.jpg", cache / "photo.png", cache / camera.DOCUMENT_NAME, cache / "incoming" / "incoming"):
                path.unlink(missing_ok=True)
        self.source = None

    def clear_saved(self):
        if self.screen == ("saved" if IOS else "confirm-saved"):
            self.saved_readings.clear()
            self.forget_current_reading()
            if not self.busy():
                camera.clear_copies(Path(self.paths.cache))
            self.show_saved_readings()

    def delete_saved_part(self, value=""):
        key, _, part = value.partition("-")
        if self.screen == "saved" and preferences.RESULT_ID.fullmatch(key) and part in ("text", "photo"):
            self.saved_readings.delete(key, part)
            if key == self.active_saved_id:
                self.forget_current_reading()
            self.show_saved_readings()

    @guarded
    async def view_saved_reading(self, value=""):
        key, _, part = value.partition("-")
        origin = self.screen
        if origin not in ("home", "saved") or not preferences.RESULT_ID.fullmatch(key) or part not in ("text", "photo"):
            return
        item = self.saved_readings.get(key)
        if item is None or not getattr(item, part):
            return
        folder = self.saved_readings.folder(key)
        if part == "text":
            page = screens.saved_reading(self.t, self.lang, item.name, text=(folder / "text.txt").read_text("utf-8"))
        else:
            photos = await asyncio.to_thread(device.saved_photo_uris, folder / "photo")
            if self.screen != origin or self.saved_readings.get(key) != item:
                return
            page = screens.saved_reading(self.t, self.lang, item.name, photos=photos)
        self.before_saved_item = origin
        self.show(page, "saved-item")

    def show_about(self):
        if self.screen in ("home", "result", "settings"):
            self.before_about = self.screen
        back_to = "back" if self.before_about in ("result", "settings") else "home"
        self.show(screens.about(self.t, self.lang, self.versions(), back=back_to), "about")

    def report_problem(self):
        """Open a letter to us in the phone's mail app. The person fills it in and sends it; the app itself sends nothing."""
        url = report.letter(self.lang, self.versions()["app"], device.system())
        if not device.write_mail(self._impl.native, url):
            self.toast(self.t["report_failed"], self.t["report_failed_sub"])

    def show_licences(self):
        text = (device.RESOURCES / "THIRD_PARTY_LICENSES.md").read_text("utf-8")
        self.show(screens.licences(self.t, self.lang, text), "licences")

    def open_sheet(self, sheet="more"):
        self.close_sheet()
        self.sheet = sheet
        self.js(f"document.getElementById('{sheet}').classList.add('open');" + FOCUS_SHEET)

    def open_share_sheet(self):
        if IOS:
            return self.choose_share_ios()
        self.open_sheet("share")

    @guarded
    async def choose_share_ios(self):
        self.close_sheet()
        options = [(self.t["sh_text"], "text")]
        options += [(f'{self.t["sh_" + kind]} (.{kind})', kind) for kind in ("txt", "docx", "json") if kind in exports.formats()]
        choice = await device.choose(self, self.t["share_as"], options, message=self.result_name)
        if choice is not None:
            await self.share(None if choice == "text" else choice)

    def close_sheet(self):
        self.image_request = None
        if self.sheet:
            self.sheet = ""
            self.js("(() => {" + RESTORE_RESULT + """
                document.querySelectorAll('.sheet.open, .unsure.active').forEach(el => el.classList.remove('open', 'active'));
                document.getElementById('dynamic-sheet')?.remove();
            })()""")

    async def page_raster(self, page, doc):
        # PDFium calls must not overlap a reading of a newly shared document.
        path = self.source[0]
        async with self.document_io:
            try:
                return await asyncio.to_thread(result_image.raster, path, page, doc.format)
            except (OSError, ValueError, IndexError, RuntimeError):
                return None

    @guarded
    async def show_unsure(self, mark=-1):
        if self.screen != "result" or not 0 <= mark < len(self.annotations.marks):
            return
        annotation = self.annotations.marks[mark]
        doc = self.doc
        page = next((p for p in result_image.pages_for(doc) if p.index == annotation.page), None)
        box = result_image.box_on_page(annotation.box, page)
        self.close_sheet()
        request = self.image_request = object()
        preview = await self.page_raster(page, doc) if box else None
        if self.image_request is not request:
            if preview:
                preview.close()
            return
        picture = None
        if preview is not None:
            with preview:
                cropped, translated = result_image.crop(preview, box)
                with cropped:
                    picture = (result_image.image_uri(cropped), translated)
        self.sheet = "explanation"
        markup = json.dumps(screens.unsure_sheet(self.t, annotation, mark, picture, page is not None))
        self.js(f"""document.getElementById('unsure-{mark}')?.classList.add('active');
                    document.body.insertAdjacentHTML('beforeend', '<div id="dynamic-sheet"></div>');
                    document.getElementById('dynamic-sheet').innerHTML = {markup};
                    document.getElementById('explanation').querySelector('.why-actions a').focus();""" + FOCUS_SHEET)

    @guarded
    async def show_side(self, page=None, mark=None):
        partial = not IOS and self.screen == "problem" and self.problem_kind == "partial" and page is not None
        if self.screen not in ("result", "side") and not partial:
            return
        origin = self.screen
        if origin == "side" and page is None and mark is None:
            self.show(self.result_page, "result")
            return
        doc = self.doc
        pages = result_image.pages_for(doc)
        if not pages:
            return
        position = self.side_position if page is None else page
        annotation = self.annotations.marks[mark] if mark is not None and 0 <= mark < len(self.annotations.marks) else None
        if annotation:
            position = next((i for i, p in enumerate(pages) if p.index == annotation.page), position)
        if not 0 <= position < len(pages):
            return
        record_page = pages[position]
        lines = list(result_image.lines_on_page(doc, record_page))
        unread = () if IOS else getattr(doc, "unread", ())
        selected = -1 if unread else 0
        if annotation:
            selected = result_image.nearest_line(lines, result_image.box_on_page(annotation.box, record_page))
        self.close_sheet()
        request = self.image_request = object()
        image = await self.page_raster(record_page, doc)
        if self.image_request is not request:
            if image:
                image.close()
            return
        try:
            markup = screens.side(self.t, self.lang, self.result_name, save_formats(doc),
                                  pages, record_page, image, lines, selected, unread)
        finally:
            if image:
                image.close()
        self.side_position = position
        self.show(markup, "side")

    def problem(self, kind: str, body: str | None = None, *, picture=None, image=False):
        self.reading = None
        self.problem_kind = kind
        photo = bool(self.source and self.source[2])
        self.show(screens.problem(self.t, self.d, self.lang, kind, photo=photo, body=body,
                                  file=self.problem_file, picture=picture, image=image,
                                  doc=self.doc if kind == "partial" else None), "problem")

    @guarded
    async def read_anyway(self):
        if self.screen == "problem" and self.problem_kind in ("dark", "blurred") and self.source:
            path, name, photo = self.source
            await self.read(path, name, photo=photo, check_quality=False)

    def next_step(self):
        """Run the primary action for the current problem screen."""
        if self.screen != "problem":
            return None
        if self.problem_kind == "partial":
            self.show(self.result_page, "result")
            return None
        if self.problem_kind == "empty" and self.source and self.source[2]:
            return self.take_photo()
        return self.open_file()

    def versions(self) -> dict[str, str]:
        import heocr

        tesseract = "unknown"
        try:
            info = json.loads((device.RESOURCES / "BUILD_INFO.json").read_text("utf-8"))
            tesseract = str(info["tesseract_builds"][0].get("tesseract", "unknown"))
        except (OSError, ValueError, KeyError, IndexError):
            pass
        return {"app": self.version or __version__, "heocr": getattr(heocr, "__version__", "unknown"), "tesseract": tesseract}

    # -- where documents come from ---------------------------------------------------------

    def on_focus(self, window, **kwargs):
        """A document shared to HeOCR, or opened with it: at launch, or while the app was open."""
        if IOS:
            return
        activity = self._impl.native
        uris = device.incoming_uris(activity.getIntent())
        if not uris:
            return
        # Mark it handled, so coming back to the app later does not read it again.
        activity.setIntent(device._jclass("android.content.Intent")())
        asyncio.get_running_loop().create_task(
            self.read_pictures(uris, shared=True) if len(uris) > 1 else self.read_uri(uris[0], shared=True))

    def pick_picture(self):
        return self.open_file(picture=True)

    @guarded
    async def open_file(self, *, picture=False):
        if IOS:
            await self.open_ios_file(picture=picture)
            return
        intent = device.pick_picture_intent() if picture else device.open_document_intent()
        done = asyncio.get_running_loop().create_future()
        self._impl.start_activity(intent, on_complete=lambda code, data: done.set_result(data))
        uris = device.picked_uris(await done)
        if len(uris) > 1:
            await self.read_pictures(uris)
        elif uris:
            await self.read_uri(uris[0])

    @guarded
    async def read_pictures(self, uris, shared: bool = False):
        """Android: several pictures, picked or shared, are copied, joined in order and read as one document."""
        if shared:
            await self.reading_over()
        if self.reading is not None or self.camera_active:
            return
        self.camera_active = True  # one set of pictures at a time, and no scan over it
        self.problem_file = None
        cache = Path(self.paths.cache)
        output = cache / camera.DOCUMENT_NAME
        try:
            cache.mkdir(parents=True, exist_ok=True)
            self.toast(self.t["reading_title"])
            with TemporaryDirectory(prefix=camera.SESSION_PREFIX, dir=cache) as work:
                session = Path(work)

                def gather():
                    pages, total = [], 0
                    for i, uri in enumerate(uris):
                        declared = device.declared_size(uri)
                        path, copied = device.copy_to(uri, session)
                        total += copied
                        if declared is not None and declared > 0 and copied < declared:
                            raise OSError("incomplete copy")
                        if total > device.MAX_BYTES:
                            raise ValueError("Pictures exceed the app's input limit")
                        device.make_readable(path)
                        pages.append(path.replace(session / f"page-{i}"))
                    camera.write_pages(pages, session / output.name, output)

                await asyncio.to_thread(gather)
        except Exception as exc:  # noqa: BLE001 - shown to the user; details stay on the phone
            self.last_error = f"incoming:{type(exc).__name__}"
            print(f"HeOCR incoming pictures: error {type(exc).__name__}", flush=True)
            self.problem("unreadable")
            return
        finally:
            self.camera_active = False
        print(f"HeOCR incoming pictures: count={len(uris)}", flush=True)
        if self.reading is None:
            await self.read(output, camera.PICTURES_NAME[self.lang], photo=True)

    async def open_ios_file(self, *, picture):
        if self.ios_importing or self.reading is not None or device.controller(self).presentedViewController is not None:
            return
        self.ios_importing = True
        try:
            cache = Path(self.paths.cache)
            cache.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix="heocr-import-", dir=cache) as work:
                selected = await device.pick_file(self, Path(work), picture=picture)
                if isinstance(selected, list):
                    combined = Path(work) / camera.PICTURES_NAME[self.lang]
                    self.toast(self.t["reading_title"])
                    await asyncio.to_thread(camera.write_pages, selected, Path(work) / "staged.tiff", combined)
                    selected = combined
                if selected is not None:
                    await self.read_ios_document(selected)
        finally:
            self.ios_importing = False

    def check_ios_share(self):
        self.loop.create_task(self.read_ios_share())

    @guarded
    async def read_ios_share(self):
        await self.reading_over()
        if (self.ios_importing or self.camera_active or self.reading is not None
                or device.controller(self).presentedViewController is not None):
            return
        self.ios_importing = True
        try:
            cache = Path(self.paths.cache)
            cache.mkdir(parents=True, exist_ok=True)
            # Every document that waits is read, oldest first, and kept in the saved readings. One that needs the user
            # (a problem screen), or going Home, leaves the rest for the next visit.
            while True:
                with TemporaryDirectory(prefix="heocr-import-", dir=cache) as work:
                    document = await asyncio.to_thread(device.receive_shared_document, Path(work))
                    if document is None:
                        return
                    selected, receipt = document
                    await self.read_ios_document(selected, receipt=receipt)
                if (self.screen != "result" or self.reading is not None
                        or device.controller(self).presentedViewController is not None):
                    return
        finally:
            self.ios_importing = False

    async def read_ios_document(self, selected, *, receipt=None):
        cache = Path(self.paths.cache)
        target = cache / "incoming" / "incoming"
        # A cancelled read can still be using the previous cached input.
        async with self.document_io:
            if self.reading is not None:
                return
            target.parent.mkdir(exist_ok=True)
            selected.replace(target)
            if receipt is not None:
                receipt.unlink()
                receipt.parent.rmdir()
        await self.read(target, selected.name, shared=receipt is not None)

    @guarded
    async def take_photo(self):
        if self.camera_active or self.reading is not None:
            return
        self.camera_active = True
        try:
            if IOS:
                await self.take_ios_photo()
                return
            if not self.camera.has_permission and not await self.camera.request_permission():
                await self.open_standalone_camera()
                return
            cache = Path(self.paths.cache)
            cache.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=camera.SESSION_PREFIX, dir=cache) as temporary:
                session = Path(temporary)
                intent = camera.scan_intent(self._impl.native, session, self.t["camera"], rtl=self.lang == "he")
                result = asyncio.get_running_loop().create_future()
                self._impl.start_activity(intent, on_complete=lambda code, data: result.set_result((code, data)))
                code, data = await result
                if code == camera.RESULT_OK and data is not None:
                    count = data.getIntExtra("count", 0)
                    if count > 0 and self.reading is None:
                        output = cache / camera.DOCUMENT_NAME
                        await asyncio.to_thread(camera.write_document, session, count, output)
                        await self.read(output, output.name, photo=True)
                elif code == camera.RESULT_FALLBACK:
                    await self.take_system_photo()
        finally:
            self.camera_active = False

    async def take_ios_photo(self):
        if not self.camera.devices:
            await self.open_ios_file(picture=True)
            return
        if not self.camera.has_permission and not await self.camera.request_permission():
            return
        choice = await device.camera_choice(self) if device.scanner_supported() else "photo"
        if choice == "photo":
            await self.read_system_photo(await self.camera.take_photo())
        elif choice == "scan":
            cache = Path(self.paths.cache)
            cache.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=camera.SESSION_PREFIX, dir=cache) as work:
                session = Path(work)
                count = await device.scan_document(self, session)
                if count and self.reading is None:
                    output = cache / camera.DOCUMENT_NAME
                    await asyncio.to_thread(camera.write_document, session, count, output, suffix=".png")
                    name = "דפים סרוקים.tiff" if self.lang == "he" else "Scanned pages.tiff"
                    await self.read(output, name, photo=True)

    async def open_standalone_camera(self):
        text = self.t["camera"]
        if not await self.main_window.dialog(toga.ConfirmDialog(text["system"], text["permission_help"])):
            return
        try:
            self._impl.native.startActivity(camera.standalone_camera_intent())
        except device._jclass("android.content.ActivityNotFoundException"):
            await self.open_file(picture=True)

    async def take_system_photo(self):
        """Android: the camera app writes its photo to our file, which is read as it is. Toga's camera would decode it
        without its EXIF rotation, save it again sideways, and leave the original in the cache."""
        cache = Path(self.paths.cache)
        with TemporaryDirectory(prefix="camera-", dir=device.shared_folder(cache)) as work:
            taken = Path(work) / "photo.jpg"
            taken.touch()
            done = asyncio.get_running_loop().create_future()
            try:
                self._impl.start_activity(device.capture_photo_intent(taken),
                                          on_complete=lambda code, data: done.set_result(code))
            except device._jclass("android.content.ActivityNotFoundException"):
                await self.open_file(picture=True)
                return
            if await done != camera.RESULT_OK or self.reading is not None:
                return
            if not taken.stat().st_size:
                raise OSError("The camera app gave no photo")
            path = taken.replace(cache / "photo.jpg")
        await self.read(path, path.name, photo=True)

    async def read_system_photo(self, photo):
        """The iPhone's camera, through Toga."""
        if photo is None or self.reading is not None:
            return
        path = Path(self.paths.cache) / "photo.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        photo.save(path)
        await self.read(path, path.name, photo=True)

    @guarded
    async def read_sample(self):
        await self.read(device.RESOURCES / "sample" / "sample.png", "sample.png")

    @guarded
    async def read_uri(self, uri, shared: bool = False):
        if shared:
            await self.reading_over()
        if self.reading is not None or self.incoming:
            return
        self.problem_file = None
        name = "document"
        self.incoming = True  # one document at a time

        def copy_in():
            """In a worker thread: the provider may be downloading the document, and Android ends an app that waits."""
            nonlocal name
            name = device.display_name(uri)
            self.problem_file = (name, None)
            declared = device.declared_size(uri)
            self.problem_file = (name, declared)
            path, copied = device.copy_to(uri, Path(self.paths.cache) / "incoming")
            device.make_readable(path)
            return path, copied, declared

        try:
            self.toast(self.t["reading_title"])
            path, copied, declared = await asyncio.to_thread(copy_in)
            while shared and self.reading is not None:  # the user opened something while the share was arriving
                await asyncio.sleep(0.2)
        except Exception as exc:  # noqa: BLE001 - shown to the user; details stay on the phone
            self.last_error = f"incoming:{type(exc).__name__}"
            print(f"HeOCR incoming document: error {type(exc).__name__}", flush=True)
            if self.reading is None:  # else the user has started another one
                self.problem("unreadable")
            return
        finally:
            self.incoming = False
        # Sizes only, never content: a short copy would read as a broken file.
        print(f"HeOCR incoming {log_name(name)}: copied={copied} declared={declared}", flush=True)
        if declared is not None and declared > 0 and copied < declared:
            if self.reading is None:
                self.last_error = "incoming:incomplete"
                self.problem("unreadable")
            return
        await self.read(path, name, copied, declared, shared=shared)

    # -- reading ---------------------------------------------------------------------------

    async def reading_over(self):
        """A document shared during a reading waits its turn: the intent that brought it is not sent again. It also waits
        for a document or pictures still on their way in, and for a stopped import to end."""
        while self.busy():
            await asyncio.sleep(0.2)

    def busy(self):
        return (self.reading is not None or self.incoming or self.camera_active
                or getattr(self, "ios_importing", False))

    def cancel(self):
        """Stop the reading at the next page and go Home (SPEC 3.5: no question asked)."""
        if self.reading is not None:
            print("HeOCR read: cancelled", flush=True)
        self.go_home()

    def retry(self):
        """Read the last file again from the start (SPEC 9, heocr:retry)."""
        if self.screen != "problem" or self.problem_kind != "partial" or self.source is None:
            return None
        path, name, photo = self.source
        return self.read(path, name, photo=photo, replaces=self.active_saved_id)

    async def read(self, path: Path, name: str, copied: int | None = None, declared: int | None = None,
                   shared: bool = False, photo: bool = False, *, check_quality=True, replaces: str | None = None):
        """Read a document and keep the result. ``replaces``: the saved reading of the same document, which gets the new text."""
        if self.reading is not None:
            return
        camera_cache = Path(self.paths.cache) / camera.DOCUMENT_NAME
        if self.source and self.source[0] == camera_cache and path != camera_cache:
            camera_cache.unlink(missing_ok=True)
        token = self.reading = object()
        stop = self.stop = threading.Event()
        self.active_saved_id = None
        self.source = (path, name, photo)
        self.last_error = None
        loop = asyncio.get_running_loop()
        size = copied if copied is not None else path.stat().st_size
        self.problem_file = (name, size)
        if check_quality and path != device.RESOURCES / "sample" / "sample.png":
            warning = await asyncio.to_thread(photo_quality.assess, path)
            if self.reading is not token:
                return
            if warning:
                self.problem(warning.kind, picture=warning.thumbnail, image=True)
                return
        started = time.monotonic()
        current = engine.Progress()
        preparing = not IOS and not device.readers_ready()

        def refresh(progress=None):
            nonlocal current
            if self.reading is not token:
                return
            if progress is not None:
                current = progress
            total = current.total or 0
            done = current.done
            label = self.t["preparing"] if preparing else screens.reading_status(
                self.t, self.d, shared, done, total, finishing=current.stage == "finishing")
            payload = json.dumps({"label": label, "total": total, "done": done,
                                  "segments": screens.segments(done, total)})
            # Keep the WebView and its focused controls in place when the page count changes.
            self.js("""(function(p) {
                const status = document.getElementById('reading-status');
                const meter = document.getElementById('reading-meter');
                if (!status || !meter) return;
                if (status.textContent !== p.label) status.textContent = p.label;
                if (meter.innerHTML !== p.segments) meter.innerHTML = p.segments;
                if (p.total) {
                    meter.setAttribute('aria-valuemax', p.total);
                    meter.setAttribute('aria-valuenow', p.done);
                    meter.setAttribute('aria-valuetext', p.label);
                }
            })(""" + payload + ")")

        shown = None

        def report(progress):
            # The phone shows pages. heocr may report every few lines: pass on only what changes the screen.
            nonlocal shown
            page = (progress.stage, progress.done, progress.total)
            if progress.stage in ("pages", "finishing") and page != shown:
                shown = page
                loop.call_soon_threadsafe(refresh, progress)

        async def tick():
            # The elapsed time is set from outside, once a second.
            while self.reading is token:
                await asyncio.sleep(1)
                if self.reading is token:
                    value = json.dumps(screens.elapsed_text(time.monotonic() - started))
                    self.js(f"(function(){{var e=document.getElementById('elapsed');if(e)e.textContent={value};}})()")

        self.refresh_reading = refresh
        self.reading_page = screens.reading(self.t, self.d, self.lang, name, size, shared, preparing=preparing)
        self.show(self.reading_page, "reading")
        ticker = loop.create_task(tick())
        try:
            async with self.document_io:
                if self.reading is not token:
                    return
                if preparing:
                    await asyncio.to_thread(device.prepare_readers)
                    if self.reading is not token:
                        return
                    preparing = False
                    refresh()
                read = partial(engine.convert, path, report, stop, handwriting_lines=self.choices.handwriting,
                               handwriting_auto_line=self.choices.handwriting_auto_line,
                               **self.choices.engine_options())
                result = await loop.run_in_executor(None, read)
        except engine.Cancelled:
            return  # the user is already at Home
        except Exception as exc:  # noqa: BLE001 - shown to the user; details stay on the phone
            if self.reading is token:
                self.last_error = f"read:{type(exc).__name__}"
                print(f"HeOCR read {log_name(name)}: error {type(exc).__name__}", flush=True)
                self.problem("error")
            return
        finally:
            ticker.cancel()
            if self.refresh_reading is refresh:
                self.refresh_reading = None
        if self.reading is not token:
            return  # cancelled: the user is already elsewhere
        self.last = (result, size, declared)
        # One line in the device log per reading (its type, never its name or text), for CI and bug reports.
        used_models = sorted({str(m) for m in view.ocr_models(result.doc)}) if result.doc is not None else []
        print(f"HeOCR read {log_name(name)}: {result.kind} routes={result.routes} models={used_models} seconds={result.seconds:.1f}"
              f"{self._handwriting_route(result)}", flush=True)
        from heocr.api import IMAGE_FORMATS

        image = result.format in IMAGE_FORMATS
        if result.kind != "ok":
            picture = await asyncio.to_thread(photo_quality.preview, path) if image and result.kind == "empty" else None
            if self.reading is token:
                self.problem(result.kind, picture=picture, image=image)
            return
        self.reading = None
        if path != device.RESOURCES / "sample" / "sample.png":
            image_path = path if image else None
            try:
                text = result.doc.text
                title = text.strip().splitlines()[0][:120] if photo else name
                self.active_saved_id = self.saved_readings.save(title, text, image_path, replaces=replaces)
                if image_path == camera_cache:
                    self.source = (self.saved_readings.folder(self.active_saved_id) / "photo", name, photo)
                    camera_cache.unlink(missing_ok=True)
            except OSError as exc:
                print(f"HeOCR saving local result: {type(exc).__name__}", flush=True)
        self.doc = result.doc
        # A title from a cloud app can be longer than a file name may be: 255 bytes, with the export's own suffix.
        self.name = base_name(name).encode()[:240].decode(errors="ignore").rstrip() or "heocr"
        ocr = "ocr" in result.routes or "ocr" in result.sources
        page_count = sum(result.routes.values()) if result.routes else 0
        self.annotations = unsure.Annotations()
        self.result_name = name
        self.side_position = 0
        model = result.used.get("choice")
        label = self.d.get(f"model_{model}") if ocr else None
        self.result_page = screens.result(self.t, self.d, self.lang, result.doc, name, page_count, ocr,
                                          save_formats(result.doc), self.annotations, label, result.chose == models.AUTO)
        if result.unread:
            count = self.d["unread_1" if result.unread == 1 else "unread_n"].format(n=result.unread)
            if not IOS and getattr(result.doc, "unread", None):
                affected = {part.page for part in result.doc.unread}
                self.side_position = next((i for i, p in enumerate(result_image.pages_for(result.doc))
                                           if p.index in affected), 0)
            self.problem("partial", body=count)
        else:
            self.show(self.result_page, "result")

    # -- actions on a result ---------------------------------------------------------------

    def save_docx(self):
        return self.save("docx")

    def save_xlsx(self):
        return self.save("xlsx")

    def save_txt(self):
        return self.save("txt")

    @guarded
    async def save(self, kind: str):
        """Save the reading where the user chooses: the same bytes as the desktop."""
        self.close_sheet()
        doc = self.doc
        if doc is None or kind not in save_formats(doc):
            return
        stem = self.name
        if not IOS:
            from heocr_mobile.scan_name import save_stem

            stem = save_stem(stem, doc)
        if kind == "xlsx" and self.result_name.lower().endswith(".xlsx"):
            stem += "-tables"
        file_name = f"{stem}.{kind}"
        if IOS:
            await device.share(self, file_name, exports.export(doc, kind))
            return
        done = asyncio.get_running_loop().create_future()
        mime = device.XLSX_MIME if kind == "xlsx" else exports.MIME[kind]
        intent = device.create_document_intent(file_name, mime)
        self._impl.start_activity(intent, on_complete=lambda code, data: done.set_result(data))
        data = await done
        uri = data.getData() if data is not None else None
        if uri is None:
            return
        device.write_to(uri, exports.export(doc, kind))
        shown = device.display_name(uri)
        shown = file_name if shown == "document" else shown
        viewer = device.view_intent(uri, mime) is not None
        print(f"HeOCR saved {kind}: downloads={device.in_downloads(uri)} viewer={viewer}", flush=True)
        if self.doc is not doc or self.screen not in ("result", "side"):
            return
        self.saved = (uri, mime)
        # "Saved to Downloads" only when it is there; the user may pick another folder.
        text = self.t["saved"] if device.in_downloads(uri) else escape(self.d["saved"])
        self.toast(text, f"<bdi>{screens.file_name(shown)}</bdi>", action=(self.t["open_it"], "open-saved") if viewer else None)

    def open_saved(self):
        """Open the file just saved, in the phone's app for its type (shown only when one exists)."""
        if self.saved is None or IOS:
            return
        intent = device.view_intent(*self.saved)
        print(f"HeOCR open saved: viewer={intent is not None}", flush=True)
        if intent is not None:
            self._impl.native.startActivity(intent)

    def share_txt(self):
        return self.share("txt")

    def share_docx(self):
        return self.share("docx")

    def share_json(self):
        return self.share("json")

    @guarded
    async def share(self, kind=None):
        """Send the chosen text or file to the phone's share sheet."""
        if self.doc is None:
            return
        self.close_sheet()
        if IOS:
            if kind is None:
                await device.share(self, self.doc.text)
            elif kind in exports.formats():
                await device.share(self, f"{self.name}.{kind}", exports.export(self.doc, kind))
            return
        cache = Path(self.paths.cache)
        if kind is None:
            intent = device.share_intent(self.doc.text, self.name, cache)
        elif kind in exports.formats():
            intent = device.share_file_intent(exports.export(self.doc, kind), self.name, kind, exports.MIME[kind], cache)
        else:
            return
        print(f"HeOCR share: chars={len(self.doc.text)}", flush=True)
        self._impl.native.startActivity(intent)

    def copy(self):
        """The whole text to the clipboard. Android refuses a clip near a megabyte: a book goes to the share sheet as a file."""
        if self.doc is not None:
            if not IOS and len(self.doc.text) > device.CLIPBOARD_LIMIT:
                return self.share_txt()
            device.copy_text(self.doc.text)
            print("HeOCR copied", flush=True)
            if IOS or device.api_level() < 33:
                self.toast(self.t["copied"])
        return None

    @staticmethod
    def _handwriting_route(result):
        """The handwriting routes' decisions per page for the device log (gate score, veto, whether the page route read it);
        numbers and codes only, never text."""
        if result.doc is None:
            return ""
        out = []
        for page in result.doc.pages:
            auto = (page.signals or {}).get("hw_page_auto") or {}
            route = (page.signals or {}).get("handwriting_page") or {}
            out.append({"signals": sorted(page.signals or {}), "route": page.route,
                        "auto": _plain((page.signals or {}).get("hw_page_auto")),
                        "manuscript": _plain((page.signals or {}).get("hw_page_manuscript")), "gate": auto.get("gate"), "veto": auto.get("veto"), "handwritten": auto.get("handwritten"),
                        "routed": auto.get("routed"), "page_route": bool(route), "route_keys": sorted(route)[:6]})
        options = sorted(k for k in (result.doc.options or {}) if "handwriting" in k)
        return f" handwriting={out} options={options} flags={sorted(f for f in result.doc.flags if 'hw' in f or 'hand' in f)}"

    def copy_diagnostics(self):
        """Copy how the last file was read (structure only, no text, no file name), for a bug report."""
        self.close_sheet()
        versions = self.versions()
        if self.last is not None:
            result, copied, declared = self.last
            details = diagnostics.report(result, app="heocr_mobile", app_version=versions["app"],
                                         input_bytes=copied, declared_bytes=declared)
        else:
            details = {"app": "heocr_mobile", "app_version": versions["app"], "heocr": versions["heocr"]}
        details["tesseract"] = versions["tesseract"]
        details["phone"] = device.phone()
        details["error"] = self.last_error
        device.copy_text(diagnostics.text(details))
        print("HeOCR diagnostics copied", flush=True)
        self.toast(self.t["diag_done"], self.t["diag_done_sub"])


def main():
    return HeOCR("HeOCR", device.bundle_id() if IOS else "io.github.heocr.heocr_mobile")
