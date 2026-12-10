#!/usr/bin/env python3
"""Build the reduced CPU handwriting runtime for iOS devices and Simulator."""

import json
import os
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from assemble_resources import ROOT
from build_ios_tesseract import MIN_IOS, SDKS

ASSETS = ROOT / "android/handwriting"  # Both apps ship the same pinned ORT graph and decoder.
WORK = ROOT / "build/ios-native/handwriting"
FRAMEWORKS = ROOT / "build/ios-frameworks"


def runtime_source(pins):
    source = Path(os.environ.get("ORT_SRC", WORK / "onnxruntime")).resolve()
    if "ORT_SRC" not in os.environ and not source.exists():
        tag = f"v{pins['onnxruntime_version']}"
        subprocess.run(["git", "clone", "--depth", "1", "--branch", tag,
                        "https://github.com/microsoft/onnxruntime.git", str(source)], check=True)
    commit = subprocess.check_output(["git", "-C", str(source), "rev-parse", "HEAD"], text=True).strip()
    if commit != pins["onnxruntime_commit"]:
        raise ValueError("iOS handwriting runtime requires the pinned ONNX Runtime source")
    return source


def build():
    WORK.mkdir(parents=True, exist_ok=True)
    pins = json.loads((ASSETS / "pins.json").read_bytes())
    source = runtime_source(pins)
    config = ROOT / "android/ort-min/configs/student.required_operators_and_types.config"
    for sdk in SDKS:
        output = WORK / sdk
        subprocess.run([
            sys.executable, str(source / "tools/ci_build/build.py"), "--build_dir", str(output),
            "--config", "MinSizeRel", "--update", "--build", "--ios",
            "--apple_sysroot", sdk, "--apple_deploy_target", MIN_IOS, "--osx_arch", "arm64",
            "--cmake_generator", "Xcode", "--parallel", os.environ.get("JOBS", "2"),
            "--skip_tests", "--build_apple_framework", "--minimal_build", "--disable_ml_ops",
            "--disable_exceptions", "--disable_rtti", "--no_kleidiai",
            "--include_ops_by_config", str(config), "--enable_reduced_operator_type_support",
            "--cmake_extra_defines", "onnxruntime_BUILD_UNIT_TESTS=OFF", "onnxruntime_USE_TELEMETRY=OFF",
        ], cwd=source, check=True)
        runtime = output / "MinSizeRel" / f"MinSizeRel-{sdk}" / "onnxruntime.framework"
        target = FRAMEWORKS / sdk
        installed = target / runtime.name
        installed.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(runtime / "onnxruntime", installed / "onnxruntime")
        shutil.copyfile(runtime / "Info.plist", installed / "Info.plist")
        (installed / "onnxruntime").chmod(0o755)
        subprocess.run(["xcrun", "install_name_tool", "-id", "@rpath/onnxruntime.framework/onnxruntime",
                        str(installed / "onnxruntime")], check=True)
        bridge = target / "HeOCRHandwriting.framework"
        bridge.mkdir(exist_ok=True)
        simulator = sdk == "iphonesimulator"
        triple = f"arm64-apple-ios{MIN_IOS}" + ("-simulator" if simulator else "")
        sysroot = subprocess.check_output(["xcrun", "--sdk", sdk, "--show-sdk-path"], text=True).strip()
        subprocess.run([
            "xcrun", "--sdk", sdk, "clang", "-target", triple, "-isysroot", sysroot, "-dynamiclib",
            "-Wall", "-Wextra", "-Werror", "-Oz", "-I", str(source / "include/onnxruntime/core/session"),
            str(ASSETS / "reader.c"), "-F", str(target), "-framework", "onnxruntime",
            "-install_name", "@rpath/HeOCRHandwriting.framework/HeOCRHandwriting",
            "-Wl,-rpath,@loader_path/..", "-o", str(bridge / "HeOCRHandwriting"),
        ], check=True)
        (bridge / "Info.plist").write_bytes(plistlib.dumps({
            "CFBundleIdentifier": "io.github.heocr.handwriting-runtime",
            "CFBundleName": "HeOCRHandwriting",
            "CFBundleExecutable": "HeOCRHandwriting",
            "CFBundlePackageType": "FMWK",
            "CFBundleVersion": "1",
            "CFBundleShortVersionString": "1.0",
            "MinimumOSVersion": MIN_IOS,
            "CFBundleSupportedPlatforms": ["iPhoneSimulator" if simulator else "iPhoneOS"],
        }))
    licenses = FRAMEWORKS / "licenses"
    licenses.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source / "LICENSE", licenses / "onnxruntime-LICENSE.txt")
    shutil.copyfile(source / "ThirdPartyNotices.txt", licenses / "onnxruntime-ThirdPartyNotices.txt")


if __name__ == "__main__":
    build()
