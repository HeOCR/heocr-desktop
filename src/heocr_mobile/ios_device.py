"""iOS services for the shared mobile screens and document reader."""

import asyncio
import os
import shutil
from base64 import b64encode
from ctypes import c_bool
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import toga
from rubicon.objc import (SEL, Block, CGRect, NSObject, ObjCClass, ObjCInstance, objc_const, objc_id, objc_method,
                          send_message)
from rubicon.objc.runtime import autoreleasepool, load_library

from heocr_desktop import engine
from heocr_mobile import photo_inference, screens
from heocr_mobile.device import MAX_BYTES, RESOURCES
from heocr_mobile.device import model_files as model_files
from heocr_mobile.device import saved_photo_uris as saved_photo_uris
from heocr_mobile.ios_tesseract import install

NSBundle = ObjCClass("NSBundle")
NSURL = ObjCClass("NSURL")
UIApplication = ObjCClass("UIApplication")
UIDevice = ObjCClass("UIDevice")
Foundation = load_library("Foundation")
load_library("UniformTypeIdentifiers")
load_library("PhotosUI")
load_library("VisionKit")
UTType = ObjCClass("UTType")
UIDocumentPicker = ObjCClass("UIDocumentPickerViewController")
UIActivity = ObjCClass("UIActivityViewController")
PHPicker = ObjCClass("PHPickerViewController")
DocumentCamera = ObjCClass("VNDocumentCameraViewController")
UIImage = ObjCClass("UIImage")
# PHPickerConfigurationAssetRepresentationModeCompatible
PHOTO_COMPATIBLE = 2


def prepare():
    engine.install_offline_guard()
    os.environ["HEOCR_MODELS"] = str(RESOURCES / "models")
    frameworks = Path(str(NSBundle.mainBundle.privateFrameworksPath))
    photo_inference.install(frameworks / "HeOCRPhoto.framework/HeOCRPhoto", RESOURCES / "models/photo")
    from heocr_mobile.handwriting import configure as configure_handwriting

    configure_handwriting(frameworks / "onnxruntime.framework/onnxruntime",
                          frameworks / "HeOCRHandwriting.framework/HeOCRHandwriting",
                          RESOURCES / "models/handwriting")
    from heocr_mobile.tables import configure as configure_tables

    configure_tables(frameworks / "onnxruntime.framework/onnxruntime",
                     frameworks / "HeOCRHandwriting.framework/HeOCRHandwriting", RESOURCES / "models/tables")
    executable = frameworks / "Tesseract.framework/Tesseract"
    install(executable)
    engine.configure(tesseract=executable, tessdata=RESOURCES / "tessdata")


def private_storage():
    root = Path.home() / "Library/Application Support/HeOCR"
    root.mkdir(parents=True, exist_ok=True)
    url = NSURL.fileURLWithPath_(str(root))
    key = objc_const(Foundation, "NSURLIsExcludedFromBackupKey")
    if not url.setResourceValue_forKey_error_(ObjCClass("NSNumber").numberWithBool_(True), key, None):
        raise OSError("Could not exclude private readings from iCloud backup")
    return root


def language():
    code = str(ObjCClass("NSLocale").preferredLanguages[0]).split("-")[0]
    return "he" if code == "he" else "en"


def bundle_id():
    return str(NSBundle.mainBundle.bundleIdentifier)


