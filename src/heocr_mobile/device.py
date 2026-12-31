"""Where the Android app keeps Tesseract and its models, and the phone's own services.

- **Tesseract** ships as ``libtesseract_exec.so`` in the APK's native-library folder: since
  Android 10 an app may run executables only from there (docs/mobile-design.md, section 3).
- **Models:** stock ``heb``, ``eng`` (heocr's second reading of numbers) and Tesseract's ``configs``
  ship in this package's ``resources/tessdata``. Gradle extracts them to real files.
- **No network:** the app's manifest has no INTERNET permission, so Android refuses every
  socket. The desktop's in-process guard stays on as a second layer.
"""

from __future__ import annotations

import io
import os
import platform
import sys
import threading
from base64 import b64encode
from pathlib import Path

from heocr_desktop import engine, models
from heocr_mobile import pdf_fonts

RESOURCES = Path(__file__).resolve().parent / "resources"
EXECUTABLE = "libtesseract_exec.so"


def _android_context():
    from com.chaquo.python import Python  # Chaquopy's Java bridge, present only on Android

    return Python.getPlatform().getApplication()


def native_library_dir() -> Path:
    return Path(str(_android_context().getApplicationInfo().nativeLibraryDir))


def prepare() -> None:
    """Point the engine at the bundled Tesseract and stock models, and block the network."""
    engine.install_offline_guard()
    from heocr_mobile import photo_inference

    pdf_fonts.configure()
    native_dir = native_library_dir()
    photo_inference.install(native_dir / "libncnn.so", RESOURCES / "models" / "photo")
    from heocr_mobile.handwriting import configure as configure_handwriting

    configure_handwriting(native_dir / "libonnxruntime.so", native_dir / "libheocr_handwriting.so",
                          RESOURCES / "models" / "handwriting")
    from heocr_mobile.tables import configure as configure_tables

    configure_tables(native_dir / "libonnxruntime.so", native_dir / "libheocr_handwriting.so",
                     RESOURCES / "models" / "tables")
    os.environ["HEOCR_MODELS"] = str(RESOURCES / "models")
    engine.configure(tesseract=native_dir / EXECUTABLE, tessdata=RESOURCES / "tessdata")


# A reconstructed activity can outlive the window that requested the first reading.
# Registration changes process-wide engine hooks. Serialize it and retry after a failure.
_reader_lock = threading.Lock()
_readers_ready = False


def readers_ready():
    return _readers_ready


def prepare_readers():
    global _readers_ready
    with _reader_lock:
        if not _readers_ready:
            prepare()
            _readers_ready = True


def handwriting_available():
    """Before registration, use the same asset requirements as handwriting.configure."""
    registered = engine.mobile_handwriting_available()
    if sys.platform == "ios" or _readers_ready or registered:
        return registered
    folder = RESOURCES / "models" / "handwriting"
    if not all((folder / f).is_file() for f in ("pins.json", "reader.ort", "priors.json.gz")):
        return False
    native = native_library_dir()
    return all((native / f).is_file() for f in ("libonnxruntime.so", "libheocr_handwriting.so"))


def private_storage() -> Path:
    return Path(str(_android_context().getNoBackupFilesDir().getAbsolutePath()))


def model_files():
    from heocr.models import bundled_dir

    rows = []
    for choice, name in models.HEOCR_NAME.items():
        for folder in (RESOURCES / "models", bundled_dir()):
            path = folder / f"{name}.traineddata"
            if path.is_file():
                rows.append((choice, path.stat().st_size))
                break
    for choice in ("heb", "eng"):
        path = RESOURCES / "tessdata" / f"{choice}.traineddata"
        if path.is_file():
            rows.append((choice, path.stat().st_size))
    photo = RESOURCES / "models" / "photo"
    for key, name in (("photo_detector", "ppocrv5_mobile_det"), ("photo_orientation", "orient-v1")):
        parts = (bundled_dir() / f"{name}.onnx", photo / f"{name}.param", photo / f"{name}.bin")
        if all(path.is_file() for path in parts):
            rows.append((key, sum(path.stat().st_size for path in parts)))
    handwritten = RESOURCES / "models" / "handwriting" / "reader.ort"
    if handwriting_available() and handwritten.is_file():
        rows.append(("handwriting", handwritten.stat().st_size))
    return rows


