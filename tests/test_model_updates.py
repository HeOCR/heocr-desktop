import hashlib
from unittest.mock import Mock

import pytest

from heocr_desktop import model_updates as packs, updates


@pytest.fixture
def deployed(monkeypatch, tmp_path):
    monkeypatch.setattr(packs, "cache", lambda: tmp_path / "cache")
    monkeypatch.setattr(updates, "directory", lambda: tmp_path / "settings")
    originals = {name: tmp_path / name for name in packs.FILES}
    for name, path in originals.items():
        path.write_bytes(name.encode())
    monkeypatch.setattr(packs, "installed_sources", lambda: originals)
    return originals


def release(number, changes):
    def asset(name, data):
        return dict(name=name, size=len(data), digest="sha256:" + hashlib.sha256(data).hexdigest(), state="uploaded")
    rows = [asset(k, changes.get(k, k.encode())) for k in packs.FILES]
    data = {r["name"]: dict(size=r["size"], sha256=r["digest"][7:]) for r in rows}
    rows.append(asset(packs.MANIFEST, packs.canonical(number, data)))
    return {"tag_name": "v" + number, "assets": rows}


def test_ask_default_changed_only_and_rollback(monkeypatch, deployed):
    name = "heocr_lines_print.onnx"
    first = release("0.4.16", {name: b"new"})
    fetch = Mock(side_effect=lambda v, n, size, path: path.write_bytes(b"new"))
    monkeypatch.setattr(packs, "download", fetch)
    assert packs.preference() == "ask"
    pack, size = packs.offer(first, "0.4.15")
    assert size == 3 and not fetch.called
    assert packs.install(pack)
    assert fetch.call_count == 1 and fetch.call_args.args[1] == name
    assert (packs.validate(pack) / name).read_bytes() == b"new"
    assert packs.offer(first, "0.4.15") is None
    other = "heocr_literature.traineddata"
    second, size = packs.offer(release("0.4.17", {name: b"new", other: b"new"}), "0.4.15")
    assert size == 3
    assert packs.install(second) and fetch.call_count == 2
    assert packs.state()["previous"] == pack and packs.validate(pack).exists()
    assert packs.rollback() and packs.state()["active"] == pack
    assert packs.offer(first, "0.4.15") is None
    assert packs.rollback() and packs.state()["active"] is None
    assert all(p.read_bytes() == n.encode() for n, p in deployed.items())


def test_bad_download_never_publishes(monkeypatch, deployed):
    pack = packs.manifest(release("0.4.16", {"heocr_lines_print.onnx": b"new"}))
    monkeypatch.setattr(packs, "download", lambda v, n, size, p: p.write_bytes(b"bad"))
    with pytest.raises(ValueError):
        packs.install(pack)
    assert packs.state() == {} and not list(packs.cache().iterdir())


def test_policy_and_manifest(deployed):
    data = release("0.4.16", {"heocr_lines_print.onnx": b"new"})
    assert packs.offer(release("0.4.16", {}), "0.4.15") is None
    assert packs.offer(data, "0.4.16") is None
    assert packs.preference("off") == "off" and packs.offer(data, "0.4.15") is None
    assert packs.preference("always") == "always"
    assert not updates.set_enabled(False) and packs.offer(data, "0.4.15") is None
    assert not packs.install(packs.manifest(data))
    updates.set_enabled(True)
    assert packs.offer(data, "0.4.15")
    assert packs.manifest(dict(data, assets=data["assets"] * 2)) is None
    data["assets"][0]["digest"] = "sha256:" + "0" * 64
    with pytest.raises(ValueError):
        packs.manifest(data)


def test_activate_complete_pack_and_fallback(monkeypatch, deployed):
    import heocr.models as registry
    from heocr_desktop import models

    monkeypatch.setattr(registry, "MODELS", registry.MODELS.copy())
    monkeypatch.setattr(registry, "LINE_READERS", registry.LINE_READERS.copy())
    for attr in packs.READERS.values():
        monkeypatch.setattr(registry, attr, getattr(registry, attr))
    monkeypatch.setattr(packs, "_ACTIVE", None)
    monkeypatch.setenv("HEOCR_MODELS", "original")
    pack = packs.manifest(release("0.4.16", {}))
    assert packs.install(pack)
    path = packs.snapshot(pack) / "heocr_lines_print.onnx"
    path.write_bytes(b"tampered")
    packs.activate("0.4.15")
    assert packs.active_path() is None
    path.write_bytes(path.name.encode())
    packs.activate("0.4.15")
    models.use_bundled()
    assert registry.locate(registry.PRINT_LINE_READER) == path
    assert registry.LINE_READERS["heocr_phist_measured"][0] == registry.PRINT_LINE_READER
    assert registry.locate(registry.MODELS["heocr_pointed"]).parent == path.parent


def test_reverting_to_local_file_needs_no_transfer(monkeypatch, deployed):
    name = "heocr_lines_print.onnx"
    fetch = Mock(side_effect=lambda v, n, size, path: path.write_bytes(v.encode()))
    monkeypatch.setattr(packs, "download", fetch)
    for version in ("0.4.16", "0.4.17"):
        pack, size = packs.offer(release(version, {name: version.encode()}), "0.4.15")
        assert size == len(version) and packs.install(pack)
    restored, size = packs.offer(release("0.4.18", {name: b"0.4.16"}), "0.4.15")
    assert size == 0 and packs.install(restored)
    assert (packs.validate(restored) / name).read_bytes() == b"0.4.16"
    assert fetch.call_count == 2
    assert packs.offer(release("0.4.19", {name: b"0.4.16"}), "0.4.15") is None