def apply_strings(text, lang):
    # Android's permission statement does not apply to the iPhone.
    copy = dict(text)
    copy["what_items"] = list(text["what_items"])
    if lang == "he":
        copy["reads_b"] = "קובצי PDF, וורד (DOCX), אקסל (XLSX) ופאוורפוינט (PPTX), דפי אינטרנט שמורים (HTML) ותמונות."
        copy["privacy"] = "הקריאה נעשית בטלפון. מסמכים, צילומים וטקסט לא נשלחים לשום מקום, והאפליקציה לא אוספת שום מידע."
        copy["what_items"] = [x.replace("Android", "iOS") for x in copy["what_items"]]
        copy["sh_note"] = "אחרי הבחירה נפתח חלון השיתוף של iOS."
        copy["app_lang_sub"] = "לפי הטלפון. משנים בהגדרות של iOS."
        copy["more"] = "עוד"
        copy["share_as"] = "איך לשתף?"
        copy["kinds_foot"] = "בינתיים ברירת המחדל היא דפוס מודרני, כי הבחירה האוטומטית עדיין בניסוי."
    else:
        copy["reads_b"] = "PDFs, Word, Excel and PowerPoint files, saved web pages (.html) and images."
        copy["privacy"] = "Reading happens on the phone. HeOCR sends no documents, photos or text and collects no information."
        copy["what_items"] = [x.replace("Android", "iOS") for x in copy["what_items"]]
        copy["sh_note"] = "After you choose, the iOS share sheet opens."
        copy["app_lang_sub"] = "Follows the phone. Change it in iOS Settings."
        copy["more"] = "More"
        copy["share_as"] = "Share as"
        copy["kinds_foot"] = "Modern print is the default until automatic choice leaves its experimental stage."
    return copy


def app_locale_available():
    return True


def open_app_locale(activity):
    open_in_browser(activity, "app-settings:")


def keep_awake(activity, on):
    UIApplication.sharedApplication.idleTimerDisabled = on


# UIContentSizeCategory -> percent of the default body size (17 pt), from the iPhone design.
TEXT_PERCENT = {"XS": 82, "S": 88, "M": 94, "L": 100, "XL": 112, "XXL": 124, "XXXL": 135, "AccessibilityM": 165,
                "AccessibilityL": 194, "AccessibilityXL": 235, "AccessibilityXXL": 276, "AccessibilityXXXL": 312}


def text_percent():
    category = str(UIApplication.sharedApplication.preferredContentSizeCategory)
    return TEXT_PERCENT.get(category.removeprefix("UICTContentSizeCategory"), 100)


def symbol_uri(name, weight=4):
    """An SF Symbol drawn by iOS, as an image for the page's mask (UIImageSymbolWeightRegular)."""
    configuration = ObjCClass("UIImageSymbolConfiguration").configurationWithPointSize_weight_(25.0, weight)
    image = UIImage.systemImageNamed_withConfiguration_(name, configuration)
    if image is None:
        return None
    return "data:image/png;base64," + b64encode(toga.Image(image).data).decode("ascii")


def prepare_look():
    """What the pages take from iOS: the text size and the bars' symbols."""
    screens.text_percent = text_percent()
    for icon, name in screens.SF_SYMBOLS.items():
        try:
            uri = symbol_uri(name)
        except Exception as error:  # noqa: BLE001 - the brand icon stands in
            print(f"HeOCR symbol {icon}: {type(error).__name__}", flush=True)
            continue
        if uri:
            screens.symbols[icon] = uri


def color(red, green, blue):
    return ObjCClass("UIColor").colorWithRed_green_blue_alpha_(red / 255, green / 255, blue / 255, 1.0)


def style_window(app):
    """The brand's blue in iOS's own menus and sheets, and the page's ground behind the status bar."""
    window = app.main_window._impl.native
    dark = window.traitCollection.userInterfaceStyle == 2
    window.tintColor = color(0x8f, 0xa3, 0xff) if dark else color(0x24, 0x47, 0xf9)
    window.backgroundColor = color(0x14, 0x14, 0x14) if dark else color(0xff, 0xff, 0xff)


def on_text_size(app, callback):
    def changed(notification):
        app.loop.call_soon_threadsafe(callback)

    return ObjCClass("NSNotificationCenter").defaultCenter.addObserverForName_object_queue_usingBlock_(
        "UIContentSizeCategoryDidChangeNotification", None, None, Block(changed, None, objc_id))


class BackSwipe(NSObject):
    @objc_method
    def swiped_(self, recognizer) -> None:
        if recognizer.state != 3:  # UIGestureRecognizerStateEnded
            return
        view = recognizer.view
        distance = recognizer.translationInView_(view).x * self.direction
        speed = recognizer.velocityInView_(view).x * self.direction
        if distance > 60 and speed > -100:  # a swipe turned back is a change of mind
            self.app.back_swipe()


