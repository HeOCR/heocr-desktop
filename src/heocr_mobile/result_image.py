"""On-demand page previews in the coordinate frame recorded by HeOCR."""

from __future__ import annotations

import io
import math
from base64 import b64encode
from contextlib import closing
from dataclasses import dataclass

MAX_EDGE = 1600


def pages_for(doc):
    """Only paged formats whose original can be displayed in this view."""
    from heocr.api import IMAGE_FORMATS

    return doc.pages if getattr(doc, "format", None) in ("pdf", *IMAGE_FORMATS) else []


def box_on_page(box, page):
    if not box or not page or page.width <= 0 or page.height <= 0:
        return None
    if not all(math.isfinite(value) for value in box):
        return None
    x0, y0, x1, y1 = box
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(page.width, x1), min(page.height, y1)
    if x1 <= x0 or y1 <= y0:
        return None
    return tuple(round(100 * value / limit, 4) for value, limit in
                 zip((x0, y0, x1 - x0, y1 - y0), (page.width, page.height, page.width, page.height)))


@dataclass(frozen=True)
class ImageLine:
    text: str
    box: tuple | None


def lines_on_page(doc, page):
    for block in doc.blocks:
        if block.page != page.index:
            continue
        if block.kind == "table":
            for row in block.cells or ():
                for cell in row:
                    if cell.text.strip():
                        yield ImageLine(cell.text, box_on_page(cell.bbox, page))
        elif block.lines:
            for line in block.lines:
                if line.text.strip():
                    yield ImageLine(line.text, box_on_page(line.bbox, page))
        elif block.text.strip():
            yield ImageLine(block.text, box_on_page(block.bbox, page))


def nearest_line(lines, box):
    if box is None:
        return 0
    x, y, w, h = box
    return min(
        (index for index, line in enumerate(lines) if line.box is not None),
        key=lambda index: sum((left + size / 2 - center) ** 2 for left, size, center in
                              zip(lines[index].box[:2], lines[index].box[2:], (x + w / 2, y + h / 2))),
        default=0,
    )


def raster(path, page, format):
    from PIL import Image
    from heocr.images import _oriented

    if format == "pdf":
        import pypdfium2 as pdfium

        # Use the same reading frame as HeOCR, including PDFs whose visible text is sideways.
        with closing(pdfium.PdfDocument(path)) as document, closing(document[page.index]) as pdf_page:
            rotation = (360 - pdf_page.get_rotation()) % 360 if "text_sideways_on_screen" in page.flags else 0
            edge = max(pdf_page.get_size())
            if edge <= 0:
                raise ValueError("empty page geometry")
            with closing(pdf_page.render(scale=MAX_EDGE / edge, rotation=rotation)) as bitmap:
                return bitmap.to_pil().convert("RGB")
    with Image.open(path) as source:
        source.seek(page.index)
        image = _oriented(source)
        image.thumbnail((MAX_EDGE, MAX_EDGE))
        return image.convert("RGB")


def image_uri(image):
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=88)
    return "data:image/jpeg;base64," + b64encode(buffer.getvalue()).decode("ascii")


def crop(image, box):
    """Return a padded crop and the box translated into its coordinate frame."""
    x, y, w, h = box
    x, w = [value * image.width / 100 for value in (x, w)]
    y, h = [value * image.height / 100 for value in (y, h)]
    pad_x, pad_y = max(12, round(w / 4)), max(12, round(h))
    left, top = max(0, math.floor(x) - pad_x), max(0, math.floor(y) - pad_y)
    right = min(image.width, math.ceil(x + w) + pad_x)
    bottom = min(image.height, math.ceil(y + h) + pad_y)
    bounds = (left, top, right, bottom)
    translated = ((x - left) * 100 / (right - left), (y - top) * 100 / (bottom - top),
                  w * 100 / (right - left), h * 100 / (bottom - top))
    return image.crop(bounds), translated
