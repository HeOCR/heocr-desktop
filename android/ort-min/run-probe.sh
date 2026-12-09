#!/bin/bash
# Load the .ort models with a reduced libonnxruntime.so on a headless arm64 emulator, and time the handwriting model.
#   ANDROID_SDK=<sdk> AVD=<arm64 avd> android/ort-min/run-probe.sh <libonnxruntime.stripped.so> <dir with *.ort>
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
LIB="$1"; MODELS="$2"
: "${ANDROID_SDK:?set ANDROID_SDK}"; : "${AVD:?set AVD to an arm64 emulator image}"
NDK="$ANDROID_SDK/ndk/${NDK_VERSION:-30.0.16248370}"
CC="$(ls -d "$NDK"/toolchains/llvm/prebuilt/*/bin | head -1)/aarch64-linux-android24-clang"
ORT_INCLUDE="${ORT_SRC:?set ORT_SRC}/include/onnxruntime/core/session"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
cp "$LIB" "$WORK/libonnxruntime.so"
"$CC" -O2 -Wno-unused-result -I "$ORT_INCLUDE" -o "$WORK/probe" "$HERE/probe.c" -L "$WORK" -lonnxruntime
a="$ANDROID_SDK/platform-tools/adb"; port=5566; dev=emulator-$port
"$ANDROID_SDK/emulator/emulator" -avd "$AVD" -port $port -no-window -no-snapshot -read-only -no-audio -no-boot-anim \
  -gpu swiftshader_indirect > "$WORK/emulator.log" 2>&1 &
emu=$!
trap '"$a" -s $dev emu kill >/dev/null 2>&1 || kill $emu 2>/dev/null || true; wait $emu 2>/dev/null || true; rm -rf "$WORK"' EXIT
for _ in $(seq 150); do
  [ "$("$a" -s $dev shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)" = 1 ] && break
  kill -0 $emu; sleep 1
done
d=/data/local/tmp/ort-min
"$a" -s $dev shell mkdir -p $d
"$a" -s $dev push -q "$WORK/libonnxruntime.so" "$WORK/probe" $d/
models=""; for m in "$MODELS"/*.ort; do "$a" -s $dev push -q "$m" $d/; models="$models $d/$(basename "$m")"; done
"$a" -s $dev shell "chmod 755 $d/probe && LD_LIBRARY_PATH=$d $d/probe$models"
"$a" -s $dev shell rm -rf $d
