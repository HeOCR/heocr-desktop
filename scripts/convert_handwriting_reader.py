#!/usr/bin/env python3
"""Turn an INT8 handwriting student (ONNX) into the phones' ORT graph, and check it before anyone scores it.

    python scripts/convert_handwriting_reader.py student-int8.onnx --sha256 SHA --alphabet alphabet.json --out DIR
    python scripts/convert_handwriting_reader.py --install DIR --platform android ios

Needs onnx and the ONNX Runtime version in android/handwriting/pins.json. The converter orders its tables
differently on every run, so two conversions of one graph have different hashes: convert once, score that very
file, install that very file. What proves a conversion is its output, which must equal the source graph's exactly.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import zlib

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "android/ort-min/configs/page.required_operators_and_types.config"
MAX_BYTES = 8_000_000
WIDTHS = (4, 64, 260, 512, 1024, 2048)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def operators(text):
    """{(domain, version, operator): {("inputs", "0"): {types}}} of a required-operators config."""
    found = {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        domain, version, names = line.split(";", 2)
        for name, types in re.findall(r"(\w+)(\{.*?\}\})?(?:,|$)", names):
            found[domain, version, name] = {(side, index): set(kinds) for side, slots in json.loads(types or "{}").items()
                                            for index, kinds in slots.items()}
    return found


def missing_operators(needed, built):
    """What the graph needs and the apps' reduced runtime was not built with."""
    gaps = []
    for key, slots in needed.items():
        if key not in built:
            gaps.append(";".join(key))
        else:  # no types listed: the runtime has them all
            gaps += [f"{';'.join(key)} {side} {index}: {', '.join(sorted(kinds - built[key][side, index]))}"
                     for (side, index), kinds in slots.items()
                     if (side, index) in built[key] and kinds - built[key][side, index]]
    return sorted(gaps)


def check_alphabet(path, pins):
    """The apps decode with heocr's own alphabet: a student with other characters would read nonsense, without an error."""
    from heocr.models import bundled_dir

    bundled = bundled_dir() / "heocr_lines_handwriting.alphabet.json"
    if digest(bundled) != pins["alphabet_sha256"]:
        raise ValueError("The installed heocr has another alphabet than the apps' pin")
    characters = json.loads(bundled.read_bytes())
    if json.loads(Path(path).read_bytes()) != characters:
        raise ValueError("The student's alphabet differs from the one in heocr. A new heocr has to bring it first")
    return len(characters) + 1


def session(path):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    # The level the ORT graph is saved at. At the default level the ONNX file runs other kernels and scores differ.
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_BASIC
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def compare(source, graph, classes):
    import numpy as np

    one, two = session(source), session(graph)
    for s in (one, two):
        (pixels,), (scores,) = s.get_inputs(), s.get_outputs()
        if pixels.type != "tensor(float)" or pixels.shape[:3] != [1, 1, 64] or scores.shape[2] != classes:
            raise ValueError(f"Expected 1x1x64xW pixels and {classes} classes, got {pixels.shape} and {scores.shape}")
    rng = np.random.default_rng(0)
    for width in WIDTHS:
        image = rng.random((1, 1, 64, width), dtype=np.float32)
        a, b = (s.run(None, {s.get_inputs()[0].name: image})[0] for s in (one, two))
        if b.shape != (1, width // 4, classes) or not np.isfinite(b).all():
            raise ValueError(f"Bad output at width {width}: {b.shape}")
        if not np.array_equal(a, b):
            raise ValueError(f"The converted graph differs from its source at width {width}")


def make_graph(source, reference, classes, out):
    work = out / "work"
    work.mkdir()
    shutil.copyfile(source, work / "reader.onnx")
    subprocess.run([sys.executable, "-m", "onnxruntime.tools.convert_onnx_models_to_ort", str(work / "reader.onnx"),
                    "--target_platform", "arm", "--optimization_style", "Fixed", "--enable_type_reduction"],
                   check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, "ORT_CONVERT_ONNX_MODELS_TO_ORT_OPTIMIZATION_LEVEL": "basic"})
    (graph,), (config,) = work.glob("*.ort"), work.glob("*.config")
    gaps = missing_operators(operators(config.read_text("utf-8")), operators(CONFIG.read_text("utf-8")))
    if gaps:
        raise ValueError("The apps' runtime lacks: " + "; ".join(gaps))
    size = graph.stat().st_size
    if size > MAX_BYTES:
        raise ValueError(f"The graph has {size:,} bytes; maximum is {MAX_BYTES:,}")
    compare(source, graph, classes)
    if reference:
        compare(reference, graph, classes)
    graph.rename(out / "reader.ort")
    shutil.rmtree(work)


