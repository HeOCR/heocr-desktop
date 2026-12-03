#!/usr/bin/env python3
"""Make the phone-photo fixtures in tests/fixtures from garden-scan.png (invented text).

    python scripts/make_photo_fixtures.py

The page lies a little askew on a darker desk, seen slightly from one side, in uneven light, with a soft
focus, and is saved as a JPEG that names no resolution, as chat apps do. The same photo is also written on
its side and on its head, with the pixels themselves turned (no EXIF flag). Needs Pillow only.
"""

from pathlib import Path

from PIL import Image, ImageChops, ImageFilter

FIX = Path(__file__).resolve().parent.parent / "tests" / "fixtures"


def photo() -> Image.Image:
    page = Image.open(FIX / "garden-scan.png").convert("L")
    page = page.resize((1500, round(page.height * 1500 / page.width)), Image.LANCZOS)
    w, h = page.width + 260, page.height + 260
    # Where the page's corners land on the desk: tilted, and narrower at the top.
    corners = [(150, 110), (w - 120, 140), (w - 90, h - 90), (95, h - 130)]
    coefficients = _perspective(corners, [(0, 0), (page.width, 0), (page.width, page.height), (0, page.height)])
    laid = page.transform((w, h), Image.PERSPECTIVE, coefficients, Image.BICUBIC, fillcolor=0)
    sheet = Image.new("L", page.size, 255).transform((w, h), Image.PERSPECTIVE, coefficients, Image.BICUBIC, fillcolor=0)
    scene = Image.composite(laid, Image.new("L", (w, h), 95), sheet)
    light = Image.linear_gradient("L").rotate(60, Image.BICUBIC, fillcolor=128).resize((w, h)).point(lambda v: 140 + v * 110 // 255)
    scene = ImageChops.multiply(scene, light).filter(ImageFilter.GaussianBlur(0.7))
    return Image.merge("RGB", (scene, scene.point(lambda v: v * 97 // 100), scene.point(lambda v: v * 88 // 100)))


def _perspective(target, source) -> list[float]:
    """The eight coefficients that take ``target`` points (in the output) to ``source`` points (in the input)."""
    rows = []
    for (x, y), (u, v) in zip(target, source):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])
    for i in range(8):  # Gauss-Jordan
        pivot = max(range(i, 8), key=lambda r: abs(rows[r][i]))
        rows[i], rows[pivot] = rows[pivot], rows[i]
        rows[i] = [value / rows[i][i] for value in rows[i]]
        for r in range(8):
            if r != i:
                rows[r] = [a - rows[r][i] * b for a, b in zip(rows[r], rows[i])]
    return [row[8] for row in rows]


if __name__ == "__main__":
    upright = photo()
    for name, turn in (("garden-photo", None), ("garden-photo-side", Image.ROTATE_90), ("garden-photo-head", Image.ROTATE_180)):
        image = upright if turn is None else upright.transpose(turn)
        image.save(FIX / f"{name}.jpg", quality=80)
        print(name, image.size, (FIX / f"{name}.jpg").stat().st_size)
