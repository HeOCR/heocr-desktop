"""Comparison of a phone reading with the original page and individual lines."""

from __future__ import annotations

import math
from dataclasses import dataclass

from heocr_desktop.result_image import MAX_EDGE, box_on_page, image_uri, locations, pages_for, raster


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
