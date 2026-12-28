"""Phone builds share the same engine wheel staging code."""
import hashlib
import shutil
import importlib.util
import sys
import zipfile
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("prepare_android_heocr", SCRIPTS / "prepare_android_heocr.py")
mobile = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mobile)
ORT = b"Requires-Dist: onnxruntime>=1.20\n"
ZXING = b"Requires-Dist: zxing-cpp<3,>=2.3\n"


@pytest.mark.parametrize("extra", [b"", ZXING])
def test_phone_dependencies_keep_extras_and_description(extra):
    keep = (b"Requires-Dist: numpy>=1.26\nRequires-Dist: onnxruntime-gpu>=1.20\n"
            b'Requires-Dist: zxing-cpp<3,>=2.3; extra == "test"\n\n' + ORT + ZXING)
    assert mobile.mobile_metadata(ORT + extra + keep) == keep


@pytest.mark.parametrize("metadata", [ZXING, ORT * 2, ORT + ZXING * 2, ORT + b"Requires-Dist: zxing-cpp>=3\n"])
def test_changed_native_requirements_need_review(metadata):
    with pytest.raises(ValueError, match="Review the mobile wheel recipe"):
        mobile.mobile_metadata(metadata)


def test_stage_preserves_code_and_lattice(tmp_path, monkeypatch):
    modern = b"invented modern model"
    pin = {"heocr_name": "modern", "sha256": hashlib.sha256(modern).hexdigest()}
    monkeypatch.setattr(mobile, "PINS", {"heocr_models": {"files": {"modern": pin}}})
    monkeypatch.setattr(mobile, "PHOTO_MODELS", {})
    source = tmp_path / "heocr-0.4.16-py3-none-any.whl"
    info = "heocr-0.4.16.dist-info/"
    assets = {"heocr/models_data/modern.traineddata": modern, "heocr/api.py": b"# invented",
              "heocr/models_data/numeric_lattice.json": b"{}"}
    with zipfile.ZipFile(source, "w") as original:
        for name, data in assets.items():
            original.writestr(name, data)
        original.writestr(mobile.DESKTOP_PRIORS, b"the desktop reader's priors")
        original.writestr(info + "METADATA", ORT + ZXING + b"Requires-Dist: Pillow>=10\n")
        original.writestr(info + "RECORD", b"")
    before = source.read_bytes()
    mobile.stage(tmp_path / "phone", source=source)
    assert source.read_bytes() == before
    with zipfile.ZipFile(tmp_path / "phone" / source.name) as phone:
        assert phone.read(info + "METADATA") == b"Requires-Dist: Pillow>=10\n"
        for name, data in assets.items():
            assert phone.read(name) == data
        assert b"heocr/models_data/numeric_lattice.json,sha256=" in phone.read(info + "RECORD")
        assert mobile.DESKTOP_PRIORS not in phone.namelist()
        assert b"priors" not in phone.read(info + "RECORD")


@pytest.mark.parametrize("platform", ["android", "ios"])
def test_the_phones_get_the_priors_their_reader_was_tested_with(tmp_path, monkeypatch, platform):
    source = mobile.ROOT / platform / "handwriting"
    mobile.stage_handwriting_model(tmp_path / "app", prefix=platform)
    staged = tmp_path / "app/models/handwriting"
    assert (staged / "priors.json.gz").read_bytes() == (source / "priors.json.gz").read_bytes()

    changed = tmp_path / "repo" / platform / "handwriting"
    shutil.copytree(source, changed)
    (changed / "priors.json.gz").write_bytes(b"another reader's priors")
    monkeypatch.setattr(mobile, "ROOT", tmp_path / "repo")
    with pytest.raises(ValueError, match="priors differ"):
        mobile.stage_handwriting_model(tmp_path / "other", prefix=platform)
