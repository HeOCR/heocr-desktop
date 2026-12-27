"""Exercise the iOS app and its native packages using the repository's invented pages."""

import asyncio
import hashlib
import json
import shutil
import socket
import time
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import numpy as np
from PIL import Image, ImageFilter
from rubicon.objc import NSObject, ObjCClass, objc_property

from heocr_desktop import engine, exports
from heocr_mobile import camera, ios_device, screens
from heocr_mobile.app import HeOCR
from heocr_mobile.ios_device import NSURL, RESOURCES, UIDocumentPicker, controller

FIXTURES = Path(__file__).resolve().parent / "fixtures"

# Warm reads of the smoke's pages by HeOCR 0.4.15 on an M4 Mac's iOS 26.2 simulator: a first launch and a relaunch
# both took 0.0-2.4 s per page (the text-layer PDF, 0.1 s or less, is floored at 0.5 s). A read fails the smoke only
# when it is over READ_LIMIT times this, scaled by how much slower than that Mac the runner is (calibration below):
# a shared CI runner has been 20x slower with nothing wrong in the app.
MAC_READ_SECONDS = {"sample.png": 1.2, "garden.pdf": 0.5, "garden-scan.pdf": 1.7, "garden-photo.jpg": 1.4,
                    "garden-photo-head.jpg": 2.1, "garden-photo-side.jpg": 2.4}
READ_LIMIT = 5
# calibration_seconds() on the same Mac (CPython + Pillow, no OCR): 0.21 s.
MAC_CALIBRATION_SECONDS = 0.21


def calibration_seconds():
    # A fixed CPU load with no OCR, so the runner's speed is measured apart from the reader under test.
    started = time.perf_counter()
    total = 0
    for value in range(1_500_000):
        total += value * value % 7
    image = Image.new("L", (1200, 1600), 255)
    for _ in range(6):
        image = image.filter(ImageFilter.GaussianBlur(2)).resize((1201, 1599)).resize((1200, 1600))
    return time.perf_counter() - started


class PickedPicture(NSObject):
    """What the photo picker hands its delegate: something with an itemProvider."""
    itemProvider = objc_property()  # a property, as on PHPickerResult


