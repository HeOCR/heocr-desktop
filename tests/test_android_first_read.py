"""Opening Android's first document without holding the Home screen for reader imports."""

import pytest

from heocr_desktop import i18n
from heocr_mobile import device, screens


def test_first_read_status_is_cancellable_and_translated():
    for lang in ("he", "en"):
        t = screens.strings(lang)
        d = i18n.STRINGS[lang]
        for shared in (False, True):
            args = t, d, lang, "notice.png", 300, shared
            initial = screens.reading(*args, preparing=True)
            assert f'role="status">{t["preparing"]}<' in initial
            assert 'href="heocr:cancel"' in initial
            assert t["preparing"] not in screens.reading(*args)


def test_registration_retries_a_failure_then_runs_only_once(monkeypatch):
    attempts = []

    def prepare():
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("interrupted")

    monkeypatch.setattr(device, "prepare", prepare)
    monkeypatch.setattr(device, "_readers_ready", False)
    with pytest.raises(RuntimeError):
        device.prepare_readers()
    assert not device.readers_ready()
    device.prepare_readers()
    assert device.readers_ready()
    device.prepare_readers()
    assert len(attempts) == 2


def test_handwriting_available_before_first_read_only_with_its_files(monkeypatch, tmp_path):
    monkeypatch.setattr(device, "RESOURCES", tmp_path)
    monkeypatch.setattr(device, "native_library_dir", lambda: tmp_path)
    monkeypatch.setattr(device.engine, "mobile_handwriting_available", lambda: False)
    monkeypatch.setattr(device, "_readers_ready", False)
    folder = tmp_path / "models" / "handwriting"
    folder.mkdir(parents=True)
    for filename in ("reader.ort", "pins.json", "priors.json.gz"):
        (folder / filename).touch()
    (tmp_path / "libonnxruntime.so").touch()
    assert not device.handwriting_available()
    (tmp_path / "libheocr_handwriting.so").touch()
    assert device.handwriting_available()
    monkeypatch.setattr(device, "_readers_ready", True)
    assert not device.handwriting_available()
