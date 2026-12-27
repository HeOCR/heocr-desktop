"""Shares, pictures, Home and "Delete all" wait for each other: nothing is dropped, and no file is deleted in use."""

import asyncio
import threading
from pathlib import Path
from types import SimpleNamespace

import phone_app
import pytest


def phone(monkeypatch, tmp_path):
    """The app with documents that are their own address, and a reading that ends when ``finish`` is set."""
    app, module = phone_app.start(monkeypatch, tmp_path)
    device, read, finish, arrive = module.device, [], threading.Event(), threading.Event()
    arrive.set()

    def copy_to(uri, folder):
        assert arrive.wait(5)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "incoming").write_text(uri)
        return folder / "incoming", len(uri)

    def convert(path, _report, stop, **__):
        read.append(Path(path).read_text() if Path(path).name == "incoming" else Path(path).name)
        while not finish.wait(.01):
            if stop.is_set():
                raise module.engine.Cancelled
        return SimpleNamespace(doc=None, kind="unreadable", routes={}, seconds=0, format="pdf")

    monkeypatch.setattr(device, "display_name", lambda uri: f"{uri}.pdf")
    monkeypatch.setattr(device, "declared_size", lambda uri: None)
    monkeypatch.setattr(device, "copy_to", copy_to)
    monkeypatch.setattr(module.engine, "convert", convert)
    return app, module, read, finish, arrive


async def until(condition):
    async with asyncio.timeout(5):
        while not condition():
            await asyncio.sleep(.01)


def test_home_lets_the_waiting_share_be_read(monkeypatch, tmp_path):
    app, _, read, finish, _ = phone(monkeypatch, tmp_path)

    async def scene():
        first = asyncio.create_task(app.read_uri("first", shared=True))
        await until(lambda: read)
        second = asyncio.create_task(app.read_uri("second", shared=True))
        await asyncio.sleep(.05)
        app.go_home()
        await until(lambda: len(read) == 2)
        finish.set()
        await asyncio.gather(first, second)

    asyncio.run(scene())
    assert read == ["first", "second"]


def test_a_share_is_read_after_the_document_opened_while_it_arrived(monkeypatch, tmp_path):
    app, _, read, finish, arrive = phone(monkeypatch, tmp_path)
    arrive.clear()
    other = tmp_path / "sample.png"
    other.write_bytes(b"invented")

    async def scene():
        share = asyncio.create_task(app.read_uri("share", shared=True))
        await until(lambda: app.incoming)
        sample = asyncio.create_task(app.read(other, other.name, check_quality=False))
        await until(lambda: read)
        arrive.set()
        await asyncio.sleep(.1)
        finish.set()
        await asyncio.wait_for(asyncio.gather(share, sample), 5)

    asyncio.run(scene())
    assert read == ["sample.png", "share"]


def test_a_share_waits_for_the_pictures_being_joined(monkeypatch, tmp_path):
    app, module, read, finish, arrive = phone(monkeypatch, tmp_path)
    monkeypatch.setattr(module.camera, "write_pages", lambda pages, staged, output: output.write_text("pictures"))
    arrive.clear()
    finish.set()

    async def scene():
        pictures = asyncio.create_task(app.read_pictures(["one", "two"]))
        await until(lambda: app.camera_active)
        share = asyncio.create_task(app.read_uri("share", shared=True))
        await asyncio.sleep(.05)
        arrive.set()
        await asyncio.wait_for(asyncio.gather(pictures, share), 5)

    asyncio.run(scene())
    assert read == ["camera-pages.tiff", "share"]


@pytest.mark.parametrize("busy", ("incoming", "camera_active"))
def test_delete_all_leaves_a_document_that_is_arriving(monkeypatch, tmp_path, busy):
    app, *_ = phone(monkeypatch, tmp_path)
    arriving = app.paths.cache / "incoming" / "incoming"
    arriving.parent.mkdir(parents=True)
    arriving.write_text("invented")
    app.screen = "confirm-saved"
    setattr(app, busy, True)
    app.clear_saved()
    assert arriving.is_file()


def test_iphone_a_share_waits_for_a_stopped_import(monkeypatch, tmp_path):
    """After Home, the import whose reading was stopped still has a moment to go; the share must not give up on it."""
    app, module, *_ = phone(monkeypatch, tmp_path)
    monkeypatch.setattr(module, "IOS", True)
    received = []
    monkeypatch.setattr(module.device, "controller", lambda _: SimpleNamespace(presentedViewController=None), raising=False)
    monkeypatch.setattr(module.device, "receive_shared_document", received.append, raising=False)
    app.ios_importing = True

    async def scene():
        share = asyncio.create_task(app.read_ios_share())
        await asyncio.sleep(.05)
        app.ios_importing = False
        await asyncio.wait_for(share, 5)

    asyncio.run(scene())
    assert len(received) == 1


@pytest.mark.parametrize("ends, expected, left", (
    (("result", "result", "result"), ["1.pdf", "2.pdf", "3.pdf"], []),
    (("result", "problem", "result"), ["1.pdf", "2.pdf"], ["3.pdf"]),
    (("home", "result", "result"), ["1.pdf"], ["2.pdf", "3.pdf"]),
))
def test_iphone_shared_documents_are_read_one_after_another(monkeypatch, tmp_path, ends, expected, left):
    """Several documents shared before the app was opened: all in one visit, until one needs the user or Home stops it."""
    app, module, *_ = phone(monkeypatch, tmp_path)
    monkeypatch.setattr(module, "IOS", True)
    app.ios_importing = False
    waiting, seen, screens = ["1.pdf", "2.pdf", "3.pdf"], [], list(ends)
    monkeypatch.setattr(module.device, "controller", lambda _: SimpleNamespace(presentedViewController=None), raising=False)

    def receive(folder):
        if not waiting:
            return None
        inbox = tmp_path / "inbox" / waiting[0]
        inbox.mkdir(parents=True)
        (inbox / waiting[0]).write_text("invented")
        (folder / waiting[0]).write_text("invented")
        return folder / waiting[0], inbox / waiting.pop(0)

    async def read(path, name, shared=False):
        assert shared and path.read_text() == "invented"
        seen.append(name)
        app.screen = screens.pop(0)

    monkeypatch.setattr(module.device, "receive_shared_document", receive, raising=False)
    monkeypatch.setattr(app, "read", read)
    asyncio.run(app.read_ios_share())
    assert seen == expected and waiting == left and not app.ios_importing
    assert not list((tmp_path / "inbox").iterdir())