def saved_photo_uris(path):
    """The saved picture's pages, small enough to show together; none when it can't be opened."""
    from PIL import Image, ImageOps

    pages = []
    try:
        with Image.open(path) as source:
            # Only a TIFF's frames are pages: a phone's JPEG may hold a second picture for its own use.
            count = source.n_frames if source.format == "TIFF" else 1
            edge = max(600, round(1200 * min(1, 10 / count) ** .5))  # a long document: smaller pages, none left out
            for frame in range(count):
                source.seek(frame)
                with ImageOps.exif_transpose(source) as oriented:
                    oriented.thumbnail((edge, edge))
                    with oriented.convert("RGB") as rgb:
                        output = io.BytesIO()
                        rgb.save(output, format="JPEG", quality=86)
                pages.append("data:image/jpeg;base64," + b64encode(output.getvalue()).decode("ascii"))
    except (OSError, ValueError, Image.DecompressionBombError):
        return []
    return pages


def app_locale_available() -> bool:
    return int(_jclass("android.os.Build$VERSION").SDK_INT) >= 33


def open_app_locale(activity):
    Intent = _jclass("android.content.Intent")
    settings = _jclass("android.provider.Settings")
    intent = Intent(settings.ACTION_APP_LOCALE_SETTINGS)
    intent.setData(_jclass("android.net.Uri").parse("package:" + str(activity.getPackageName())))
    try:
        activity.startActivity(intent)
    except _jclass("android.content.ActivityNotFoundException"):
        activity.startActivity(Intent(settings.ACTION_LOCALE_SETTINGS))


def language() -> str:
    """``he`` when the phone's language is Hebrew (Java still reports it as ``iw``), else ``en``."""
    try:
        from java import jclass

        code = str(jclass("java.util.Locale").getDefault().getLanguage()).lower()
    except Exception:  # noqa: BLE001 - off Android, or no locale: English
        return "en"
    return "he" if code in ("he", "iw") else "en"


CLIPBOARD_LIMIT = 250_000  # letters, two bytes each: half of what one Android transaction can carry


def copy_text(text: str) -> None:
    from java import jclass

    context = _android_context()
    clipboard = context.getSystemService(jclass("android.content.Context").CLIPBOARD_SERVICE)
    clipboard.setPrimaryClip(jclass("android.content.ClipData").newPlainText("HeOCR", text))


# -- documents from other apps: the system picker and the share sheet ---------------------

# What the picker offers and the share sheet accepts. heocr decides the format from the content.
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIME_TYPES = (
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    XLSX_MIME,
    "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    "text/html",
    "image/*",
)
MAX_BYTES = 200 * 1024 * 1024  # heocr's own limit is checked again when it reads


def _jclass(name: str):
    from java import jclass

    return jclass(name)


def _strings(values):
    """A Java String[]: Chaquopy cannot choose an Intent.putExtra overload for a Python list."""
    from java import jarray

    return jarray(_jclass("java.lang.String"))(list(values))


def open_document_intent():
    """The system picker (Storage Access Framework), for the types in ``MIME_TYPES``."""
    Intent = _jclass("android.content.Intent")
    intent = Intent(Intent.ACTION_OPEN_DOCUMENT)
    intent.addCategory(Intent.CATEGORY_OPENABLE)
    intent.setType("*/*")
    intent.putExtra(Intent.EXTRA_MIME_TYPES, _strings(MIME_TYPES))
    return intent


def pick_picture_intent():
    """Let Android select one or several images and grant access to their URIs."""
    Intent = _jclass("android.content.Intent")
    intent = Intent(Intent.ACTION_GET_CONTENT)
    intent.addCategory(Intent.CATEGORY_OPENABLE)
    intent.setType("image/*")
    intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, True)
    return intent


def picked_uris(data) -> list:
    """What a picker returned, in its order: several come as clip data, one may come either way."""
    if data is None:
        return []
    clip = data.getClipData()
    if clip is not None and clip.getItemCount():
        return [clip.getItemAt(i).getUri() for i in range(clip.getItemCount())]
    uri = data.getData()
    return [] if uri is None else [uri]


def incoming_uris(intent) -> list:
    """What a SEND or SEND_MULTIPLE (share sheet) or a VIEW (open with) intent carries, in its order."""
    if intent is None:
        return []
    Intent = _jclass("android.content.Intent")
    if intent.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY:
        return []  # reopened from Recents: Android sends the intent of the task's first launch again
    action = intent.getAction()
    if action == Intent.ACTION_SEND:
        uris = [intent.getParcelableExtra(Intent.EXTRA_STREAM)]
    elif action == Intent.ACTION_SEND_MULTIPLE:
        several = intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)
        uris = [] if several is None else [several.get(i) for i in range(several.size())]
    elif action == Intent.ACTION_VIEW:
        uris = [intent.getData()]
    else:
        uris = []
    return [uri for uri in uris if uri is not None]


