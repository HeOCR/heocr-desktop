#!/usr/bin/env python3
"""Build the pinned in-process Tesseract framework for iPhone and Apple-silicon Simulator."""

import argparse
import hashlib
import plistlib
import shutil
import subprocess
import tarfile
import urllib.request
from pathlib import Path

from assemble_resources import PINS

MIN_IOS = "17.0"
LEPTONICA = "1.87.0"
# Same archive as the repository's vcpkg baseline uses.
LEPTONICA_SHA512 = (
    "2a1953dd0c962a05dac9bb30eac311896f414c658d976008b0c2d1b3b85ec25c5f"
    "d811be3f98a37f2131ded134799ea609a667fb1eaacf42d1aca9cc5cf1bd92"
)
SDKS = ("iphoneos", "iphonesimulator")


def run(*command):
    subprocess.run(command, check=True)


def source(folder, url, name, digest, algorithm):
    archive = folder / (name + ".tar.gz")
    if not archive.is_file():
        with urllib.request.urlopen(url, timeout=120) as response, archive.open("wb") as file:
            shutil.copyfileobj(response, file)
    with archive.open("rb") as file:
        actual = hashlib.file_digest(file, algorithm).hexdigest()
    if actual != digest:
        raise ValueError(f"{archive.name} checksum mismatch")
    if not (folder / name / "CMakeLists.txt").is_file():
        with tarfile.open(archive) as tar:
            tar.extractall(folder, filter="data")
    return folder / name


def cmake(src, build, sdk, *options):
    run(
        "cmake", "-S", src, "-B", build, "-G", "Ninja",
        "-DCMAKE_SYSTEM_NAME=iOS", f"-DCMAKE_OSX_SYSROOT={sdk}",
        "-DCMAKE_OSX_ARCHITECTURES=arm64", f"-DCMAKE_OSX_DEPLOYMENT_TARGET={MIN_IOS}",
        "-DCMAKE_BUILD_TYPE=Release", "-DCMAKE_POSITION_INDEPENDENT_CODE=ON", *options,
    )


def build(sdk, work, output, lept, tess, jobs):
    build_root = work / sdk
    prefix = build_root / "leptonica-install"
    lept_build = build_root / "leptonica"
    tess_build = build_root / "tesseract"
    # Pillow decodes the images before passing pixels to the TessBaseAPI. The
    # recognition framework has no image codecs, archives, curl or subprocesses.
    cmake(
        lept, lept_build, sdk, f"-DCMAKE_INSTALL_PREFIX={prefix}", "-DBUILD_SHARED_LIBS=OFF",
        "-DBUILD_PROG=OFF", "-DSW_BUILD=OFF",
        *(f"-DENABLE_{codec}=OFF" for codec in ("ZLIB", "PNG", "GIF", "JPEG", "TIFF", "WEBP", "OPENJPEG")),
    )
    run("cmake", "--build", lept_build, "--parallel", str(jobs), "--target", "install")
    cmake(
        tess, tess_build, sdk, f"-DCMAKE_PREFIX_PATH={prefix}", "-DBUILD_SHARED_LIBS=ON",
        "-DBUILD_TRAINING_TOOLS=OFF", "-DBUILD_TESTS=OFF", "-DSW_BUILD=OFF",
        "-DGRAPHICS_DISABLED=ON", "-DDISABLE_CURL=ON", "-DDISABLE_ARCHIVE=ON",
        "-DOPENMP_BUILD=OFF", "-DENABLE_NATIVE=OFF", "-DENABLE_CCACHE=OFF",
        "-DLEPT_TIFF_RESULT=1", "-DLEPT_TIFF_COMPILE_SUCCESS=TRUE",
    )
    run("cmake", "--build", tess_build, "--parallel", str(jobs), "--target", "libtesseract")
    library = tess_build / "libtesseract.dylib"
    framework = output / sdk / "Tesseract.framework"
    framework.mkdir(parents=True, exist_ok=True)
    executable = framework / "Tesseract"
    shutil.copyfile(library, executable)
    executable.chmod(0o755)
    run("xcrun", "install_name_tool", "-id", "@rpath/Tesseract.framework/Tesseract", executable)
    with (framework / "Info.plist").open("wb") as file:
        plistlib.dump({
            "CFBundleExecutable": "Tesseract",
            "CFBundleIdentifier": "io.github.heocr.tesseract",
            "CFBundleName": "Tesseract",
            "CFBundlePackageType": "FMWK",
            "CFBundleShortVersionString": PINS["tesseract"]["version"],
            "CFBundleVersion": "1",
            "MinimumOSVersion": MIN_IOS,
            "CFBundleSupportedPlatforms": ["iPhoneOS" if sdk == "iphoneos" else "iPhoneSimulator"],
        }, file)
    run("xcrun", "otool", "-L", executable)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("build/ios-frameworks"))
    parser.add_argument("--work", type=Path, default=Path("build/ios-native"))
    parser.add_argument("--sdk", choices=SDKS)
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    work = args.work.resolve()
    output = args.out.resolve()
    inputs = work / "sources"
    inputs.mkdir(parents=True, exist_ok=True)
    leptonica = source(
        inputs, f"https://codeload.github.com/DanBloomberg/leptonica/tar.gz/refs/tags/{LEPTONICA}",
        f"leptonica-{LEPTONICA}", LEPTONICA_SHA512, "sha512",
    )
    pin = PINS["tesseract"]
    tesseract = source(inputs, pin["url"], f"tesseract-{pin['version']}", pin["sha256"], "sha256")
    for sdk in (args.sdk,) if args.sdk else SDKS:
        build(sdk, work, output, leptonica, tesseract, args.jobs)
    licenses = output / "licenses"
    licenses.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(tesseract / "LICENSE", licenses / "Tesseract.txt")
    shutil.copyfile(leptonica / "leptonica-license.txt", licenses / "Leptonica.txt")
    shutil.copyfile(tesseract / "tessdata/configs/tsv", output / "tsv")


if __name__ == "__main__":
    main()
