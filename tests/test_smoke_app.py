"""The packaged-app smoke test keeps its report and leaves no temporary folder, however the run ends."""

import importlib.util
import json
import subprocess
import tempfile
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("smoke_app", Path(__file__).resolve().parents[1] / "scripts" / "smoke_app.py")
smoke_app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke_app)


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Run the script on a stand-in for the app, and check that its temporary folder is gone afterwards."""
    root, temp, exe = tmp_path / "root", tmp_path / "temp", tmp_path / "HeOCR"
    (root / "tests" / "fixtures").mkdir(parents=True)
    (root / "tests" / "fixtures" / "page.png").write_bytes(b"page")
    temp.mkdir()
    exe.touch()
    monkeypatch.setattr(smoke_app, "ROOT", root)
    monkeypatch.setattr(tempfile, "tempdir", str(temp))

    def go(report, window=None, error=None):
        def app(argv, env, **_):
            if "HEOCR_DESKTOP_WINDOW_CHECK" in env:
                Path(env["HEOCR_DESKTOP_WINDOW_CHECK"]).write_text(json.dumps(window), "utf-8")
            else:
                fixtures = Path(env["HEOCR_DESKTOP_SMOKE"])
                assert fixtures.is_relative_to(temp) and (fixtures / "page.png").is_file()
                if report is not None:
                    (fixtures / "smoke-report.json").write_text(report, "utf-8")
                if error:
                    raise error
            return subprocess.CompletedProcess(argv, 0, "", "")

        monkeypatch.setattr(smoke_app.subprocess, "run", app)
        try:
            return smoke_app.main(str(exe))
        finally:
            assert list(temp.iterdir()) == []

    go.kept = root / "build" / "smoke-report-custom.json"
    return go


def test_a_passing_run_keeps_the_report(run):
    assert run('{"ok": true, "text": "שלום"}', window={"ok": True}) == 0
    assert json.loads(run.kept.read_text("utf-8")) == {"ok": True, "text": "שלום"}


def test_failing_runs_keep_the_report(run):
    assert run('{"ok": false}') == 1
    assert json.loads(run.kept.read_text("utf-8")) == {"ok": False}
    assert run('{"ok": true}', window={"ok": False}) == 1


def test_a_run_without_a_report_fails(run):
    assert run(None) == 1
    assert not run.kept.exists()


def test_a_broken_report_is_kept_as_it_is(run):
    with pytest.raises(json.JSONDecodeError):
        run('{"ok": tr')
    assert run.kept.read_text("utf-8") == '{"ok": tr'


def test_an_app_that_hangs_leaves_nothing_behind(run):
    with pytest.raises(subprocess.TimeoutExpired):
        run(None, error=subprocess.TimeoutExpired("HeOCR", 900))
