"""Several picked pictures become one upright multi-page document."""

from PIL import Image

from heocr_mobile import camera


def test_pictures_keep_order_stand_upright_and_go_on_white(tmp_path):
    sideways = Image.new("RGB", (60, 40), "black")
    exif = sideways.getexif()
    exif[274] = 6  # stored sideways: turn a quarter to show
    sideways.save(tmp_path / "a.jpg", exif=exif)
    Image.new("RGBA", (30, 20), (0, 0, 0, 0)).save(tmp_path / "b.png")
    output = tmp_path / "Pictures.tiff"
    camera.write_pages([tmp_path / "a.jpg", tmp_path / "b.png"], tmp_path / "staged.tiff", output)
    with Image.open(output) as document:
        assert (document.n_frames, document.size) == (2, (40, 60))
        document.seek(1)
        assert (document.size, document.mode, document.getpixel((0, 0))) == ((30, 20), "RGB", (255, 255, 255))


def test_pictures_keep_the_resolution_they_name(tmp_path):
    # heocr enlarges a page of low declared resolution before reading it, and guesses only when none is named.
    Image.new("L", (60, 80), "white").save(tmp_path / "low.png", dpi=(72, 72))
    Image.new("L", (60, 80), "white").save(tmp_path / "none.png")
    output = tmp_path / "Pictures.tiff"
    camera.write_pages([tmp_path / "low.png", tmp_path / "none.png"], tmp_path / "staged.tiff", output)
    with Image.open(output) as document:
        assert round(document.info["dpi"][0]) == 72
        document.seek(1)
        assert document.info["dpi"][0] == 1  # Pillow's word for none; heocr takes under 50 as not named


def test_every_page_of_a_picked_tiff_is_kept(tmp_path):
    pages = [Image.new("L", (20 + n, 20), "white") for n in range(3)]
    pages[0].save(tmp_path / "scan.tiff", save_all=True, append_images=pages[1:])
    Image.new("L", (40, 20), "white").save(tmp_path / "last.png")
    output = tmp_path / "Pictures.tiff"
    camera.write_pages([tmp_path / "scan.tiff", tmp_path / "last.png"], tmp_path / "staged.tiff", output)
    with Image.open(output) as document:
        widths = []
        for index in range(document.n_frames):
            document.seek(index)
            widths.append(document.width)
    assert widths == [20, 21, 22, 40]
