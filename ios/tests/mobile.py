"""Exercise the iOS app and its native packages using the repository's invented pages."""

import asyncio
import json
import socket
import traceback
from pathlib import Path

from rubicon.objc import ObjCClass

from heocr_desktop import engine, exports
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

    async def import_file(self, file):
        # Present the real Files picker headlessly. Supply the same selected-URL
        # delegate callback that Files would give the app after a user picks it.
        task = self.loop.create_task(self.open_file())
        parent = controller(self)
        for _ in range(30):
            picker = parent.presentedViewController
            if (picker is not None and picker.isKindOfClass_(UIDocumentPicker)
                    and picker.delegate is not None and not picker.isBeingPresented()):
                break
            await asyncio.sleep(.2)
        else:
            task.cancel()
            raise AssertionError("Files picker did not present")
        picker.delegate.documentPicker_didPickDocumentsAtURLs_(picker, [NSURL.fileURLWithPath_(str(file))])
        picker.dismissViewControllerAnimated_completion_(False, None)
        await asyncio.wait_for(task, timeout=60)
        for _ in range(30):
            if parent.presentedViewController is None:
                return
            await asyncio.sleep(.2)
        raise AssertionError("Files picker did not dismiss")

    async def exercise(self):
        try:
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
            print("HEOCR_IOS_SMOKE_OK", flush=True)
        except Exception:
            traceback.print_exc()
            print("HEOCR_IOS_SMOKE_FAILED", flush=True)


if __name__ == "__main__":
    SmokeApp("HeOCR", "io.github.heocr.mobile").main_loop()
