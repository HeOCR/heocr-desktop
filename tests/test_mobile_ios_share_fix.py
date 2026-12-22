"""A shared photo the iPhone cannot decode does not hold up the documents shared after it."""

import errno
import importlib
import os
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest


@pytest.fixture
def ios(monkeypatch, tmp_path):
    """heocr_mobile.ios_device over stand-ins for Toga and the Objective-C bridge."""
    objc = MagicMock(NSObject=object, objc_method=lambda method: method)
    runtime = MagicMock(autoreleasepool=nullcontext)
    for name, module in (("toga", MagicMock()), ("rubicon", MagicMock()), ("rubicon.objc", objc),
                         ("rubicon.objc.runtime", runtime)):
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.delitem(sys.modules, "heocr_mobile.ios_device", raising=False)
    module = importlib.import_module("heocr_mobile.ios_device")
    monkeypatch.setattr(module, "NSURL", SimpleNamespace(fileURLWithPath_=lambda path: SimpleNamespace(path=path)))
    monkeypatch.setattr(module, "UIImage", SimpleNamespace(imageWithContentsOfFile_=lambda path: None))
    monkeypatch.setattr(module, "share_inbox", lambda: tmp_path / "inbox")
    yield module
    sys.modules.pop("heocr_mobile.ios_device", None)


def share(tmp_path, name, order):
    folder = tmp_path / "inbox" / str(uuid4())
    folder.mkdir(parents=True)
    (folder / name).write_bytes(b"invented")
    os.utime(folder, (order, order))
    return folder


def test_an_undecodable_photo_is_reported_once(ios, tmp_path):
    broken, good = share(tmp_path, "broken.heic", 1), share(tmp_path, "garden.pdf", 2)
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(OSError, match="decode"):
        ios.receive_shared_document(work)
    assert not broken.exists()
    document, receipt = ios.receive_shared_document(work)
    assert document.name == "garden.pdf" and receipt.parent == good


def test_a_full_phone_does_not_lose_the_document(ios, monkeypatch, tmp_path):
    folder = share(tmp_path, "garden.pdf", 1)

    def full(*_):
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(ios.shutil, "copyfile", full)
    with pytest.raises(OSError, match="space"):
        ios.receive_shared_document(tmp_path)
    assert (folder / "garden.pdf").is_file()
