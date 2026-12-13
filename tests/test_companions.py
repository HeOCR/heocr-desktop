"""Exercise wheels with exact companion dependencies and the standalone 0.4.15 layout. The app recipes read heocr's wheel with the companions' files put back (assemble_resources.with_companions),
and the model menu finds the four Tesseract models in a companion package too."""

import base64
import csv
import hashlib
import importlib.util
import io
import sys
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
spec = importlib.util.spec_from_file_location("assemble_resources", ROOT / "scripts" / "assemble_resources.py")
assemble = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assemble)

NOTICE = b"an invented notice"
WEIGHTS = b"invented weights"


def heocr_wheel(folder: Path, requires: list[str]) -> Path:
    path = folder / "heocr-9.9.9-py3-none-any.whl"
    metadata = "Metadata-Version: 2.4\nName: heocr\nVersion: 9.9.9\nRequires-Dist: numpy>=1.26\n"
    metadata += "".join(f"Requires-Dist: {r}\n" for r in requires) + "\nA description.\n"
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr("heocr/__init__.py", "")
        wheel.writestr("heocr/models_data/NOTICE.heocr_test", NOTICE)
        wheel.writestr("heocr-9.9.9.dist-info/METADATA", metadata)
        wheel.writestr("heocr-9.9.9.dist-info/RECORD", "")
    return path


def companion_wheel(folder: Path, notice: bytes = NOTICE) -> Path:
    path = folder / "heocr_models_test-1.0.0-py3-none-any.whl"
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr("heocr_models_test/__init__.py", '__version__ = "1.0.0"\n')
        wheel.writestr("heocr_models_test/heocr_test.traineddata", WEIGHTS)
        wheel.writestr("heocr_models_test/NOTICE.heocr_test", notice)
        wheel.writestr("heocr_models_test/manifest.json", b"{}")
        wheel.writestr("heocr_models_test-1.0.0.dist-info/METADATA", "Name: heocr-models-test\n")
    return path


@pytest.fixture
def staged(tmp_path, monkeypatch):
    monkeypatch.setattr(assemble, "CACHE", tmp_path / "cache")
    monkeypatch.setitem(assemble.PINS, "heocr_companions", {"heocr-models-test": {"version": "1.0.0", "url": "https://example.invalid/w", "sha256": "0" * 64}})
    companion = companion_wheel(tmp_path)
    monkeypatch.setattr(assemble, "model", lambda name, pin: companion)
    return tmp_path


def test_a_wheel_without_companions_is_read_as_it_is(tmp_path):
    wheel = heocr_wheel(tmp_path, [])
    assert assemble.with_companions(wheel) == wheel


def test_the_companions_files_go_back_into_models_data_and_their_requirements_go(staged):
    merged = assemble.with_companions(heocr_wheel(staged, ["heocr-models-test==1.0.0"]))
    with zipfile.ZipFile(merged) as wheel:
        names = set(wheel.namelist())
        assert wheel.read("heocr/models_data/heocr_test.traineddata") == WEIGHTS
        assert "heocr/models_data/manifest.heocr_models_test.json" in names
        assert not any(name.startswith("heocr_models_test/") for name in names)
        metadata = wheel.read("heocr-9.9.9.dist-info/METADATA").decode()
        assert "heocr-models-test" not in metadata and "Requires-Dist: numpy>=1.26" in metadata
        rows = list(csv.reader(io.StringIO(wheel.read("heocr-9.9.9.dist-info/RECORD").decode())))
        for name, digest, size in rows:
            if name.endswith("RECORD"):
                continue
            body = wheel.read(name)
            assert digest == "sha256=" + base64.urlsafe_b64encode(hashlib.sha256(body).digest()).rstrip(b"=").decode()
            assert int(size) == len(body)
        assert {row[0] for row in rows} == names
    assert merged.name == "heocr-9.9.9-py3-none-any.whl"  # the recipes take the dist-info name from it


def test_a_companion_version_the_pins_do_not_name_stops_the_build(staged):
    with pytest.raises(SystemExit, match="heocr requires heocr-models-test==2.0.0"):
        assemble.with_companions(heocr_wheel(staged, ["heocr-models-test==2.0.0"]))


def test_a_companion_notice_unlike_heocrs_stops_the_build(staged, monkeypatch):
    other = staged / "other"
    other.mkdir()
    monkeypatch.setattr(assemble, "model", lambda name, pin: companion_wheel(other, notice=b"another notice"))
    with pytest.raises(SystemExit, match="differs from heocr's own copy"):
        assemble.with_companions(heocr_wheel(staged, ["heocr-models-test==1.0.0"]))


def test_the_menu_finds_the_four_models_in_heocrs_companions(tmp_path, monkeypatch):
    import heocr.models

    from heocr_desktop import models

    monkeypatch.setattr(models, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(heocr.models, "bundled_dir", lambda: tmp_path / "heocr-package")
    companion = tmp_path / "companion"
    companion.mkdir()
    (companion / "heocr_pointed.traineddata").write_bytes(WEIGHTS)
    monkeypatch.setitem(heocr.models.MODELS, "heocr_pointed", SimpleNamespace(package="heocr_models_pointed"))
    monkeypatch.setattr(heocr.models, "companion_dir", lambda package: companion if package == "heocr_models_pointed" else None,
                        raising=False)
    assert models._shipped("heocr_pointed")
    monkeypatch.setattr(heocr.models, "companion_dir", lambda package: None, raising=False)
    assert not models._shipped("heocr_pointed")
