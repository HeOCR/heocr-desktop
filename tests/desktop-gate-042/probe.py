"""Observe the unmodified packaged desktop API and independently run the frozen CLI."""
import argparse
import hashlib
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path


def package_paths(app):
    packages = next(app.rglob("app_packages"))
    entry = packages.parent / "app"
    assert (entry / "heocr_desktop/app.py").is_file()
    assert (packages / "heocr/__init__.py").is_file()
    return entry, packages


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def peak_memory():
    if sys.platform != "win32":
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak if sys.platform == "darwin" else peak * 1024
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD),
                    ("peak", ctypes.c_size_t), ("other", ctypes.c_size_t * 7)]

    values = Counters()
    values.cb = ctypes.sizeof(values)
    process = ctypes.windll.kernel32.GetCurrentProcess
    process.restype = wintypes.HANDLE
    memory = ctypes.windll.psapi.GetProcessMemoryInfo
    memory.argtypes = (wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD)
    if not memory(process(), ctypes.byref(values), values.cb):
        raise ctypes.WinError()
    return values.peak


def read(api, path):
    start = time.perf_counter()
    assert api.start(str(path)), path.name
    end = start + 180
    while api._busy.locked() and time.perf_counter() < end:
        time.sleep(.01)
    assert not api._busy.locked(), f"timed out: {path.name}"
    record = api.result()
    assert record, f"empty result: {path.name}"
    observation = {key: record[key] for key in ("kind", "format", "pages", "routes", "sources", "unread", "model")}
    observation.update(seconds=round(time.perf_counter()-start, 3), chars=len(record["text"]),
                       producer=api._result.doc.to_dict().get("producer", {}).get("components", {}))
    return observation, record["text"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cli-source", type=Path)
    parser.add_argument("--pins", type=Path)
    parser.add_argument("--baseline", action="store_true")
    opts = parser.parse_args()
    app, packages = package_paths(opts.app)
    sys.path[:0] = [str(app), str(packages)]
    if sys.platform == "win32":
        dll_directory = os.add_dll_directory(str(packages.parent))
    os.environ["HEOCR_DESKTOP_LANG"] = "en"
    import heocr
    from heocr_desktop import engine
    from heocr_desktop.app import Api
    from heocr_desktop import models
    assert Path(heocr.__file__).resolve().is_relative_to(packages.resolve())
    assert engine.RESOURCES.resolve().is_relative_to(app.resolve())
    engine.install_offline_guard()
    engine.hide_child_consoles()
    with socket.socket() as connection:
        try:
            connection.connect(("192.0.2.1", 443))
        except engine.NetworkBlocked:
            guard = True
        else:
            raise AssertionError("offline guard admitted a non-loopback address")
    api = Api()
    gate = Path(__file__).resolve().parent
    standard = gate.parent / "fixtures"
    fixture_paths = [gate / "corpus" / f for f in json.loads((gate / "corpus.json").read_text())]
    benchmark = [standard / name for name in ("garden-scan.pdf", "garden-scan.png", "garden-scan.tiff", "garden-photo.jpg", "garden.docx")]
    report = {"engine_version": heocr.__version__, "offline_guard": guard,
              "reader": api._menu_choice(), "benchmarks": {}, "files": {}, "cli_differences": [], "problems": []}
    def save():
        opts.output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    opts.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        for path in benchmark:
            report["benchmarks"][path.name] = [read(api, path)[0] for _ in range(3)]
        report["benchmark_peak_working_set_bytes"] = peak_memory()
        save()
        if opts.baseline:
            return 0
        assert heocr.__version__ == "0.4.2" and api._menu_choice() == "modern"
        assert models.enabled()
        pins = json.loads(opts.pins.read_text())['heocr_line_readers']
        locations = [engine.RESOURCES / "licenses", engine.RESOURCES / "models", packages / "heocr" / "models_data"]
        attributions = {}
        for reader, pin in pins.items():
            for suffix, hashes in ((".onnx", pin), ("-CREDITS.txt", pin["credits"]),
                                   ("-NOTICE.txt", pin["notice"]), ("-LICENSE.txt", pin["license"])):
                name = reader + suffix
                found = [path / name for path in locations if (path / name).is_file()]
                assert len(found) == 1, (name, found)
                assert digest(found[0]) == hashes["sha256"], name
                attributions[name] = str(found[0].relative_to(opts.app))
        report["verified_attributions_and_weights"] = attributions
        api.set_model("oldprint")
        old, _ = read(api, standard / "garden-scan.pdf")
        assert old["kind"] == "ok" and old["model"] == "heocr_phist_measured", old
        assert old["producer"]["line_reader:heocr_lines_print"] == "sha256:" + pins["heocr_lines_print"]["sha256"]
        report["named_old_print"] = old
        api.set_model("modern")
        modern = report["benchmarks"]["garden-scan.pdf"][0]
        assert modern["kind"] == "ok" and modern["model"] == "heocr_modern_measured", modern
        assert modern["producer"]["line_reader:heocr_lines_modern"] == "sha256:" + pins["heocr_lines_modern"]["sha256"]
        for path in [*sorted((gate / "extra").iterdir()), standard / "garden.pdf", standard / "garden.doc", *fixture_paths]:
            item, text = read(api, path)
            report["files"][path.name] = item
            want = {".eml": "unsupported", ".doc": "needs_converter"}.get(path.suffix, "ok")
            if item["kind"] != want:
                report["problems"].append(f"{path.name}: {item['kind']} (expected {want})")
            if path not in fixture_paths:
                continue
            stdout = opts.output.parent / "cli" / (path.name + ".txt")
            stdout.parent.mkdir(exist_ok=True)
            assert opts.cli_source is not None
            frozen_data = opts.cli_source / "heocr/models_data"
            frozen_data.mkdir(exist_ok=True)
            for model in (packages / "heocr/models_data").iterdir():
                if model.suffix in (".onnx", ".traineddata") and not (frozen_data / model.name).exists():
                    (frozen_data / model.name).write_bytes(model.read_bytes())
            env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(opts.cli_source), str(packages))),
                       PYTHONIOENCODING="utf-8", TESSDATA_PREFIX=str(engine.tessdata_path()),
                       HEOCR_MODELS=str(models.MODELS_DIR), PYTHONDONTWRITEBYTECODE="1")
            result = subprocess.run([sys.executable, "-c", "from heocr.cli import main; raise SystemExit(main())", str(path),
                                     "--tesseract", str(engine.tesseract_path()), "--ocr-model", "modern-documents", "--no-convert", "-o", str(stdout)],
                                    env=env, capture_output=True, timeout=180)
            if result.returncode or not stdout.exists() or stdout.read_text(encoding="utf-8") != text:
                report["cli_differences"].append({"name": path.name, "cli_exit": result.returncode,
                                                   "cli_chars": len(stdout.read_text(encoding="utf-8")) if stdout.exists() else None,
                                                   "app_chars": len(text)})
                (stdout.parent / (path.name + ".app.txt")).write_text(text, encoding="utf-8")
                (stdout.parent / (path.name + ".err")).write_bytes(result.stderr)
        report["cli_total"] = len(fixture_paths)
        report["supported_suffixes"] = engine.SUPPORTED_SUFFIXES
        return int(bool(report["problems"] or report["cli_differences"]))
    finally:
        save()


if __name__ == "__main__":
    raise SystemExit(main())