def _column(uri, column: str):
    """One column of a content URI's metadata row (name, size), or None when the provider has none."""
    cursor = _android_context().getContentResolver().query(uri, _strings([column]), None, None, None)
    if cursor is None:
        return None
    try:
        if not cursor.moveToFirst() or cursor.isNull(0):
            return None
        return cursor.getString(0) if column == "_display_name" else cursor.getLong(0)
    finally:
        cursor.close()


def display_name(uri) -> str:
    """The document's name as its app shows it, for the status line; never used as a path."""
    name = _column(uri, str(_jclass("android.provider.OpenableColumns").DISPLAY_NAME))
    return str(name) if name else "document"


def declared_size(uri) -> int | None:
    """The size the providing app declares for a document, to check the copy against; None if unknown."""
    size = _column(uri, str(_jclass("android.provider.OpenableColumns").SIZE))
    return int(size) if size is not None else None


def copy_to(uri, folder: Path) -> tuple[Path, int]:
    """Copy a content URI into the app's own cache, so heocr reads a plain file; (path, bytes copied)."""
    from java import jarray, jbyte

    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "incoming"
    stream = _android_context().getContentResolver().openInputStream(uri)
    if stream is None:
        raise OSError("the document could not be opened")
    buffer = jarray(jbyte)(1 << 16)
    size = 0
    try:
        with target.open("wb") as out:
            while True:
                n = stream.read(buffer)
                if n < 0:
                    break
                size += n
                if size > MAX_BYTES:
                    raise OSError("the document is too large")
                out.write(bytes(buffer)[:n])
    finally:
        stream.close()
    return target, size


HEIF_BRANDS = (b"heic", b"heix", b"heim", b"heis", b"mif1", b"avif")
MAX_DECODED_PIXELS = 50_000_000  # heocr reads at most 40 million; a larger photo is halved while it is decoded


def make_readable(path: Path) -> None:
    """Turn a HEIC (or AVIF) photo into a JPEG in place; heocr reads neither. Any other file is left alone, and so is
    a photo this phone cannot decode: heocr then says its format is not supported."""
    with path.open("rb") as file:
        head = file.read(12)
    if head[4:8] == b"ftyp" and head[8:] in HEIF_BRANDS:
        try:
            decode_heif(path)
        except Exception as exc:  # noqa: BLE001 - Android before 9, or a codec error
            print(f"HeOCR photo not decoded: {type(exc).__name__}", flush=True)


def decode_heif(path: Path) -> None:
    """Android's own decoder: it stands the photo upright. The camera's make and model go along, as heocr reads a phone's
    JPEG by them."""
    from java import dynamic_proxy

    ImageDecoder, File = _jclass("android.graphics.ImageDecoder"), _jclass("java.io.File")
    ExifInterface = _jclass("androidx.exifinterface.media.ExifInterface")

    class Settings(dynamic_proxy(_jclass("android.graphics.ImageDecoder$OnHeaderDecodedListener"))):
        def onHeaderDecoded(self, decoder, info, source):
            decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE)
            size, sample = info.getSize(), 1
            while size.getWidth() * size.getHeight() > MAX_DECODED_PIXELS * sample * sample:
                sample *= 2
            decoder.setTargetSampleSize(sample)

    camera = ExifInterface(str(path))
    bitmap = ImageDecoder.decodeBitmap(ImageDecoder.createSource(File(str(path))), Settings())
    decoded = path.with_name(path.name + ".jpg")
    try:
        stream = _jclass("java.io.FileOutputStream")(str(decoded))
        try:
            if not bitmap.compress(_jclass("android.graphics.Bitmap$CompressFormat").JPEG, 95, stream):
                raise OSError("the photo could not be converted")
        finally:
            stream.close()
            bitmap.recycle()
        tags = ExifInterface(str(decoded))
        for tag in ("Make", "Model"):
            tags.setAttribute(tag, camera.getAttribute(tag))
        tags.saveAttributes()
        decoded.replace(path)
    finally:
        decoded.unlink(missing_ok=True)


def create_document_intent(name: str, mime: str):
    """The system "save as" screen (Storage Access Framework), suggesting a file name."""
    Intent = _jclass("android.content.Intent")
    intent = Intent(Intent.ACTION_CREATE_DOCUMENT)
    intent.addCategory(Intent.CATEGORY_OPENABLE)
    intent.setType(mime)
    # A typed Java String: Chaquopy cannot always choose an Intent.putExtra overload for a Python value.
    intent.putExtra(Intent.EXTRA_TITLE, _jclass("java.lang.String")(name))
    # Start in Downloads (SPEC 3.9). The picker treats it as a hint and falls back to its own choice.
    downloads = _jclass("android.provider.DocumentsContract").buildDocumentUri(
        "com.android.externalstorage.documents", "primary:Download")
    intent.putExtra(_jclass("android.provider.DocumentsContract").EXTRA_INITIAL_URI, downloads)
    return intent


