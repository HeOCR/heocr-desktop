"""iOS services for the shared mobile screens and document reader."""

import asyncio
import os
import shutil
from ctypes import c_bool
from pathlib import Path
from tempfile import TemporaryDirectory

import toga
from rubicon.objc import Block, NSObject, ObjCClass, ObjCInstance, objc_const, objc_id, objc_method
from rubicon.objc.runtime import load_library

from heocr_desktop import engine
from heocr_mobile.device import MAX_BYTES, RESOURCES
from heocr_mobile.device import model_files as model_files
from heocr_mobile.device import saved_photo_uri as saved_photo_uri
from heocr_mobile.ios_tesseract import install

NSBundle = ObjCClass("NSBundle")
NSURL = ObjCClass("NSURL")
UIApplication = ObjCClass("UIApplication")
UIDevice = ObjCClass("UIDevice")
Foundation = load_library("Foundation")
load_library("UniformTypeIdentifiers")
load_library("PhotosUI")
UTType = ObjCClass("UTType")
UIDocumentPicker = ObjCClass("UIDocumentPickerViewController")
UIActivity = ObjCClass("UIActivityViewController")
PHPicker = ObjCClass("PHPickerViewController")
# PHPickerConfigurationAssetRepresentationModeCompatible
PHOTO_COMPATIBLE = 2


def prepare():
    engine.install_offline_guard()
    os.environ["HEOCR_MODELS"] = str(RESOURCES / "models")
    frameworks = Path(str(NSBundle.mainBundle.privateFrameworksPath))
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


def apply_strings(text, lang):
    # Android's permission statement does not apply to the iPhone.
    copy = dict(text)
    copy["what_items"] = list(text["what_items"])
    if lang == "he":
        copy["reads_b"] = "קובצי PDF, קובצי וורד (DOCX) ותמונות."
        copy["privacy"] = "הקריאה נעשית בטלפון. מסמכים, צילומים וטקסט לא נשלחים לשום מקום, והאפליקציה לא אוספת שום מידע."
        copy["what_items"] = [x.replace("Android", "iOS") for x in copy["what_items"]]
        copy["sh_note"] = "אחרי הבחירה נפתח חלון השיתוף של iOS."
        copy["app_lang_sub"] = "לפי הטלפון. משנים בהגדרות של iOS."
    else:
        copy["reads_b"] = "PDFs, Word files (.docx) and images."
        copy["privacy"] = "Reading happens on the phone. HeOCR sends no documents, photos or text and collects no information."
        copy["what_items"] = [x.replace("Android", "iOS") for x in copy["what_items"]]
        copy["sh_note"] = "After you choose, the iOS share sheet opens."
        copy["app_lang_sub"] = "Follows the phone. Change it in iOS Settings."
    return copy


def app_locale_available():
    return True


def open_app_locale(activity):
    open_in_browser(activity, "app-settings:")


def configure_webview(webview, activity):
    webview.opaque = False
    return 100


def allow_zoom(webview, allowed):
    pinch = webview.scrollView.pinchGestureRecognizer
    if pinch is not None:
        pinch.enabled = allowed


def night(activity):
    window = UIApplication.sharedApplication.keyWindow
    return window is not None and window.traitCollection.userInterfaceStyle == 2


def open_in_browser(activity, url):
    UIApplication.sharedApplication.openURL_options_completionHandler_(NSURL.URLWithString_(url), {}, None)


def copy_text(text):
    ObjCClass("UIPasteboard").generalPasteboard.string = text


def phone():
    device = UIDevice.currentDevice
    return {"system": "iOS", "release": str(device.systemVersion), "model": str(device.model)}


def controller(app):
    return app.main_window._impl.native.rootViewController


def copy_document(url, folder):
    source = Path(str(url.path))
    if source.stat().st_size > MAX_BYTES:
        raise ValueError("Document exceeds the app's input limit")
    target = folder / source.name
    if source.suffix.lower() in (".heic", ".heif"):
        image = ObjCClass("UIImage").imageWithContentsOfFile_(str(source))
        if image is None:
            raise OSError("Could not decode the iPhone photo")
        target = target.with_suffix(".png")
        toga.Image(image).save(target)
    else:
        shutil.copyfile(source, target)
    return target


class FilesDelegate(NSObject):
    @objc_method
    def documentPicker_didPickDocumentsAtURLs_(self, picker, urls) -> None:
        url = urls[0]
        accessed = url.startAccessingSecurityScopedResource()
        try:
            self.result.set_result(copy_document(url, self.folder))
        except (OSError, ValueError) as error:
            self.result.set_exception(error)
        finally:
            if accessed:
                url.stopAccessingSecurityScopedResource()

    @objc_method
    def documentPickerWasCancelled_(self, picker) -> None:
        self.result.set_result(None)


class PhotosDelegate(NSObject):
    @objc_method
    def picker_didFinishPicking_(self, picker, results) -> None:
        picker.dismissViewControllerAnimated_completion_(True, None)
        if not len(results):
            self.result.set_result(None)
            return
        provider = results[0].itemProvider

        def completed(pointer, error):
            try:
                if not pointer:
                    raise OSError("Could not load the selected photo")
                # The provider owns this URL only for the duration of its callback.
                target = copy_document(ObjCInstance(pointer), self.folder)
            except (OSError, ValueError) as exc:
                self.loop.call_soon_threadsafe(self.result.set_exception, exc)
            else:
                self.loop.call_soon_threadsafe(self.result.set_result, target)

        provider.loadFileRepresentationForTypeIdentifier_completionHandler_(
            "public.image", Block(completed, None, objc_id, objc_id))


async def pick_file(app, folder, *, picture):
    loop = asyncio.get_running_loop()
    if picture:
        configuration = ObjCClass("PHPickerConfiguration").new()
        configuration.filter = ObjCClass("PHPickerFilter").imagesFilter
        configuration.preferredAssetRepresentationMode = PHOTO_COMPATIBLE
        configuration.selectionLimit = 1
        picker = PHPicker.alloc().initWithConfiguration_(configuration)
        delegate = PhotosDelegate.new()
        delegate.loop = loop
    else:
        types = [UTType.typeWithIdentifier_(name) for name in (
            "com.adobe.pdf", "public.image", "org.openxmlformats.wordprocessingml.document")]
        picker = UIDocumentPicker.alloc().initForOpeningContentTypes_asCopy_(types, True)
        delegate = FilesDelegate.new()
    result = loop.create_future()
    delegate.result = result
    delegate.folder = folder
    picker.delegate = delegate
    controller(app).presentViewController_animated_completion_(picker, True, None)
    return await result


async def share(app, name, data=None):
    """Keep exported bytes private until the user chooses where to share or save."""
    loop = asyncio.get_running_loop()
    result = loop.create_future()

    def dismissed(activity, completed, returned_items, error):
        loop.call_soon_threadsafe(result.set_result, bool(completed))

    with TemporaryDirectory(prefix="heocr-share-", dir=app.paths.cache) as work:
        if data is None:
            item = name
        else:
            path = Path(work) / name
            path.write_bytes(data)
            item = NSURL.fileURLWithPath_(str(path))
        sheet = UIActivity.alloc().initWithActivityItems_applicationActivities_([item], None)
        sheet.completionWithItemsHandler = Block(dismissed, None, objc_id, c_bool, objc_id, objc_id)
        parent = controller(app)
        if sheet.popoverPresentationController is not None:
            sheet.popoverPresentationController.sourceView = parent.view
            sheet.popoverPresentationController.sourceRect = parent.view.bounds
        parent.presentViewController_animated_completion_(sheet, True, None)
        return await result
