"""HEIC photos from the phone's gallery are decoded by Android before the reader, which has no HEIC decoder."""

import asyncio
from pathlib import Path

import phone_app
from PIL import Image

HEIC = Path(__file__).resolve().parent / "fixtures" / "garden-photo.heic"


def phone(monkeypatch, tmp_path):
    app, module = phone_app.start(monkeypatch, tmp_path)
    device, read = module.device, []

    def copy_to(uri, folder):
        folder.mkdir(exist_ok=True)
        (folder / "incoming").write_bytes(Path(uri).read_bytes())
        return folder / "incoming", Path(uri).stat().st_size

    def decode(path):  # Android's ImageDecoder, which android/tests runs for real
        Image.new("RGB", (40, 30), "white").save(path, "JPEG")

    async def reading(path, name, *_, **__):
        with Image.open(path) as image:
            read.append((name, image.format, getattr(image, "n_frames", 1)))

    monkeypatch.setattr(device, "display_name", lambda uri: Path(uri).name)
    monkeypatch.setattr(device, "declared_size", lambda uri: Path(uri).stat().st_size)
    monkeypatch.setattr(device, "copy_to", copy_to)
    monkeypatch.setattr(device, "decode_heif", decode, raising=False)
    monkeypatch.setattr(app, "read", reading)
    return app, device, read


def test_one_heic_photo(monkeypatch, tmp_path):
    app, _, read = phone(monkeypatch, tmp_path)
    asyncio.run(app.read_uri(HEIC))
    assert read == [("garden-photo.heic", "JPEG", 1)]


def test_heic_among_several_pictures(monkeypatch, tmp_path):
    app, _, read = phone(monkeypatch, tmp_path)
    asyncio.run(app.read_pictures([HEIC, HEIC.with_name("garden-photo.jpg")]))
    assert read == [("Pictures.tiff", "TIFF", 2)]


def test_other_files_and_failed_decoding_are_left_as_they_are(monkeypatch, tmp_path):
    _, device, _ = phone(monkeypatch, tmp_path)

    def fails(path):
        raise RuntimeError("no decoder")

    monkeypatch.setattr(device, "decode_heif", fails)
    for name in ("garden.pdf", "garden-photo.jpg", "garden-photo.heic"):
        path = tmp_path / name
        path.write_bytes(HEIC.with_name(name).read_bytes())
        device.make_readable(path)
        assert path.read_bytes() == HEIC.with_name(name).read_bytes()
