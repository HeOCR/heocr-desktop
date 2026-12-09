#!/usr/bin/env python3
"""Build ncnn's C API for the iOS and iOS Simulator photo reader."""

import plistlib
import shutil
import subprocess
import tarfile

from assemble_resources import ROOT, model
from build_ios_tesseract import MIN_IOS, SDKS, cmake

VERSION = "20261020"
PIN = {
    "url": f"https://codeload.github.com/Tencent/ncnn/tar.gz/refs/tags/{VERSION}",
    "sha256": "968d8d8e65ccadc803322f8238736176e0f9c929fcf484895f58a63e6b227127",
}
WORK = ROOT / "build/ios-native/photo-runtime"
FRAMEWORKS = ROOT / "build/ios-frameworks"


def build():
    archive = model(f"ncnn-{VERSION}.tar.gz", PIN)
    WORK.mkdir(parents=True, exist_ok=True)
    source = WORK / f"ncnn-{VERSION}"
    if not (source / "CMakeLists.txt").is_file():
        with tarfile.open(archive) as source_archive:
            source_archive.extractall(WORK, filter="data")
    for sdk in SDKS:
        suffix = "-simulator" if sdk == "iphonesimulator" else ""
        sdk_path = subprocess.check_output(["xcrun", "--sdk", sdk, "--show-sdk-path"], text=True).strip()
        work = WORK / sdk
        cmake(source, work, sdk_path, f"-DNCNN_VERSION={VERSION}", "-DNCNN_SHARED_LIB=ON",
              "-DNCNN_OPENMP=OFF", "-DNCNN_VULKAN=OFF",
              "-DNCNN_BUILD_BENCHMARK=OFF", "-DNCNN_BUILD_EXAMPLES=OFF", "-DNCNN_BUILD_TOOLS=OFF")
        subprocess.run(["cmake", "--build", str(work), "--target", "ncnn", "--parallel", "4"], check=True)
        framework = FRAMEWORKS / sdk / "HeOCRPhoto.framework"
        framework.mkdir(parents=True, exist_ok=True)
        executable = framework / "HeOCRPhoto"
        shutil.copyfile(work / "src/libncnn.dylib", executable)
        executable.chmod(0o755)
        subprocess.run([
            "xcrun", "install_name_tool", "-id", "@rpath/HeOCRPhoto.framework/HeOCRPhoto",
            str(executable),
        ], check=True)
        (framework / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": "io.github.heocr.photo-runtime",
            "CFBundleName": "HeOCRPhoto", "CFBundleExecutable": "HeOCRPhoto",
            "CFBundlePackageType": "FMWK", "CFBundleVersion": "1",
            "CFBundleShortVersionString": "1.0", "MinimumOSVersion": MIN_IOS,
            "CFBundleSupportedPlatforms": ["iPhoneSimulator" if suffix else "iPhoneOS"],
        }))


if __name__ == "__main__":
    build()
