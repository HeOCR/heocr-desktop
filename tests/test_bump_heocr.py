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
