"""On-demand page previews in the coordinate frame recorded by HeOCR."""

from __future__ import annotations

import io
import math
from base64 import b64encode
from contextlib import closing

MAX_EDGE = 1600


def pages_for(doc):
    """Only paged formats whose original can be displayed in this view."""
    from heocr.api import IMAGE_FORMATS

    return doc.pages if getattr(doc, "format", None) in ("pdf", *IMAGE_FORMATS) else []


def box_on_page(box, page):
    if not box or len(box) != 4 or not page or page.width <= 0 or page.height <= 0:
        return None
    if not all(math.isfinite(value) for value in (*box, page.width, page.height)):
        return None
    x0, y0, x1, y1 = box
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(page.width, x1), min(page.height, y1)
    if x1 <= x0 or y1 <= y0:
        return None
    return tuple(round(100 * value / limit, 4) for value, limit in
                 zip((x0, y0, x1 - x0, y1 - y0), (page.width, page.height, page.width, page.height)))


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


def reason_key(reason):
    # Detail can contain source text or diagnostics. Share only the reason code.
    if reason.startswith(("table_cell_", "table_row_", "table_figure_")):
        return "check_cell"
    if reason in ("number_possibly_missed", "digit_boxes_unsure"):
        return "check_number"
    if reason.startswith("image_region_"):
        return "check_picture"
    return "check_missing"


def locations(doc):
    """One human page number per group, distinct from its position in the page list."""
    if not getattr(doc, "unread", None):
        return []
    pages = pages_for(doc)
    positions = {page.index: i for i, page in enumerate(pages)}
    groups = {}
    for part in doc.unread:
        index = part.page
        position = positions.get(index)
        page = pages[position] if position is not None else None
        group = groups.setdefault(index, {
            "page": index + 1 if index is not None else None,
            "position": position, "parts": [],
        })
        group["parts"].append({
            "reason": part.reason, "key": reason_key(part.reason),
            "box": box_on_page(part.bbox, page),
        })
    return list(groups.values())
