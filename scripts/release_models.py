"""Build v1 model assets from the desktop's verified wheel for a draft release."""
import hashlib
import sys
import zipfile
from pathlib import Path

import assemble_resources as assembly

sys.path.insert(0, str(assembly.ROOT / "src"))
from heocr_desktop import model_updates as updates, updates as releases  # noqa: E402


def publish_files(tag, directory):
    number = tag.removeprefix("v")
    if not tag.startswith("v") or not releases.version(number):
        raise ValueError("Expected a stable release tag")
    wheel = assembly.heocr_wheel()
    table = assembly.heocr_model_table(wheel)
    directory.mkdir(parents=True, exist_ok=True)
    assets = {}
    with zipfile.ZipFile(wheel) as archive:
        for name in sorted(updates.FILES):
            data = archive.read("heocr/models_data/" + name)
            pin = table[Path(name).stem]
            sha = hashlib.sha256(data).hexdigest()
            if sha != pin.sha256 or len(data) != pin.size:
                raise ValueError(f"Model does not match the release pin: {name}")
            (directory / name).write_bytes(data)
            assets[name] = {"sha256": sha, "size": len(data)}
    (directory / updates.MANIFEST).write_bytes(updates.canonical(number, assets))


if __name__ == "__main__":
    publish_files(sys.argv[1], Path(sys.argv[2]))
