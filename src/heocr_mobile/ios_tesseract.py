"""Run the released reader's Tesseract commands against the bundled iOS C API."""

import ctypes as c
import os
import time
from pathlib import Path
from subprocess import CompletedProcess

from PIL import Image

PINNED_VERSION = "0.4.24"
TSV_HEADER = b"level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def bind(library, name, returns, *args):
    function = getattr(library, name)
    function.restype = returns
    function.argtypes = args
    return function


class NativeTesseract:
    def __init__(self, executable):
        library = c.CDLL(str(executable))
        ptr, text, integer = c.c_void_p, c.c_char_p, c.c_int
        self.version = bind(library, "TessVersion", text)
        self.create = bind(library, "TessBaseAPICreate", ptr)
        self.delete = bind(library, "TessBaseAPIDelete", None, ptr)
        self.init = bind(library, "TessBaseAPIInit3", integer, ptr, text, text)
        self.set_variable = bind(library, "TessBaseAPISetVariable", integer, ptr, text, text)
        self.set_psm = bind(library, "TessBaseAPISetPageSegMode", None, ptr, integer)
        self.set_dpi = bind(library, "TessBaseAPISetSourceResolution", None, ptr, integer)
        self.set_image = bind(library, "TessBaseAPISetImage", None, ptr, text, integer, integer, integer, integer)
        self.recognize = bind(library, "TessBaseAPIRecognize", integer, ptr, ptr)
        self.tsv = bind(library, "TessBaseAPIGetTsvText", ptr, ptr, integer)
        self.hocr = bind(library, "TessBaseAPIGetHOCRText", ptr, ptr, integer)
        self.free_text = bind(library, "TessDeleteText", None, ptr)
        self.create_monitor = bind(library, "TessMonitorCreate", ptr)
        self.delete_monitor = bind(library, "TessMonitorDelete", None, ptr)
        self.set_deadline = bind(library, "TessMonitorSetDeadlineMSecs", None, ptr, integer)
        self.executable = str(executable)

    def read_text(self, getter, api, index):
        text = getter(api, index)
        if not text:
            raise RuntimeError("Tesseract returned no output")
        try:
            return c.string_at(text)
        finally:
            self.free_text(text)

    def run(self, command, timeout):
        """Keep heocr's model verification, TSV/hOCR parsing and record provenance intact."""
        def completed(status=0, stdout=b""):
            return CompletedProcess(command, status, stdout, b"")

        if command[0] != self.executable:
            return completed(1)
        if command[1:] == ["--version"]:
            return completed(stdout=b"tesseract " + self.version() + b"\n")
        source, output, *options = command[1:]
        parsed = {"-c": []}
        while options and options[0] != "tsv":
            flag, value, *options = options
            if flag == "-c":
                parsed[flag].append(value.split("=", 1))
            elif flag in ("--tessdata-dir", "-l", "--psm", "--dpi"):
                parsed[flag] = value
            else:
                return completed(1)
        if options != ["tsv"]:
            return completed(1)

        api = self.create()
        monitor = self.create_monitor()
        deadline = time.monotonic() + timeout
        try:
            if self.init(api, os.fsencode(parsed["--tessdata-dir"]), parsed["-l"].encode()) != 0:
                return completed(1)
            for key, value in parsed["-c"]:
                if not self.set_variable(api, key.encode(), value.encode()):
                    return completed(1)
            self.set_psm(api, int(parsed["--psm"]))
            want_hocr = ["tessedit_create_hocr", "1"] in parsed["-c"]
            source = Path(source)
            pages = source.read_text(encoding="utf-8").splitlines() if source.suffix == ".txt" else [source]
            target = Path(output)
            with target.with_suffix(".tsv").open("wb") as tsv, target.with_suffix(".hocr").open("wb") as hocr:
                tsv.write(TSV_HEADER)
                if want_hocr:
                    hocr.write(b"<html><body>\n")
                for index, path in enumerate(pages):
                    with Image.open(path) as image:
                        if image.mode not in ("L", "RGB", "RGBA"):
                            image = image.convert("RGB")
                        channels = len(image.getbands())
                        pixels = image.tobytes()
                        self.set_image(api, pixels, image.width, image.height, channels, image.width * channels)
                    self.set_dpi(api, int(parsed["--dpi"]))
                    remaining = int(1000 * (deadline - time.monotonic()))
                    if remaining <= 0:
                        return completed(1)
                    self.set_deadline(monitor, remaining)
                    if self.recognize(api, monitor) != 0:
                        return completed(1)
                    tsv.write(self.read_text(self.tsv, api, index))
                    if want_hocr:
                        hocr.write(self.read_text(self.hocr, api, index))
                if want_hocr:
                    hocr.write(b"</body></html>\n")
            return completed()
        finally:
            self.delete_monitor(monitor)
            self.delete(api)


def install(executable):
    from heocr import __version__
    from heocr.ocr import tesseract

    # 0.4.16 keeps the same command, TSV and hOCR contracts and adds a public runner hook.
    if __version__ not in (PINNED_VERSION, "0.4.16"):
        raise RuntimeError("Review the iOS Tesseract transport against the updated reader")
    run = NativeTesseract(executable).run
    if __version__ == "0.4.15":
        tesseract._run = run
    else:
        tesseract.set_runner(run)
