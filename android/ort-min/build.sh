#!/bin/bash
# Reduced-operator onnxruntime for Android arm64: only the kernels the listed models use (README.md).
#   ANDROID_SDK=<sdk> ORT_SRC=<onnxruntime checkout at v1.32.0> android/ort-min/build.sh [union|hw] [extra build.py flags...]
# Output: build/ort-min/<config>/MinSizeRel/libonnxruntime.so and a stripped copy, with its size.
set -euo pipefail
CONFIG="${1:-union}"; shift || true
HERE="$(cd "$(dirname "$0")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
: "${ANDROID_SDK:?set ANDROID_SDK to the Android SDK}"
: "${ORT_SRC:?set ORT_SRC to an onnxruntime v1.32.0 checkout (with submodules)}"
NDK="$ANDROID_SDK/ndk/${NDK_VERSION:-30.0.16248370}"
OUT="$ROOT/build/ort-min/$CONFIG"
cd "$ORT_SRC"
"${PYTHON:-python3}" tools/ci_build/build.py --build_dir "$OUT" --config MinSizeRel --update --build \
  --android --android_abi arm64-v8a --android_api 24 --android_sdk_path "$ANDROID_SDK" --android_ndk_path "$NDK" \
  --cmake_generator Ninja --parallel "${JOBS:-2}" --skip_tests --build_shared_lib \
  --minimal_build --disable_ml_ops --disable_exceptions --disable_rtti \
  --include_ops_by_config "$HERE/configs/$CONFIG.required_operators_and_types.config" --enable_reduced_operator_type_support "$@"
SO="$OUT/MinSizeRel/libonnxruntime.so"
STRIP="$(ls -d "$NDK"/toolchains/llvm/prebuilt/*/bin | head -1)/llvm-strip"
"$STRIP" -o "$OUT/libonnxruntime.stripped.so" "$SO"
echo "stripped $(wc -c < "$OUT/libonnxruntime.stripped.so" | tr -d ' ') bytes, gzip -9 $(gzip -9 -c "$OUT/libonnxruntime.stripped.so" | wc -c | tr -d ' ')"