def add_back_swipe(app, webview):
    """Swipe from the edge the page came from: the left in English, the right in Hebrew."""
    target = BackSwipe.new()
    target.app = app
    target.direction = -1 if app.lang == "he" else 1
    swipe = ObjCClass("UIScreenEdgePanGestureRecognizer").alloc().initWithTarget_action_(target, SEL("swiped:"))
    swipe.edges = 8 if app.lang == "he" else 2  # UIRectEdgeRight, UIRectEdgeLeft
    webview.addGestureRecognizer_(swipe)
    webview.scrollView.panGestureRecognizer.requireGestureRecognizerToFail_(swipe)
    return target  # UIKit does not keep it alive


def configure_webview(webview, activity):
    webview.opaque = False
    return screens.text_percent


def allow_zoom(webview, allowed):
    pinch = webview.scrollView.pinchGestureRecognizer
    if pinch is not None:
        pinch.enabled = allowed


def night(activity):
    window = UIApplication.sharedApplication.keyWindow
    return window is not None and window.traitCollection.userInterfaceStyle == 2


def open_in_browser(activity, url):
    UIApplication.sharedApplication.openURL_options_completionHandler_(NSURL.URLWithString_(url), {}, None)


def write_mail(activity, url):
    """Open a mailto: letter in the mail app. With none installed, iOS itself says so."""
    open_in_browser(activity, url)
    return True


def system():
    """The system and the processor type for a problem report. platform.machine() is the model on an iPhone, so it stays out."""
    return f"{UIDevice.currentDevice.systemName} {UIDevice.currentDevice.systemVersion} arm64"


def copy_text(text):
    ObjCClass("UIPasteboard").generalPasteboard.string = text


def phone():
    device = UIDevice.currentDevice
    return {"system": "iOS", "release": str(device.systemVersion), "model": str(device.model)}


def controller(app):
    return app.main_window._impl.native.rootViewController


def on_activation(app, callback):
    def activated(notification):
        app.loop.call_soon_threadsafe(callback)

    return ObjCClass("NSNotificationCenter").defaultCenter.addObserverForName_object_queue_usingBlock_(
        "UIApplicationDidBecomeActiveNotification", None, None, Block(activated, None, objc_id))


def share_inbox():
    group = NSBundle.mainBundle.objectForInfoDictionaryKey_("HeOCRShareGroup")
    if group is None:
        return None
    container = ObjCClass("NSFileManager").defaultManager.containerURLForSecurityApplicationGroupIdentifier_(group)
    return Path(str(container.path)) / "Shared Documents" if container is not None else None


def receive_shared_document(folder):
    """Stage the oldest complete import before acknowledging it in the app group."""
    with autoreleasepool():
        inbox = share_inbox()
    if inbox is None or not inbox.is_dir():
        return None
    ready = []
    for item in inbox.iterdir():
        try:
            key = UUID(item.name)
        except ValueError:
            continue  # the extension publishes only after renaming its hidden staging directory
        if item.name == str(key) and not item.is_symlink() and item.is_dir():
            files = list(item.iterdir())
            if len(files) == 1 and not files[0].is_symlink() and files[0].is_file():
                ready.append(files[0])
    if not ready:
        return None
    file = min(ready, key=lambda entry: entry.parent.stat().st_mtime_ns)
    try:
        with autoreleasepool():
            return copy_document(NSURL.fileURLWithPath_(str(file)), folder), file
    except (OSError, ValueError) as error:
        # The file itself is at fault, not the disk: left here, it would fail again on every visit, before any other.
        if getattr(error, "errno", None) is None:
            shutil.rmtree(file.parent)
        raise


def copy_document(url, folder):
    source = Path(str(url.path))
    if source.stat().st_size > MAX_BYTES:
        raise ValueError("Document exceeds the app's input limit")
    target = folder / source.name
    if source.suffix.lower() in (".heic", ".heif"):
        image = UIImage.imageWithContentsOfFile_(str(source))
        if image is None:
            raise OSError("Could not decode the iPhone photo")
        target = target.with_suffix(".png")
        toga.Image(image).save(target)
    else:
        shutil.copyfile(source, target)
    return target


