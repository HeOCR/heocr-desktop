import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("bump_heocr", Path(__file__).resolve().parents[1] / "scripts" / "bump_heocr.py")
bump = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bump)


def test_windows_and_android_versions_order_heocr_releases():
    assert bump.version_triple("0.4.8.4") == "0.4.804"
    assert bump.version_triple("0.4.9") == "0.4.900"
    assert bump.version_code("0.4.8.4") == "40804"
    assert bump.version_code("0.4.9") == "40900"
    order = ["0.4.6", "0.4.8.3", "0.4.8.4", "0.4.9", "0.4.9.1", "0.5.0"]
    triples = [tuple(map(int, bump.version_triple(v).split("."))) for v in order]
    assert triples == sorted(triples)
    codes = [int(bump.version_code(v)) for v in order]
    assert codes == sorted(codes)


def test_explicitly_excluded_reader_still_requires_review_when_bundled():
    from types import SimpleNamespace

    import pytest

    name = "heocr_lines_pointed"
    pins = {"heocr_line_readers": {}, "heocr_line_readers_not_shipped": {name: "download only"}}
    table = {name: SimpleNamespace(bundled=False)}
    assert bump.pin_new_readers(pins, table, set(), "9.9.9") == []
    table[name].bundled = True
    with pytest.raises(SystemExit, match="which the apps leave out"):
        bump.pin_new_readers(pins, table, set(), "9.9.9")
    assert not pins["heocr_line_readers"]


def test_new_reader_needs_both_attributions():
    from types import SimpleNamespace

    import pytest

    name = "heocr_lines_new"
    pins = {"heocr_line_readers": {}}
    reader = SimpleNamespace(bundled=True, hf_revision="rev", url="url", sha256="a" * 64, size=123, licence="Apache-2.0")
    files = {f"heocr/models_data/LICENSE.{name}"}
    with pytest.raises(SystemExit, match="does not pin"):
        bump.pin_new_readers(pins, {name: reader}, files, "9.9.9")
    files.add(f"heocr/models_data/NOTICE.{name}")
    assert bump.pin_new_readers(pins, {name: reader}, files, "9.9.9") == [name]
    assert pins["heocr_line_readers"][name]["sha256"] == reader.sha256