def in_downloads(uri) -> bool:
    """True when a saved document's address is in the Downloads folder (for "Saved to Downloads")."""
    authority = str(uri.getAuthority() or "")
    if authority == "com.android.providers.downloads.documents":
        return True
    try:
        doc_id = str(_jclass("android.provider.DocumentsContract").getDocumentId(uri))
    except Exception:  # noqa: BLE001 - not a documents-provider address
        return False
    return authority == "com.android.externalstorage.documents" and doc_id.startswith("primary:Download/")


def write_to(uri, data: bytes) -> None:
    """Write a saved file's bytes to the place the user chose."""
    from java import jarray, jbyte

    stream = _android_context().getContentResolver().openOutputStream(uri, "wt")
    if stream is None:
        raise OSError("the file could not be written")
    try:
        stream.write(jarray(jbyte)(data))
    finally:
        stream.close()


# -- the screen: system bars, text size, the browser (design/android/SPEC.md, sections 3.4 to 3.8) -----

BAR_LIGHT, BAR_NIGHT = "#ffffff", "#141414"  # the page background (--bg) in each theme


def night(activity) -> bool:
    """True when the phone is in its dark theme (the app's DayNight theme follows it)."""
    Configuration = _jclass("android.content.res.Configuration")
    mode = activity.getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK
    return mode == Configuration.UI_MODE_NIGHT_YES


def style_system_bars(activity) -> None:
    """Status and navigation bars in the page's background, with icons that read on it."""
    dark = night(activity)
    window = activity.getWindow()
    colour = _jclass("android.graphics.Color").parseColor(BAR_NIGHT if dark else BAR_LIGHT)
    window.setStatusBarColor(colour)
    window.setNavigationBarColor(colour)
    controller = _jclass("androidx.core.view.WindowCompat").getInsetsController(window, window.getDecorView())
    controller.setAppearanceLightStatusBars(not dark)
    controller.setAppearanceLightNavigationBars(not dark)


def follow_configuration(app, callback) -> None:
    """Call ``callback`` when the phone's theme, text size or window changes. The activity stays as it is then
    (scripts/android_patch_activity.py), so a reading and its result are not lost; Toga's own handler is empty."""
    app._impl._listener.onConfigurationChanged = lambda configuration: callback()


def restyle(activity) -> None:
    """The system bars after the theme changed. From Android 15 the status bar is a view that Briefcase's activity
    colours once, when it is created."""
    style_system_bars(activity)
    content = activity.findViewById(_jclass("android.R$id").content)
    frame = content.getParent()
    bar = frame.getChildAt(frame.getChildCount() - 1)
    if bar is not content and frame.getChildCount() > 1:
        bar.setBackgroundColor(_jclass("android.graphics.Color").parseColor(BAR_NIGHT if night(activity) else BAR_LIGHT))


def keep_awake(activity, on: bool) -> None:
    """While ``on``, the screen does not time out (no permission needed; applies to this window only)."""
    window = activity.getWindow()
    flag = _jclass("android.view.WindowManager$LayoutParams").FLAG_KEEP_SCREEN_ON
    if on:
        window.addFlags(flag)
    else:
        window.clearFlags(flag)


def configure_webview(webview, activity) -> int:
    """A phone page, not a zoomable web page: the viewport tag holds (``width=device-width``, scale 1),
    no pinch zoom (Toga turns it on) and no text boosting, and the text follows the phone's font size
    setting (the layout holds at 200%). Returns the text zoom in percent."""
    settings = webview.getSettings()
    settings.setUseWideViewPort(True)
    settings.setLoadWithOverviewMode(False)
    allow_zoom(webview, False)
    settings.setLayoutAlgorithm(_jclass("android.webkit.WebSettings$LayoutAlgorithm").NORMAL)
    # One CSS pixel per dp, pinned. Left to the WebView (setInitialScale(0)), the first page on some
    # starts drew about 1.5 times too large, whatever its viewport tag said.
    density = activity.getResources().getDisplayMetrics().density
    webview.setInitialScale(round(density * 100))
    scale = activity.getResources().getConfiguration().fontScale
    wanted = max(50, min(300, round(scale * 100)))
    default = settings.getTextZoom()
    # Always set it: left at its default, a recent System WebView also zooms the whole page by the font
    # scale (Android 14 emulator, 200%: icons and layout doubled, text larger still). Set explicitly, the
    # text alone scales. Android 15 at 200% still draws the text too large: issue #23.
    settings.setTextZoom(wanted)
    print(f"HeOCR text zoom: font_scale={scale:.2f} webview_default={default} now={settings.getTextZoom()}", flush=True)
    return int(settings.getTextZoom())