def finish(result, value=None, *, error=None):
    if not result.done():
        if error is None:
            result.set_result(value)
        else:
            result.set_exception(error)


class FilesDelegate(NSObject):
    @objc_method
    def documentPicker_didPickDocumentsAtURLs_(self, picker, urls) -> None:
        if self.result.done() or not len(urls):
            finish(self.result)
            return
        url = urls[0]
        accessed = url.startAccessingSecurityScopedResource()
        try:
            finish(self.result, copy_document(url, self.folder))
        except (OSError, ValueError) as error:
            finish(self.result, error=error)
        finally:
            if accessed:
                url.stopAccessingSecurityScopedResource()

    @objc_method
    def documentPickerWasCancelled_(self, picker) -> None:
        finish(self.result)


class PhotosDelegate(NSObject):
    @objc_method
    def picker_didFinishPicking_(self, picker, results) -> None:
        picker.dismissViewControllerAnimated_completion_(True, None)
        if not len(results):
            finish(self.result)
            return
        providers = [results[i].itemProvider for i in range(len(results))]
        targets = []

        def load(index):
            def completed(pointer, error):
                try:
                    if not pointer:
                        raise OSError("Could not load the selected photo")
                    folder = self.folder
                    if len(providers) > 1:  # two photos may carry the same file name
                        folder = folder / str(index)
                        folder.mkdir()
                    # The provider owns this URL only for the duration of its callback.
                    targets.append(copy_document(ObjCInstance(pointer), folder))
                    if sum(path.stat().st_size for path in targets) > MAX_BYTES:
                        raise ValueError("Pictures exceed the app's input limit")
                except (OSError, ValueError) as exc:
                    self.loop.call_soon_threadsafe(lambda error=exc: finish(self.result, error=error))
                else:
                    if index + 1 < len(providers):
                        self.loop.call_soon_threadsafe(load, index + 1)
                    else:
                        value = targets[0] if len(targets) == 1 else targets
                        self.loop.call_soon_threadsafe(finish, self.result, value)

            providers[index].loadFileRepresentationForTypeIdentifier_completionHandler_(
                "public.image", Block(completed, None, objc_id, objc_id))

        load(0)


async def pick_file(app, folder, *, picture):
    loop = asyncio.get_running_loop()
    if picture:
        configuration = ObjCClass("PHPickerConfiguration").new()
        configuration.filter = ObjCClass("PHPickerFilter").imagesFilter
        configuration.preferredAssetRepresentationMode = PHOTO_COMPATIBLE
        configuration.selectionLimit = 0  # any number, read as one document
        configuration.selection = 1  # PHPickerConfigurationSelectionOrdered: pages in the order tapped
        picker = PHPicker.alloc().initWithConfiguration_(configuration)
        delegate = PhotosDelegate.new()
        delegate.loop = loop
    else:
        types = [UTType.typeWithIdentifier_(name) for name in (
            "com.adobe.pdf", "public.image", "public.html", "org.openxmlformats.wordprocessingml.document",
            "org.openxmlformats.spreadsheetml.sheet", "org.openxmlformats.presentationml.presentation")]
        picker = UIDocumentPicker.alloc().initForOpeningContentTypes_asCopy_(types, True)
        picker.allowsMultipleSelection = False
        delegate = FilesDelegate.new()
    result = loop.create_future()
    delegate.result = result
    delegate.folder = folder
    picker.delegate = delegate
    controller(app).presentViewController_animated_completion_(picker, True, None)
    return await result


def scanner_supported():
    return bool(DocumentCamera.isSupported())