class SmokeApp(HeOCR):
    # Until the runner is measured: the first reads after a cold start (the shared-in photo) get a wide margin.
    slower = 20.0

    def startup(self):
        self.results = []  # the names of the documents whose result was shown, in order
        super().startup()
        self.loop.create_task(self.exercise())

    def show(self, page, screen):
        if screen == "result":
            self.results.append(self.result_name)
        super().show(page, screen)

    def read_seconds(self, name):
        # Time allowed for a warm read of one of the smoke's pages on this runner.
        return READ_LIMIT * MAC_READ_SECONDS[name] * self.slower

    def wait_seconds(self, name=None):
        # A page with a read behind it gets its read allowance plus 10 s to render; a page with none gets 12 s.
        return 12 if name is None else self.read_seconds(name) + 10

    def check_read(self, name):
        seconds = self.last[0].seconds
        allowed = self.read_seconds(name)
        assert seconds <= allowed, (f"{name} took {seconds:.1f} s; allowed {allowed:.1f} s "
                                    f"({READ_LIMIT} x {MAC_READ_SECONDS[name]} s on the Mac x runner {self.slower:.1f})")

    async def check_imported_read(self, name):
        # The system's file picker starts its own processes, and on CI's few cores a read right behind it took about twice
        # as long as the same read just before (4.9 and 9.7 s, 5.3 and 10.7 s, 8.0 and 14.3 s; 12-23 and 12-24). A read over
        # its limit there is read once more without the picker; a reader that is really slow is over the limit again.
        seconds, allowed = self.last[0].seconds, self.read_seconds(name)
        if seconds > allowed:
            print(f"HEOCR_IOS_READ_AGAIN {name}: {seconds:.1f} s behind the picker; allowed {allowed:.1f} s", flush=True)
            path, shown, photo = self.source
            await self.read(path, shown, photo=photo)
        self.check_read(name)

    def measure_runner(self, first_read):
        measured = min(calibration_seconds() for _ in range(3))
        self.slower = max(1.0, measured / MAC_CALIBRATION_SECONDS)
        print(f"HEOCR_IOS_RUNNER first_read={first_read:.1f}s calibration={measured:.3f}s "
              f"slower={self.slower:.1f} sample_read_allowed={self.read_seconds('sample.png'):.1f}s", flush=True)

    async def wait_for_text(self, expected, name=None):
        deadline = time.monotonic() + self.wait_seconds(name)
        while time.monotonic() < deadline:
            page = await self.webview.evaluate_javascript("document.body && document.body.innerText")
            if expected in str(page):
                return
            await asyncio.sleep(.2)
        raise AssertionError(f"Did not render {expected!r} within {self.wait_seconds(name):.0f} s")

    async def presented(self, native_type):
        parent = controller(self)
        for _ in range(50):
            native = parent.presentedViewController
            if native is not None and native.isKindOfClass_(native_type) and not native.isBeingPresented():
                return native
            await asyncio.sleep(.2)
        raise AssertionError("Native iOS sheet did not present")

    async def wait_for_dismissal(self):
        for _ in range(30):
            if controller(self).presentedViewController is None:
                return
            await asyncio.sleep(.2)
        raise AssertionError("Native iOS sheet did not dismiss")

    async def import_file(self, file=None):
        # Invoke the real Files picker delegates with an invented fixture or cancellation.
        task = self.loop.create_task(self.open_file())
        picker = await self.presented(UIDocumentPicker)
        assert not picker.allowsMultipleSelection
        if file is None:
            picker.delegate.documentPickerWasCancelled_(picker)
        else:
            picker.delegate.documentPicker_didPickDocumentsAtURLs_(picker, [NSURL.fileURLWithPath_(str(file))])
        picker.dismissViewControllerAnimated_completion_(False, None)
        await asyncio.wait_for(task, timeout=60 if file is None else self.wait_seconds(file.name))
        await self.wait_for_dismissal()

    async def pick_two_pictures(self):
        # The real photo picker and its delegate, with two invented pages; the screen stays on only while reading.
        phone = ObjCClass("UIApplication").sharedApplication
        sample = RESOURCES / "sample" / "sample.png"
        task = self.loop.create_task(self.pick_picture())
        picker = await self.presented(ObjCClass("PHPickerViewController"))
        assert picker.configuration.selectionLimit == 0 and picker.configuration.selection == 1
        picked = []
        for _ in range(2):
            item = PickedPicture.new()
            item.itemProvider = ObjCClass("NSItemProvider").alloc().initWithContentsOfURL_(
                NSURL.fileURLWithPath_(str(sample)))
            picked.append(item)
        picker.delegate.picker_didFinishPicking_(picker, picked)
        awake = False
        deadline = time.monotonic() + 2 * self.wait_seconds("sample.png") + 60
        while not task.done() and time.monotonic() < deadline:
            awake = awake or (self.screen == "reading" and bool(phone.isIdleTimerDisabled()))
            await asyncio.sleep(.05)
        await asyncio.wait_for(task, timeout=1)
        assert self.source[0].name == "incoming" and self.result_name == camera.PICTURES_NAME[self.lang], self.result_name
        assert self.last[0].routes == {"ocr": 2}, self.last[0].routes
        assert "הדקלים" in self.doc.text
        assert awake, "the screen could time out while the pictures were read"
        assert not phone.isIdleTimerDisabled(), "the screen is still held on after the reading"
        await self.wait_for_dismissal()

    async def shared_result(self, name, expected_route):
        # The warm-up: the shared photo is the first read after a cold start; a slow CI simulator took ~25 s.
        deadline = time.monotonic() + 180
        while self.result_name != name:
            if time.monotonic() > deadline:
                raise AssertionError("Shared document did not reach the result")
            await asyncio.sleep(.2)
        assert self.last[0].routes == {expected_route: 1} and "הדקלים" in self.doc.text

    def share_in(self, file, name):
        """What the Share extension leaves in the inbox, and the return to the app that follows."""
        folder = ios_device.share_inbox() / str(uuid4())  # in small letters, as the extension names it
        folder.mkdir(parents=True)
        shutil.copyfile(file, folder / name)
        ObjCClass("NSNotificationCenter").defaultCenter.postNotificationName_object_(
            "UIApplicationDidBecomeActiveNotification", None)

    async def until(self, condition, what, seconds):
        deadline = time.monotonic() + seconds
        while not condition():
            assert time.monotonic() < deadline, f"{what}: not within {seconds:.0f} s; shown {self.results}"
            await asyncio.sleep(.05)

    async def shares_take_turns(self):
        # Shares during a reading are read after it, or at once when Home stops it. Six invented pages are the long reading.
        pdf, pages = FIXTURES / "garden.pdf", 6
        allowed = pages * self.wait_seconds("sample.png") + 60
        with TemporaryDirectory(dir=self.paths.cache) as work:
            long = Path(work) / "long.tiff"
            with Image.open(RESOURCES / "sample" / "sample.png") as page:
                page.save(long, save_all=True, append_images=[page] * (pages - 1))
            self.results.clear()
            self.share_in(long, "long.tiff")
            await self.until(lambda: self.reading is not None, "the shared pages are being read", 60)
            print("HEOCR_IOS_LONG_READING", flush=True)
            self.share_in(pdf, "during.pdf")
            await self.until(lambda: len(self.results) == 2, "both shares", allowed)
            assert self.results == ["long.tiff", "during.pdf"], self.results
            assert self.last[0].routes == {"text_layer": 1}

            self.results.clear()
            self.share_in(long, "stopped.tiff")
            await self.until(lambda: self.reading is not None, "the second reading", 60)
            self.share_in(pdf, "after-home.pdf")
            await asyncio.sleep(1)
            self.go_home()
            await self.until(lambda: self.results, "the share after Home", allowed)
            self.share_in(RESOURCES / "sample" / "sample.png", "again.png")
            await self.until(lambda: len(self.results) == 2, "one more share", allowed)
            assert self.results == ["after-home.pdf", "again.png"], self.results
        # After the last result, the app looks once more for a waiting document.
        await self.until(lambda: not self.busy(), "the app is free again", 12)
        assert not list(ios_device.share_inbox().iterdir())

    async def share_result(self, kind):
        activity = ios_device.UIActivity
        offered = []

        class RecordItems:
            @staticmethod
            def alloc():
                return RecordItems()

            def initWithActivityItems_applicationActivities_(self, items, activities):
                offered.extend(items)
                return activity.alloc().initWithActivityItems_applicationActivities_(items, activities)

        with patch.object(ios_device, "UIActivity", RecordItems):
            task = self.loop.create_task(self.share(kind))
            sheet = await self.presented(activity)
        assert len(offered) == 1
        if kind is None:
            assert offered[0] == self.doc.text and "הדקלים" in offered[0]
        else:
            path = Path(str(offered[0].path))
            assert path.suffix == f".{kind}" and path.stem == self.name
            if kind == "docx":
                with ZipFile(path) as word:
                    assert "הדקלים" in word.read("word/document.xml").decode()
            else:
                assert path.read_bytes() == exports.export(self.doc, kind)
        handler = sheet.completionWithItemsHandler
        sheet.dismissViewControllerAnimated_completion_(False, None)
        handler(None, False, None, None)
        await asyncio.wait_for(task, timeout=5)
        await self.wait_for_dismissal()
        if kind is not None:
            assert not path.exists()

    async def native_look(self):
        """The iPhone design's native parts: symbols, tint, text size, menus and the edge swipe."""
        assert set(screens.symbols) == set(screens.SF_SYMBOLS), sorted(screens.symbols)
        assert screens.text_percent == ios_device.text_percent()
        assert self.main_window._impl.native.tintColor is not None
        assert self.screen == "result"
        script = "(function(){var n=document.querySelector('.ios-nav'),b=document.querySelector('.ios-toolbar');" \
                 "return [n.getBoundingClientRect().top,innerHeight-b.getBoundingClientRect().bottom," \
                 "getComputedStyle(b.querySelector('.sf-share')).webkitMaskImage.slice(0,14)].join('|')})()"
        top, bottom, mask = str(await self.webview.evaluate_javascript(script)).split("|")
        assert abs(float(top)) < 1 and abs(float(bottom)) < 1 and mask == 'url("data:imag', (top, bottom, mask)
        alert = ObjCClass("UIAlertController")

        async def dismissed(task):
            sheet = await self.presented(alert)
            titles = [str(action.title) for action in sheet.actions]
            assert not task.done()
            sheet.dismissViewControllerAnimated_completion_(False, None)
            await self.wait_for_dismissal()
            task.cancel()
            return titles

        titles = await dismissed(self.loop.create_task(self.choose_share_ios()))
        assert len(titles) == 5 and titles[0] == self.t["sh_text"] and titles[-1] == self.t["cancel"], titles
        self.ios_text_size_changed()
        self.back_swipe()
        assert self.screen != "result", self.screen
        self.show_saved_readings()
        saved = self.saved_readings.entries()
        assert self.screen == "saved" and saved
        titles = await dismissed(self.loop.create_task(self.confirm_clear_saved_ios()))
        assert titles == [self.t["delete_all"], self.t["cancel"]], titles
        assert len(self.saved_readings.entries()) == len(saved)

    async def photo_text_matches_desktop(self):
        # Exact UTF-8 from the packaged desktop 0.4.7 app on the invented garden photos.
        expected = {
            "garden-photo.jpg": "3072dba5bc6cb3ee759b4076a0df4e0feee61e9bae13d1a1d8a32385154e5f12",
            "garden-photo-head.jpg": "83f15d987349ac78e9883e8e641eeb6800edbb999855b0560cfa8dbd43d8d25e",
            "garden-photo-side.jpg": "3fda23bffb6a26b30bce36ce204bd4d4c5fba44a3a75e79970ee28b3e1b4589e",
        }
        for name, digest in expected.items():
            await self.import_file(FIXTURES / name)
            assert self.last[0].kind == "ok", name
            await self.check_imported_read(name)
            assert "ocr_photo_pieces" in self.doc.pages[0].flags, name
            assert "photo_detector:ppocrv5_mobile_det" in self.doc.components, name
            assert "orientation:orient-v1.onnx" in self.doc.components, name
            assert hashlib.sha256(self.doc.text.encode("utf-8")).hexdigest() == digest, (name, self.doc.text)
        print("HEOCR_IOS_PHOTO_PARITY_OK", flush=True)

    async def scan_handoff(self):
        supported = ios_device.scanner_supported()
        print(f"HEOCR_IOS_VISIONKIT_SUPPORTED={supported}", flush=True)
        sample = RESOURCES / "sample" / "sample.png"
        with TemporaryDirectory(dir=self.paths.cache) as work:
            folder = Path(work)
            rotated = folder / "rotated.png"
            with Image.open(sample) as image:
                dimensions = image.size
                image.transpose(Image.Transpose.ROTATE_90).save(rotated)

            class Scan:
                pageCount = 2

                def imageOfPageAtIndex_(self, index):
                    return ios_device.UIImage.imageWithContentsOfFile_(str((sample, rotated)[index]))

            output = folder / camera.DOCUMENT_NAME
            count = ios_device.write_scan_pages(Scan(), folder)
            camera.write_document(folder, count, output, suffix=".png")
            with Image.open(output) as tiff:
                assert tiff.n_frames == 2 and tiff.size == dimensions
                tiff.seek(1)
                assert tiff.size == dimensions[::-1]
        # Exercise the failure-free dismissal callback without enabling a camera.
        native = ObjCClass("UIViewController").new()
        delegate = ios_device.ScannerDelegate.new()
        delegate.result = self.loop.create_future()
        controller(self).presentViewController_animated_completion_(native, False, None)
        delegate.documentCameraViewControllerDidCancel_(native)
        assert await asyncio.wait_for(delegate.result, timeout=5) is None
        await self.wait_for_dismissal()

    def check_handwriting(self):
        assert engine.mobile_handwriting_available()
        assert not self.choices.handwriting
        self.show_settings()
        self.set_handwriting("on")
        assert self.choices.handwriting

        factory, pin = engine._mobile_handwriting
        model = RESOURCES / "models/handwriting/reader.ort"
        assert hashlib.sha256(model.read_bytes()).hexdigest() == pin
        reader = factory()
        for width in (128, 259):
            pixels = np.zeros((1, 1, 64, width), dtype=np.float32)
            scores = reader.logprobs(pixels)
            assert scores.shape == (width // 4, 55)
            assert np.isfinite(scores).all()

        if self.choices.can_try_handwriting_first():
            self.set_handwriting("auto")
            assert self.choices.handwriting and self.choices.handwriting_auto_line
        self.set_handwriting("off")
        assert not self.choices.handwriting and not self.choices.handwriting_auto_line

    def check_tables(self):
        # The scan-table detector runs from its ORT copy through the handwriting bridge.
        from heocr.pdf import scantables

        assert scantables.available()
        session = scantables._session(scantables.PATH)
        heat, boxes = session.run(["center_logits", "box_ltrb"], {
            "page_ink": np.zeros((1, 1, scantables.HEIGHT, scantables.WIDTH), dtype=np.float32),
            "pair_features": np.zeros((1, 68), dtype=np.float32)})
        rows, cols = scantables.HEIGHT // scantables.STRIDE, scantables.WIDTH // scantables.STRIDE
        assert heat.shape == (1, 1, rows, cols) and boxes.shape == (1, 4, rows, cols)
        assert np.isfinite(heat).all() and np.isfinite(boxes).all()
        assert scantables.detect(Image.new("L", (1240, 1754), 255)) == []

    async def exercise(self):
        try:
            # The Swift item-provider checks staged these in the installed App Group.
            await self.shared_result("garden-photo.png", "ocr")
            first_read = self.last[0].seconds
            inbox = ios_device.share_inbox()
            assert inbox is not None
            assert [path.name for path in inbox.glob("*/*")] == ["garden.pdf"]
            ObjCClass("NSNotificationCenter").defaultCenter.postNotificationName_object_(
                "UIApplicationDidBecomeActiveNotification", None)
            await self.shared_result("garden.pdf", "text_layer")
            assert not list(inbox.iterdir())
            print("HEOCR_IOS_SHARED_IN_OK", flush=True)
            self.measure_runner(first_read)
            await self.shares_take_turns()
            print("HEOCR_IOS_SHARES_TAKE_TURNS_OK", flush=True)
            for kind in (None, "txt", "docx", "json"):
                await self.share_result(kind)
            print("HEOCR_IOS_SHARE_SHEETS_OK", flush=True)
            await self.native_look()
            print("HEOCR_IOS_LOOK_OK", flush=True)
            self.go_home()
            await self.wait_for_text(self.t["sample"])
            try:
                socket.getaddrinfo("heocr.invalid", 443)
            except engine.NetworkBlocked:
                pass
            else:
                raise AssertionError("App did not install the offline guard")

            await self.webview.evaluate_javascript("document.querySelector('a[href=\"heocr:sample\"]').click()")
            await self.wait_for_text("הדקלים", "sample.png")
            self.check_read("sample.png")
            print("HEOCR_IOS_WEBVIEW_ACTION_OK", flush=True)

            await self.import_file(RESOURCES / "sample" / "sample.png")
            assert self.source[0] != RESOURCES / "sample" / "sample.png"
            assert self.last[0].routes == {"ocr": 1}
            assert "heocr_modern_measured" in str(self.last[0].used)
            assert "הדקלים" in self.doc.text
            await self.check_imported_read("sample.png")
            await self.wait_for_text("הדקלים")
            print("HEOCR_IOS_IMAGE_OK", flush=True)
            self.copy()
            assert "הדקלים" in str(ObjCClass("UIPasteboard").generalPasteboard.string)
            record = json.loads(exports.export(self.doc, "json"))
            assert "הדקלים" in str(record)
            print("HEOCR_IOS_COPY_AND_JSON_OK", flush=True)

            pdf = FIXTURES / "garden.pdf"
            await self.import_file(pdf)
            assert self.last[0].routes == {"text_layer": 1}
            await self.check_imported_read("garden.pdf")
            await self.wait_for_text("הדקלים")
            print("HEOCR_IOS_PDF_OK", flush=True)

            scan = FIXTURES / "garden-scan.pdf"
            await self.import_file(scan)
            assert self.last[0].routes == {"ocr": 1}
            await self.check_imported_read("garden-scan.pdf")
            await self.wait_for_text("הדקלים")
            print("HEOCR_IOS_SCANNED_PDF_OK", flush=True)

            await self.pick_two_pictures()
            print("HEOCR_IOS_TWO_PICTURES_OK", flush=True)

            last = self.doc
            await self.import_file()
            assert self.doc is last and not self.ios_importing
            await self.scan_handoff()
            await self.photo_text_matches_desktop()
            print("HEOCR_IOS_VISIONKIT_HANDOFF_OK", flush=True)
            self.check_handwriting()
            self.check_tables()
            print("HEOCR_IOS_HANDWRITING_OK", flush=True)
            print("HEOCR_IOS_SMOKE_OK", flush=True)
        except Exception:
            traceback.print_exc()
            print("HEOCR_IOS_SMOKE_FAILED", flush=True)


if __name__ == "__main__":
    SmokeApp("HeOCR", ios_device.bundle_id()).main_loop()
