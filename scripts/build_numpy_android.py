#!/usr/bin/env python3
"""Build the desktop's pinned NumPy version for arm64 Android without external BLAS."""

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

from build_pillow_android import BUILD, CIBUILDWHEEL

VERSION = "2.5.5"
URL = "https://files.pythonhosted.org/packages/4e/3a/8770c288c47f0b5c2a786d3c20e79f66fd245f2d42cd232d7cd5e00e83e5/numpy-2.5.5.tar.gz"
SDIST_SHA256 = "5cddc243c75114ba845f01b1f87aca1572dbf7b6c2d88636ed3e1d2bccd7f1bf"
WHEEL = f"numpy-{VERSION}-cp313-cp313-android_24_arm64_v8a.whl"


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    work = Path("build/numpy-android").resolve()
    work.mkdir(parents=True, exist_ok=True)
    sdist = work / f"numpy-{VERSION}.tar.gz"
    if not sdist.is_file():
        temporary = sdist.with_suffix(".tmp")
        with urlopen(URL, timeout=120) as response, temporary.open("wb") as stream:
            shutil.copyfileobj(response, stream)
        if sha256(temporary) != SDIST_SHA256:
            sys.exit("NumPy sdist hash differs from the published pin")
        temporary.replace(sdist)
    if sha256(sdist) != SDIST_SHA256:
        sys.exit("NumPy sdist hash differs from the published pin")

    # Link libpython through cibuildwheel's target library search path. Meson's
    # embed option can choose the build host's libpython during a cross-build.
    shutil.unpack_archive(sdist, work, filter="data")
    source = work / f"numpy-{VERSION}"
    meson = source / "meson.build"
    config = meson.read_text(encoding="utf-8")
    original = "py_dep = py.dependency()"
    if config.count(original) != 1:
        sys.exit("Review the Android NumPy libpython link patch")
    patched = "py_dep = declare_dependency(dependencies: py.dependency(), link_args: ['-lpython3.13'])"
    meson.write_text(config.replace(original, patched), encoding="utf-8")

    # Android arm64 long doubles are little-endian IEEE binary128. Meson cannot run the
    # probe on the cross-build host. NumPy supplies its own C BLAS/LAPACK fallback.
    cross = work / "arm64-meson.ini"
    cross.write_text("[properties]\nlongdouble_format = 'IEEE_QUAD_LE'\n", encoding="utf-8")
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", f"cibuildwheel=={CIBUILDWHEEL}"], check=True)
    env = dict(
        os.environ,
        CIBW_BUILD=BUILD,
        CIBW_ARCHS="arm64_v8a",
        CIBW_BEFORE_ALL="true",
        CIBW_BEFORE_BUILD="true",
        CIBW_TEST_COMMAND="",
        CIBW_TEST_REQUIRES="",
        CIBW_TEST_EXTRAS="",
        CIBW_CONFIG_SETTINGS=f"setup-args=-Dblas=none setup-args=-Dlapack=none setup-args=--cross-file={cross} compile-args=-j2",
    )
    # Keep NumPy's output separate from the staged Pillow wheel.
    subprocess.run(
        [sys.executable, "-m", "cibuildwheel", "--platform", "android", "--output-dir", work, source],
        env=env, check=True,
    )
    args.out.mkdir(parents=True, exist_ok=True)
    shutil.copy2(work / WHEEL, args.out / WHEEL)
    print(f"{WHEEL}: {sha256(args.out / WHEEL)}")


if __name__ == "__main__":
    main()
