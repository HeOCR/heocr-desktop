#!/usr/bin/env python3
"""Make the built desktop app's Python packages ready to package.

1. Remove what the app never loads: test fixtures, debug symbols, and the parts of onnxruntime and numpy
   that serve model authors and C developers. heocr uses onnxruntime only to run two small models on photos.
   onnxruntime's Python module is self-contained: the separate library beside it is for C programs, and
   sympy, protobuf and the rest are for its conversion tools. The packaged app's smoke test reads photos,
   so a part that turns out to be needed fails the build.
2. On Windows, put Microsoft's C++ runtime beside onnxruntime. Python for Windows brings ``vcruntime140.dll``
   but not ``msvcp140.dll``, which onnxruntime needs and a clean PC may not have.

The licence files of everything that stays are kept.
"""

import os
import shutil
import sys
from pathlib import Path

# Packages onnxruntime requires but the app never imports, with their metadata.
UNUSED = ("sympy", "mpmath", "coloredlogs", "humanfriendly", "protobuf", "flatbuffers", "packaging", "pyreadline3")
PATHS = (
    "PyObjCTest", "isympy.py", "google/protobuf", "google/_upb",
    "onnxruntime/quantization", "onnxruntime/tools", "onnxruntime/transformers", "onnxruntime/datasets", "onnxruntime/backend",
    "onnxruntime/capi/libonnxruntime*.dylib", "onnxruntime/capi/onnxruntime.dll",
    "numpy/f2py", "numpy/tests", "numpy/*/tests", "numpy/_core/include", "numpy/_core/lib", "numpy/random/lib",
    "numpy/_core/_*_tests*", "numpy/_core/_operand_flag_tests*", "numpy/**/*.pyi",
)
# The files onnxruntime's Windows library imports from the Visual C++ runtime.
VC_RUNTIME = ("msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll")


def size(path: Path) -> int:
    files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file() and not p.is_symlink()]
    return sum(p.stat().st_size for p in files)


def remove(path: Path) -> int:
    if not path.exists() and not path.is_symlink():
        return 0  # already gone with its folder
    freed = 0 if path.is_symlink() else size(path)
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()
    return freed


def vc_redist() -> Path:
    """The folder with Microsoft's redistributable C++ runtime, from the build machine's Visual Studio."""
    roots = [Path(os.environ[name]) for name in ("ProgramFiles", "ProgramFiles(x86)") if name in os.environ]
    found = sorted(p for root in roots for p in root.glob("Microsoft Visual Studio/*/*/VC/Redist/MSVC/*/x64/Microsoft.VC*.CRT"))
    if not found:
        sys.exit("no Visual C++ redistributable folder on this machine: the Windows app needs msvcp140.dll for photos")
    return found[-1]


def main(packages: Path) -> None:
    if packages.name != "app_packages" or not packages.is_dir():
        raise SystemExit(f"could not find Briefcase's app_packages at {packages}")
    before = size(packages)
    for pattern in PATHS:
        for path in sorted(packages.glob(pattern)):
            remove(path)
    for name in UNUSED:
        for path in [packages / name, *packages.glob(f"{name}-*.dist-info")]:
            remove(path)
    for path in [*packages.rglob("*.dSYM"), *packages.rglob("*.pdb")]:
        remove(path)
    print(f"Removed {before - size(packages):,} bytes the app never loads; {size(packages):,} left")
    capi = packages / "onnxruntime" / "capi"
    if (capi / "onnxruntime_pybind11_state.pyd").is_file():
        source = vc_redist()
        for name in VC_RUNTIME:
            shutil.copy2(source / name, capi / name)
        print(f"Added the Visual C++ runtime from {source}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
