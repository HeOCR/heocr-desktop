"""Keep Hebrew and Latin glyphs in PDFs that rely on a Helvetica substitute."""

import ctypes
import struct
from pathlib import Path

ARIMO = Path(__file__).resolve().parent / "resources" / "pdf-fonts" / "Arimo-Regular.ttf"


def _copy_to_pdfium(data: bytes, buffer, size: int) -> int:
    if buffer and size >= len(data):
        ctypes.memmove(buffer, data, len(data))
    return len(data)


def configure() -> None:
    from pypdfium2 import PdfSysfontBase, PdfiumError
    from pypdfium2.raw import FXFONT_ANSI_CHARSET

    if PdfSysfontBase.SINGLETON is not None or not ARIMO.is_file():
        return

    data = ARIMO.read_bytes()
    # PDFium can ask for the full font (table zero) or for a single sfnt table.
    (count,) = struct.unpack_from(">H", data, 4)
    tables = {0: data}
    for tag, _, offset, length in struct.iter_unpack(">IIII", data[12:12 + 16 * count]):
        tables[tag] = data[offset:offset + length]

    class AndroidFonts(PdfSysfontBase):
        def __init__(self):
            super().__init__()
            self._font_handle = ctypes.c_byte()

        def MapFont(self, info, weight, italic, charset, pitch_family, face, exact):
            # Includes the fallback PDFium asks for when an Arial CID font is absent.
            name = ctypes.cast(face, ctypes.c_char_p).value if face else None
            if name == b"Helvetica" and charset == FXFONT_ANSI_CHARSET:
                return ctypes.addressof(self._font_handle)
            return super().MapFont(info, weight, italic, charset, pitch_family, face, exact)

        def GetFontData(self, info, font, table, buffer, size):
            if font == ctypes.addressof(self._font_handle):
                return _copy_to_pdfium(tables.get(table, b""), buffer, size)
            return super().GetFontData(info, font, table, buffer, size)

        def GetFaceName(self, info, font, buffer, size):
            if font == ctypes.addressof(self._font_handle):
                return _copy_to_pdfium(b"Arimo\0", buffer, size)
            return super().GetFaceName(info, font, buffer, size)

        def GetFontCharset(self, info, font):
            if font == ctypes.addressof(self._font_handle):
                return FXFONT_ANSI_CHARSET
            return super().GetFontCharset(info, font)

        def DeleteFont(self, info, font):
            if font != ctypes.addressof(self._font_handle):
                super().DeleteFont(info, font)

    try:
        AndroidFonts().setup()
    except PdfiumError:
        # PDFium's default font mapper is still available when a platform lacks a wrapper.
        return