def convert(source, sha256, alphabet, out, reference=None):
    pins = json.loads((ROOT / "android/handwriting/pins.json").read_bytes())
    if importlib.metadata.version("onnxruntime") != pins["onnxruntime_version"]:
        raise ValueError(f"Convert with ONNX Runtime {pins['onnxruntime_version']}, the version in the apps")
    if digest(source) != sha256:
        raise ValueError("The student differs from its given sha256")
    classes = check_alphabet(alphabet, pins)
    out.mkdir(parents=True)  # never over an earlier conversion: its hash cannot be made again
    try:
        make_graph(source, reference, classes, out)
    except BaseException:
        shutil.rmtree(out)
        raise
    graph = out / "reader.ort"
    pins |= {"source_onnx_sha256": sha256, "model_sha256": digest(graph)}
    (out / "pins.json").write_text(json.dumps(pins, indent=2) + "\n", "utf-8")
    return {"bytes": graph.stat().st_size, "deflated_bytes": len(zlib.compress(graph.read_bytes(), 9)), **pins}


def install(directory, platforms):
    """Put a scored conversion in the apps, and name the files that still speak of the old one."""
    pins = json.loads((directory / "pins.json").read_bytes())
    if digest(directory / "reader.ort") != pins["model_sha256"]:
        raise ValueError("reader.ort is not the file this conversion made")
    old = set()
    for platform in platforms:
        target = ROOT / platform / "handwriting"
        before = json.loads((target / "pins.json").read_bytes())
        if any(before[key] != pins[key] for key in before if key not in ("source_onnx_sha256", "model_sha256")):
            raise ValueError(f"The {platform} app changed its runtime, alphabet or priors since this conversion")
        size = (target / "reader.ort").stat().st_size
        old |= {before["model_sha256"], before["source_onnx_sha256"], f"{size:,}", f"{size:_}"}
        shutil.copyfile(directory / "reader.ort", target / "reader.ort")
        shutil.copyfile(directory / "pins.json", target / "pins.json")
    named = subprocess.run(["git", "grep", "-lF", *(f"-e{text}" for text in sorted(old)), "--", ":!CHANGELOG.md"],
                           cwd=ROOT, capture_output=True, text=True).stdout.split()
    return sorted({*named, "src/heocr_desktop/engine.py", "THIRD_PARTY_LICENSES.md",
                   *(f"{platform}/handwriting/NOTICE" for platform in platforms)})


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", nargs="?", type=Path, help="the INT8 ONNX student")
    parser.add_argument("--sha256", help="the student's sha256, as its maker gave it")
    parser.add_argument("--alphabet", type=Path, help="the alphabet the student was trained with (a JSON list)")
    parser.add_argument("--out", type=Path, help="a new directory for reader.ort and pins.json")
    parser.add_argument("--reference", type=Path, help="an earlier conversion of the same student, to compare with")
    parser.add_argument("--install", type=Path, metavar="DIR", help="copy a finished conversion into the apps")
    parser.add_argument("--platform", nargs="+", choices=("android", "ios"), default=["android", "ios"])
    args = parser.parse_args()
    if args.install:
        print("Installed. Update the name, hash and size in:", *install(args.install, args.platform), sep="\n  ")
    elif args.source and args.sha256 and args.alphabet and args.out:
        print(json.dumps(convert(args.source, args.sha256, args.alphabet, args.out, args.reference), indent=2))
    else:
        parser.error("give a student with --sha256, --alphabet and --out, or --install DIR")


if __name__ == "__main__":
    main()
