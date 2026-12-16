"""Offline checks for the optional Android timing harness."""
import hashlib
import json
from pathlib import Path
import struct
import sys

from PIL import Image
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
try:
    import benchmark_android_handwriting as bench
finally:
    sys.path.pop(0)


def test_quantiles_cover_all_passes():
    result = bench.summary("4 9\n8 1\n4 3\n8 6", [4, 8], 2)
    assert result == {"samples": 4, "width_range": [4, 8], "p50_ms": 3, "p95_ms": 9}


@pytest.mark.parametrize("raw", ["", "4 10", "8 1\n4 2", "4 nan\n8 1", "4 1\n8 -1"])
def test_bad_timings_are_not_reported(raw):
    with pytest.raises(ValueError):
        bench.summary(raw, [4, 8], 1)


def test_fixture_framing_and_train_guard(tmp_path):
    path = tmp_path / "line.png"
    Image.new("L", (128, 64), 255).save(path)
    row = {"image": path.name, "split": "TRAIN", "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
    manifest = tmp_path / "manifest.json"
    target = tmp_path / "views.bin"

    def run():
        manifest.write_text(json.dumps({"split": "TRAIN", "lines": [row]}))
        return bench.fixtures(manifest, target)

    assert run() == [128]
    data = target.read_bytes()
    widths = []
    while data:
        width, = struct.unpack_from("<I", data)
        widths.append(width)
        length = 64 * width * 4
        assert data[4:4 + length] == bytes(length)
        data = data[4 + length:]
    assert len(widths) == 3 and widths[1] < widths[0] < widths[2]
    row["split"] = "other"
    with pytest.raises(ValueError):
        run()
    row.update(split="TRAIN", sha256="0" * 64)
    with pytest.raises(ValueError):
        run()
    row.update(image="../outside.png")
    with pytest.raises(ValueError):
        run()
