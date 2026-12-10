#!/bin/bash
# Build and stage the Android CPU handwriting runtime for the arm64 app.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
: "${ORT_SRC:?set ORT_SRC to the pinned onnxruntime source}"
: "${ANDROID_SDK:?set ANDROID_SDK to the Android SDK}"
NDK="$ANDROID_SDK/ndk/${NDK_VERSION:-30.0.16248370}"
PIN=$("${PYTHON:-python3}" -c 'import json,sys; print(json.load(open(sys.argv[1]))["onnxruntime_commit"])' "$ROOT/android/handwriting/pins.json")
test "$(git -C "$ORT_SRC" rev-parse HEAD)" = "$PIN"
"$ROOT/android/ort-min/build.sh" student --no_kleidiai
TOOLCHAIN=("$NDK"/toolchains/llvm/prebuilt/*/bin)
JNI="$ROOT/build/android/jniLibs/arm64-v8a"
OUT="$ROOT/build/ort-min/student"
mkdir -p "$JNI"
cp "$OUT/libonnxruntime.stripped.so" "$JNI/libonnxruntime.so"
# Android loads the library from the installed native directory before opening the bridge.
"${TOOLCHAIN[0]}/clang" --target=aarch64-linux-android24 -Wall -Wextra -Werror -Oz -shared -fPIC \
  -I"$ORT_SRC/include/onnxruntime/core/session" "$ROOT/android/handwriting/reader.c" \
  -L"$JNI" -l:libonnxruntime.so -o "$JNI/libheocr_handwriting.so"
"${TOOLCHAIN[0]}/llvm-strip" "$JNI/libheocr_handwriting.so"
mkdir -p "$OUT/notices"
cp "$ORT_SRC/LICENSE" "$OUT/notices/onnxruntime-LICENSE.txt"
cp "$ORT_SRC/ThirdPartyNotices.txt" "$OUT/notices/onnxruntime-ThirdPartyNotices.txt"
