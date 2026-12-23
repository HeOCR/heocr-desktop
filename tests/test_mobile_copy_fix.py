"""Copy all: text too long for Android's clipboard goes to the share sheet as a .txt file."""

from types import SimpleNamespace

import phone_app
import pytest


@pytest.mark.parametrize(("letters", "goes_to"), ((1_000, "clipboard"), (600_000, "share")))
def test_copy_all(monkeypatch, tmp_path, letters, goes_to):
    app, module = phone_app.start(monkeypatch, tmp_path)
    device, went = module.device, []

    def copy_text(text):
        if len(text) * 2 > 1_000_000:  # one Android transaction: about a megabyte, two bytes a letter
            raise RuntimeError("TransactionTooLargeException")
        went.append("clipboard")

    monkeypatch.setattr(device, "copy_text", copy_text)
    monkeypatch.setattr(device, "api_level", lambda: 34)
    monkeypatch.setattr(app, "share_txt", lambda: went.append("share"))
    app.doc = SimpleNamespace(text="א" * letters)
    app.copy()
    assert went == [goes_to]
