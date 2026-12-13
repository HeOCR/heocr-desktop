"""Exercise the iOS app and its native packages using the repository's invented pages."""

import asyncio
import hashlib
import json
import socket
import traceback
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
from PIL import Image
from rubicon.objc import ObjCClass

from heocr_desktop import engine, exports
from heocr_mobile import camera, ios_device
from heocr_mobile.app import HeOCR
from heocr_mobile.ios_device import NSURL, RESOURCES, UIDocumentPicker, controller

FIXTURES = Path(__file__).resolve().parent / "fixtures"


class SmokeApp(HeOCR):
    def startup(self):
        super().startup()
        self.loop.create_task(self.exercise())

    async def wait_for_text(self, expected):
        for _ in range(60):
            page = await self.webview.evaluate_javascript("document.body && document.body.innerText")
            if expected in str(page):
                return
            await asyncio.sleep(.2)
        raise AssertionError(f"Did not render {expected!r}")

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
        await asyncio.wait_for(task, timeout=60)
        await self.wait_for_dismissal()

    async def shared_result(self, name, expected_route):
        # A slow CI simulator can take ~25 s to read the shared photo after a cold start.
        for _ in range(300):
            if self.result_name == name:
                break
            await asyncio.sleep(.2)
        else:
            raise AssertionError("Shared document did not reach the result")
        assert self.last[0].routes == {expected_route: 1} and "הדקלים" in self.doc.text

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

        self.set_handwriting("off")
        assert not self.choices.handwriting

    async def exercise(self):
        try:
            # The Swift item-provider checks staged these in the installed App Group.
            await self.shared_result("garden-photo.png", "ocr")
            inbox = ios_device.share_inbox()
            assert inbox is not None
            assert [path.name for path in inbox.glob("*/*")] == ["garden.pdf"]
            ObjCClass("NSNotificationCenter").defaultCenter.postNotificationName_object_(
                "UIApplicationDidBecomeActiveNotification", None)
            await self.shared_result("garden.pdf", "text_layer")
            assert not list(inbox.iterdir())
            print("HEOCR_IOS_SHARED_IN_OK", flush=True)
            for kind in (None, "txt", "docx", "json"):
                await self.share_result(kind)
            print("HEOCR_IOS_SHARE_SHEETS_OK", flush=True)
            self.go_home()
            await self.wait_for_text(self.t["sample"])
            try:
                socket.getaddrinfo("heocr.invalid", 443)
            except engine.NetworkBlocked:
                pass
            else:
                raise AssertionError("App did not install the offline guard")

            await self.webview.evaluate_javascript("document.querySelector('a[href=\"heocr:sample\"]').click()")
            await self.wait_for_text("הדקלים")
            print("HEOCR_IOS_WEBVIEW_ACTION_OK", flush=True)

            await self.import_file(RESOURCES / "sample" / "sample.png")
            assert self.source[0] != RESOURCES / "sample" / "sample.png"
            assert self.last[0].routes == {"ocr": 1}
            assert "heocr_modern_measured" in str(self.last[0].used)
            assert "הדקלים" in self.doc.text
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
            await self.wait_for_text("הדקלים")
            print("HEOCR_IOS_PDF_OK", flush=True)

            scan = FIXTURES / "garden-scan.pdf"
            await self.import_file(scan)
            assert self.last[0].routes == {"ocr": 1}
            await self.wait_for_text("הדקלים")
            print("HEOCR_IOS_SCANNED_PDF_OK", flush=True)

            last = self.doc
            await self.import_file()
            assert self.doc is last and not self.ios_importing
            await self.scan_handoff()
            await self.photo_text_matches_desktop()
            print("HEOCR_IOS_VISIONKIT_HANDOFF_OK", flush=True)
            self.check_handwriting()
            print("HEOCR_IOS_HANDWRITING_OK", flush=True)
            print("HEOCR_IOS_SMOKE_OK", flush=True)
        except Exception:
            traceback.print_exc()
            print("HEOCR_IOS_SMOKE_FAILED", flush=True)


if __name__ == "__main__":
    SmokeApp("HeOCR", ios_device.bundle_id()).main_loop()
