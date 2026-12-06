"""Conservative, offline preflight for obviously dark or blurred single images."""

from __future__ import annotations

import io
from base64 import b64encode
from dataclasses import dataclass

from PIL import Image, ImageFilter, ImageOps, ImageStat

CHECK_EDGE = 640
DARK_MEDIAN = 65
DARK_HIGHLIGHT = 100
MIN_CONTRAST = 24
BLUR_VARIANCE = 12


@dataclass(frozen=True)
class Warning:
    kind: str
    thumbnail: str


def percentile(histogram, share):
    target = sum(histogram) * share
    running = 0
    for value, count in enumerate(histogram):
        running += count
        if running >= target:
            return value
    return 255


def grey_preview(path):
    """Load the same first frame a phone user sees, preserving image orientation."""
    with Image.open(path) as source:
        if source.format not in {"JPEG", "PNG", "WEBP", "TIFF", "GIF", "BMP", "JPEG2000", "MPO"}:
            return None
        if source.format == "TIFF" and source.n_frames > 1:
            return None
        # JPEG can downsample while decoding; the thumbnail bounds the assessment for all formats.
        source.draft("RGB", (CHECK_EDGE, CHECK_EDGE))
        with ImageOps.exif_transpose(source) as oriented:
            oriented.thumbnail((CHECK_EDGE, CHECK_EDGE), Image.Resampling.LANCZOS)
            if "A" in oriented.getbands() or "transparency" in oriented.info:
                with oriented.convert("RGBA") as rgba:
                    with Image.new("RGBA", rgba.size, "white") as backing:
                        backing.alpha_composite(rgba)
                        return backing.convert("L")
            return oriented.convert("L")


def thumbnail(image):
    output = io.BytesIO()
    image.save(output, format="JPEG", quality=82)
    return "data:image/jpeg;base64," + b64encode(output.getvalue()).decode("ascii")


def assess(path):
    try:
        image = grey_preview(path)
    except (OSError, ValueError, Image.DecompressionBombError):
        # The reader owns corrupt and unsupported input errors.
        return None
    if image is None:
        return None
    with image:
        if min(image.size) < 32:
            return None
        histogram = image.histogram()
        if percentile(histogram, .50) < DARK_MEDIAN and percentile(histogram, .95) < DARK_HIGHLIGHT:
            return Warning("dark", thumbnail(image))
        # A blank page belongs to the no-text flow. Only score edges when the image has contrast.
        if percentile(histogram, .95) - percentile(histogram, .05) < MIN_CONTRAST:
            return None
        laplacian = ImageFilter.Kernel((3, 3), (0, 1, 0, 1, -4, 1, 0, 1, 0), scale=1, offset=128)
        with image.filter(laplacian) as filtered:
            with filtered.crop((2, 2, image.width - 2, image.height - 2)) as centre:
                if ImageStat.Stat(centre).var[0] < BLUR_VARIANCE:
                    return Warning("blurred", thumbnail(image))
    return None


def preview(path):
    try:
        image = grey_preview(path)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    if image is not None:
        with image:
            return thumbnail(image)
    return None
