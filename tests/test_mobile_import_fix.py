"""A document is copied in away from the UI thread: its provider may be downloading it."""

import asyncio
import threading

import phone_app


def test_the_app_answers_while_a_document_is_copied_in(monkeypatch, tmp_path):
    app, module = phone_app.start(monkeypatch, tmp_path)
    device, threads, downloaded, read = module.device, [], threading.Event(), []

    def slow(value):
        def call(*_):
            threads.append(threading.current_thread())
            return value
        return call

    def copy_to(uri, folder):
        threads.append(threading.current_thread())
        assert downloaded.wait(2), "the UI thread was blocked by the download"
        folder.mkdir()
        (folder / "incoming").write_bytes(b"invented")
        return folder / "incoming", 8

    async def reading(path, name, copied, declared, **_):
        read.append((name, copied, declared))

    monkeypatch.setattr(device, "display_name", slow("garden.pdf"))
    monkeypatch.setattr(device, "declared_size", slow(8))
    monkeypatch.setattr(device, "copy_to", copy_to)
    monkeypatch.setattr(app, "read", reading)

    async def open_two():
        first = asyncio.create_task(app.read_uri("content://cloud/1"))
        await asyncio.sleep(.1)
        await app.read_uri("content://cloud/2")  # a second tap during the download starts nothing
        downloaded.set()
        await first

    asyncio.run(open_two())
    assert read == [("garden.pdf", 8, 8)] and app.screen == "home"
    assert threading.main_thread() not in threads