def allow_zoom(webview, allowed: bool) -> None:
    """Pinch zoom on the reading itself (a document to read closely), not on the app's screens.
    The phone's font size setting scales the text everywhere either way."""
    settings = webview.getSettings()
    settings.setSupportZoom(allowed)
    settings.setBuiltInZoomControls(allowed)
    settings.setDisplayZoomControls(False)


def open_in_browser(activity, url: str) -> bool:
    """Open a website link in the phone's browser, never inside the app; False when there is none."""
    Intent = _jclass("android.content.Intent")
    intent = Intent(Intent.ACTION_VIEW, _jclass("android.net.Uri").parse(url))
    try:
        activity.startActivity(intent)
    except Exception:  # noqa: BLE001 - no browser on the phone
        return False
    return True


def write_mail(activity, url: str) -> bool:
    """Open a mailto: letter in the phone's mail app, for the person to finish and send; False when there is none."""
    Intent = _jclass("android.content.Intent")
    try:
        activity.startActivity(Intent(Intent.ACTION_SENDTO, _jclass("android.net.Uri").parse(url)))
    except Exception:  # noqa: BLE001 - no mail app on the phone
        return False
    return True


def system() -> str:
    """The system and the processor type for a problem report. The phone's model stays out: the privacy page doesn't name it."""
    return f"Android {phone()['android']} {platform.machine()}"


def phone() -> dict:
    """The Android version and phone model, for "Copy technical details" (never anything personal)."""
    Build = _jclass("android.os.Build")
    return {"android": str(Build.VERSION.RELEASE), "sdk": int(Build.VERSION.SDK_INT), "model": str(Build.MODEL)}


# -- share and open (design/android/SPEC.md, section 9: heocr:share, heocr:open-saved) ----------

SHARE_TEXT_LIMIT = 100_000  # characters; longer text goes as a .txt file (an intent extra has a size limit)


def api_level() -> int:
    return int(_jclass("android.os.Build$VERSION").SDK_INT)


def share_intent(text: str, name: str, cache: Path):
    """Share inline text, using a file if the text would exceed the intent budget."""
    if len(text) > SHARE_TEXT_LIMIT:
        return share_file_intent(text.encode("utf-8"), name, "txt", "text/plain", cache)
    Intent = _jclass("android.content.Intent")
    send = Intent(Intent.ACTION_SEND)
    send.setType("text/plain")
    send.putExtra(Intent.EXTRA_TEXT, _jclass("java.lang.String")(text))
    return Intent.createChooser(send, None)


def shared_folder(cache: Path) -> Path:
    """The one folder of the cache the app's FileProvider can hand to another app."""
    folder = cache / "shared"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def provider_uri(path: Path):
    context = _android_context()
    return _jclass("androidx.core.content.FileProvider").getUriForFile(
        context, f"{context.getPackageName()}.fileprovider", _jclass("java.io.File")(str(path)))


def capture_photo_intent(path: Path):
    """The phone's camera app, writing its photo to ``path`` in the shared folder."""
    MediaStore = _jclass("android.provider.MediaStore")
    intent = _jclass("android.content.Intent")(MediaStore.ACTION_IMAGE_CAPTURE)
    intent.putExtra(MediaStore.EXTRA_OUTPUT, provider_uri(path))
    return intent


def share_file_intent(data: bytes, name: str, suffix: str, mime: str, cache: Path):
    from tempfile import mkdtemp

    Intent = _jclass("android.content.Intent")
    send = Intent(Intent.ACTION_SEND)
    send.setType(mime)
    # A later share of the same name must not replace a URI another app is still reading.
    path = Path(mkdtemp(dir=shared_folder(cache))) / f"{name}.{suffix}"
    path.write_bytes(data)
    send.putExtra(Intent.EXTRA_STREAM, provider_uri(path))
    send.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    return Intent.createChooser(send, None)


def view_intent(uri, mime: str):
    """Open a saved document in the phone's app for its type; None when no app can open it."""
    Intent = _jclass("android.content.Intent")
    view = Intent(Intent.ACTION_VIEW)
    view.setDataAndType(uri, mime)
    view.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    # The manifest's <queries> lets the app see the viewers for its two types (Android 11 and later).
    if _android_context().getPackageManager().queryIntentActivities(view, 0).isEmpty():
        return None
    return view