async def choose(app, title, options, *, message=None, destructive=False):
    """iOS's action sheet: the value of the chosen (label, value) option, or None."""
    result = app.loop.create_future()
    sheet = ObjCClass("UIAlertController").alertControllerWithTitle_message_preferredStyle_(title, message, 0)
    action = ObjCClass("UIAlertAction")
    # UIAlertActionStyle: 0 default, 1 cancel, 2 destructive
    rows = [(label, value, 2 if destructive else 0) for label, value in options]
    for label, value, style in (*rows, (app.t["cancel"], None, 1)):
        def picked(unused, choice=value):
            finish(result, choice)

        sheet.addAction_(action.actionWithTitle_style_handler_(label, style, Block(picked, None, objc_id)))
    if not present_sheet(app, sheet):
        return None
    # A native action may run as the sheet's dismissal begins.
    choice = await result
    while controller(app).presentedViewController == sheet:
        await asyncio.sleep(0.05)
    return choice


async def camera_choice(app):
    title, photo, scan = ("מצלמה", "צילום דף", "סריקת מסמך") if app.lang == "he" else (
        "Camera", "Take a photo", "Scan a document")
    return await choose(app, title, ((scan, "scan"), (photo, "photo")))


def write_scan_pages(scan, folder):
    """Write VisionKit's corrected pages in the order it returns them."""
    count = int(scan.pageCount)
    size = 0
    for index in range(count):
        page = folder / f"page-{index}.png"
        toga.Image(scan.imageOfPageAtIndex_(index)).save(page)
        size += page.stat().st_size
        if size > MAX_BYTES:
            raise ValueError("Document exceeds the app's input limit")
    return count


def close_scanner(scanner, result, value=None, *, error=None):
    scanner.dismissViewControllerAnimated_completion_(True, Block(
        lambda: finish(result, value, error=error), None))


class ScannerDelegate(NSObject):
    @objc_method
    def documentCameraViewController_didFinishWithScan_(self, scanner, scan) -> None:
        try:
            count = write_scan_pages(scan, self.folder)
        except (OSError, ValueError) as error:
            close_scanner(scanner, self.result, error=error)
        else:
            close_scanner(scanner, self.result, count)

    @objc_method
    def documentCameraViewControllerDidCancel_(self, scanner) -> None:
        close_scanner(scanner, self.result)

    @objc_method
    def documentCameraViewController_didFailWithError_(self, scanner, error) -> None:
        close_scanner(scanner, self.result, error=OSError("The document scanner could not capture the page"))


async def scan_document(app, folder):
    result = app.loop.create_future()
    delegate = ScannerDelegate.new()
    delegate.result = result
    delegate.folder = folder
    scanner = DocumentCamera.new()
    scanner.delegate = delegate
    controller(app).presentViewController_animated_completion_(scanner, True, None)
    return await result


def present_sheet(app, sheet):
    parent = controller(app)
    if parent.presentedViewController is not None:
        return False
    # UIKit declares popoverPresentationController in a category, so rubicon returns its getter, not the
    # controller, and assigning sourceView to that silently does nothing. Message it: an iPad popover with
    # no anchor ends the app (share sheet, camera menu).
    popover = ObjCInstance(send_message(sheet, "popoverPresentationController", restype=objc_id, argtypes=[]))
    if popover is not None:
        send_message(popover, "setSourceView:", parent.view, restype=None, argtypes=[objc_id])
        send_message(popover, "setSourceRect:", parent.view.bounds, restype=None, argtypes=[CGRect])
    parent.presentViewController_animated_completion_(sheet, True, None)
    return True


async def share(app, name, data=None):
    """Keep exported bytes private until the user chooses where to share or save."""
    loop = asyncio.get_running_loop()
    result = loop.create_future()

    def dismissed(activity, completed, returned_items, error):
        loop.call_soon_threadsafe(finish, result, bool(completed))

    cache = Path(app.paths.cache)
    cache.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="heocr-share-", dir=cache) as work:
        if data is None:
            item = name
        else:
            path = Path(work) / name
            path.write_bytes(data)
            item = NSURL.fileURLWithPath_(str(path))
        sheet = UIActivity.alloc().initWithActivityItems_applicationActivities_([item], None)
        sheet.completionWithItemsHandler = Block(dismissed, None, objc_id, c_bool, objc_id, objc_id)
        if not present_sheet(app, sheet):
            return False
        return await result
