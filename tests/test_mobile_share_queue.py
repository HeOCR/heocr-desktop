"""A document shared to HeOCR while it is reading another one is read next, not dropped."""

import asyncio
import threading
from pathlib import Path
from types import SimpleNamespace

import phone_app


def test_a_share_during_a_reading_is_read_next(monkeypatch, tmp_path):
    app, module = phone_app.start(monkeypatch, tmp_path)
    device, read, finish = module.device, [], threading.Event()

    def copy_to(uri, folder):
        folder.mkdir(exist_ok=True)
        (folder / "incoming").write_text(uri)
        return folder / "incoming", len(uri)

    def convert(path, *_, **__):
        read.append(Path(path).read_text())
        finish.wait(5)
        return SimpleNamespace(doc=None, kind="unreadable", routes={}, seconds=0, format="pdf")

    monkeypatch.setattr(device, "display_name", lambda uri: f"{uri}.pdf")
    monkeypatch.setattr(device, "declared_size", lambda uri: None)
    monkeypatch.setattr(device, "copy_to", copy_to)
    monkeypatch.setattr(module.engine, "convert", convert)

    async def share_two():
        first = asyncio.create_task(app.read_uri("first", shared=True))
        while not read:
            await asyncio.sleep(.01)
        second = asyncio.create_task(app.read_uri("second", shared=True))
        await asyncio.sleep(.05)
        assert read == ["first"]
        finish.set()
        await asyncio.wait_for(asyncio.gather(first, second), 5)

    asyncio.run(share_two())
    assert read == ["first", "second"]
