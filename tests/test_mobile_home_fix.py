"""Leaving a reading for Home stops it, whichever control led there."""

import asyncio

import phone_app
import pytest


@pytest.mark.parametrize("leave", ("heocr:home", "heocr:cancel", "settings then Back"))
def test_leaving_a_reading_stops_it(monkeypatch, tmp_path, leave):
    app, module = phone_app.start(monkeypatch, tmp_path)
    monkeypatch.setattr(app, "show_settings", lambda: app.show("", "settings"))
    document, running = tmp_path / "garden.pdf", []
    document.write_bytes(b"invented")

    def convert(path, report, stop, **_):
        running.append(stop)
        if stop.wait(2):
            raise module.engine.Cancelled
        raise AssertionError("the reading went on after the user left it")

    monkeypatch.setattr(module.engine, "convert", convert)

    async def read_and_leave():
        reading = asyncio.create_task(app.read(document, document.name))
        while not running:
            await asyncio.sleep(.01)
        if leave.startswith("heocr:"):
            app.navigate(None, leave)
        else:
            app.navigate(None, "heocr:settings")
            assert not running[0].is_set()
            app.on_back()
        assert app.screen == "home" and running[0].is_set()
        await asyncio.wait_for(reading, 5)

    asyncio.run(read_and_leave())
