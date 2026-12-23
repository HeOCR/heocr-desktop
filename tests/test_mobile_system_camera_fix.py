"""The system camera's own file is read, so its EXIF rotation holds, and no second copy of the photo stays behind."""

import asyncio
from types import SimpleNamespace

import phone_app
from PIL import Image, ImageOps


def test_a_photo_stored_sideways_is_read_upright(monkeypatch, tmp_path):
    app, module = phone_app.start(monkeypatch, tmp_path)
    shared, read = app.paths.cache / "shared", []

    def shoot(path):
        """A camera app: the sensor's pixels lie sideways and EXIF says how to turn them."""
        exif = Image.Exif()
        exif[274], exif[271] = 6, "Invented"
        Image.new("RGB", (60, 40), "white").save(path, "JPEG", exif=exif)

    class TogaCamera:
        """Toga's camera on Android decodes the file with BitmapFactory, which ignores EXIF, and saves the pixels."""

        async def take_photo(self):
            shared.mkdir(exist_ok=True)
            shoot(shared / "camera1.jpg")
            pixels = Image.open(shared / "camera1.jpg")
            return SimpleNamespace(save=lambda path: Image.frombytes("RGB", pixels.size, pixels.tobytes()).save(path))

    def start_activity(path, on_complete):
        shoot(path)
        on_complete(module.camera.RESULT_OK, None)

    async def reading(path, name, **_):
        with Image.open(path) as photo:
            read.append((name, ImageOps.exif_transpose(photo).size, photo.getexif().get(271)))

    app.camera = TogaCamera()
    app._impl.start_activity = start_activity
    monkeypatch.setattr(module.device, "_jclass", lambda _: ZeroDivisionError)
    monkeypatch.setattr(module.device, "capture_photo_intent", lambda path: path, raising=False)
    monkeypatch.setattr(app, "read", reading)
    asyncio.run(app.take_system_photo())
    assert read == [("photo.jpg", (40, 60), "Invented")]
    assert not list(shared.iterdir())


def test_a_cancelled_photo_leaves_nothing(monkeypatch, tmp_path):
    app, module = phone_app.start(monkeypatch, tmp_path)
    app._impl.start_activity = lambda path, on_complete: on_complete(0, None)
    monkeypatch.setattr(module.device, "_jclass", lambda _: ZeroDivisionError)
    monkeypatch.setattr(module.device, "capture_photo_intent", lambda path: path)
    asyncio.run(app.take_system_photo())
    assert app.screen == "home" and not list((app.paths.cache / "shared").iterdir())
