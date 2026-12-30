"""An invented selection, with a failed copy and a stopped reading."""

import gc
import threading
import weakref
from pathlib import Path
from types import SimpleNamespace

from heocr_desktop import app, batch, engine

FIX = Path(__file__).parent / "fixtures"


def run(paths, destination, kinds, **kwargs):
    return batch.convert_folder(
        destination, lambda *a: None, lambda p: None, threading.Event(),
        paths=paths, destination=destination, kinds=kinds, **kwargs,
    )


def test_files_and_folder_share_one_queue_and_destination(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    garden = source / "garden.pdf"
    garden.write_bytes((FIX / garden.name).read_bytes())
    other = tmp_path / "garden.pdf"
    other.write_bytes(garden.read_bytes())
    (source / "broken.pdf").write_bytes(b"%PDF-1.7\nbroken")
    (source / ".hidden.docx").touch()
    (source / "nested").mkdir()
    (source / "nested" / "skip.txt").touch()
    destination = tmp_path / "copies"
    destination.mkdir()
    existing = destination / "HeOCR"
    existing.mkdir()
    (existing / "garden.txt").write_bytes(b"keep")
    queued, finished = [], []
    result = run((source, garden, other), destination, ("txt", "json"), queued=queued.append,
                 completed=lambda n, item: finished.append((n, item["kind"])))
    assert queued == [["broken.pdf", "garden.pdf", "garden.pdf"]]
    assert finished == [(1, "unreadable"), (2, "ok"), (3, "ok")]
    assert result.directory == destination / "HeOCR (2)"
    assert result.items[-1]["outputs"] == ["garden (2).txt", "garden (2).json"]
    assert (existing / "garden.txt").read_bytes() == b"keep"
    assert (result.directory / "garden.txt").read_bytes() == (result.directory / "garden (2).txt").read_bytes()


def test_partial_failure_keeps_other_copies_and_releases_every_reading(tmp_path, monkeypatch):
    paths = [tmp_path / f"garden-{n}.docx" for n in range(5)]
    refs = []
    convert = engine.convert

    def read(*args, **kwargs):
        gc.collect()
        assert not any(ref() is not None for ref in refs)
        reading = convert(FIX / "garden.docx")
        refs.append(weakref.ref(reading.doc))
        return reading

    monkeypatch.setattr(engine, "convert", read)
    write = batch._write_new_file

    def deny_one(path, data):
        if path.name == "garden-0.txt":
            raise PermissionError
        write(path, data)

    monkeypatch.setattr(batch, "_write_new_file", deny_one)
    result = run(paths, tmp_path, ("txt", "md"))
    assert result.items[0]["errors"] == {"txt": "batch_write_error"}
    assert result.items[0]["outputs"] == ["garden-0.md"]
    assert result.items[-1]["outputs"] == ["garden-4.txt", "garden-4.md"]
    assert "garden-0.docx" in result.report.read_text("utf-8-sig")
    assert len(refs) == len(paths)


def test_cancel_during_a_copy_preserves_the_completed_format(tmp_path, monkeypatch):
    cancel = threading.Event()
    write = batch._write_new_file

    def stop(path, data):
        write(path, data)
        cancel.set()

    monkeypatch.setattr(batch, "_write_new_file", stop)
    result = batch.convert_folder(tmp_path, lambda *a: None, lambda p: None, cancel,
                                  paths=(FIX / "garden.pdf",), kinds=("txt", "docx"))
    assert result.cancelled and result.items[0]["errors"] == {"docx": "batch_stopped"}
    assert (result.directory / "garden.txt").is_file()
    assert not (result.directory / "garden.docx").exists()


def test_multiple_picker_and_folder_drop_wait_for_an_output_choice(tmp_path, monkeypatch):
    api = app.Api()
    events = []
    monkeypatch.setattr(api, "_push", lambda event, data: events.append((event, data)))
    paths = [str(FIX / "garden.pdf"), str(FIX / "garden.docx")]

    def dialog(*args, **kw):
        assert kw["allow_multiple"]
        return paths

    api._window = SimpleNamespace(create_file_dialog=dialog)
    api.open_file()
    assert events[-1][0] == "heocr.configureBatch" and events[-1][1]["count"] == 2
    assert not api.start_folder(["txt"])
    api.discard_batch()
    api._choose([str(tmp_path)])
    assert events[-1] == ("heocr.configureBatch", {"name": tmp_path.name, "count": 1})
    api._destination = tmp_path
    assert not api.start_folder([]) and not api.start_folder(["../unknown"])
    assert not list(tmp_path.iterdir())


def test_protected_file_has_a_specific_reason_and_does_not_stop_the_queue(tmp_path, monkeypatch):
    protected = engine.Result(seconds=0, kind="unreadable", doc=SimpleNamespace(unread=[SimpleNamespace(reason="pdf_encrypted")]))
    good = engine.convert(FIX / "garden.pdf")
    results = iter([protected, good])
    monkeypatch.setattr(engine, "convert", lambda *a, **kw: next(results))
    result = run((tmp_path / "locked.pdf", FIX / "garden.pdf"), tmp_path, ("txt",))
    assert [item["kind"] for item in result.items] == ["batch_password", "ok"]
    assert "password" in result.report.read_text("utf-8-sig")


def test_report_name_cannot_be_taken_by_a_text_copy(tmp_path):
    source = tmp_path / "batch-report.docx"
    source.write_bytes((FIX / "garden.docx").read_bytes())
    result = run((source,), tmp_path, ("txt",))
    assert result.items[0]["output"] == "batch-report (2).txt"
    assert result.report.name == batch.REPORT_NAME
    assert "Files read: 1 of 1" in result.report.read_text("utf-8-sig")
