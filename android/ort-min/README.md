# Reduced onnxruntime for Android (prototype)

The Android app runs its photo models with ncnn and has no onnxruntime, so heocr's ONNX line readers stay desktop
features. The stock `onnxruntime-android` 1.32.0 library for arm64 is 36.3 MB (13.7 MB compressed). This recipe builds
onnxruntime with only the kernels heocr's models use. It is a size prototype; the app does not use it yet.

## Operator lists

`configs/*.required_operators_and_types.config` come from the heocr 0.4.8.4 wheel's models (`heocr/models_data/`),
converted to ORT format with onnxruntime 1.32.0:

```sh
python -m onnxruntime.tools.convert_onnx_models_to_ort <dir of .onnx> --optimization_style Fixed --enable_type_reduction
```

- `union`: `heocr_lines_handwriting`, `heocr_lines_modern`, `order`, `orient-v1`, `uvdoc_flat_int8`.
- `hw`: `heocr_lines_handwriting` only.

The minimal build reads only `.ort` models, and they must be converted with the same onnxruntime version. A new model
version (for example a new handwriting reader) needs its config regenerated if its operators change.

## Build and probe

Needs the Android SDK with NDK 30.0.16248370 (`sdkmanager 'ndk;30.0.16248370'`), CMake, Ninja and an onnxruntime
`v1.32.0` checkout with submodules.

```sh
ANDROID_SDK=... ORT_SRC=... android/ort-min/build.sh union
ANDROID_SDK=... ORT_SRC=... AVD=... android/ort-min/run-probe.sh build/ort-min/union/libonnxruntime.stripped.so <dir of .ort>
```

## Results (2026-12-09)

| Build | Stripped | gzip -9 |
| --- | --- | --- |
| Stock `onnxruntime-android` 1.32.0, arm64 | 36,307,784 B | 13,713,483 B |
| `union` | 2,839,984 B | 1,140,160 B |
| `union`, `--no_kleidiai` | 2,672,224 B | 1,068,455 B |

On an arm64 emulator (Apple silicon host), the `--no_kleidiai` build loaded and ran the handwriting, modern, order and
orient models. The handwriting reader on one thread took 0.27 s for a 64×512 line and 0.68 s for a 64×1024 line.
Two emulator-only caveats:

- The KleidiAI build stops with SIGILL at `rdsvl`. The emulator's CPU lists SME, but the host's hypervisor does not
  run SME in the guest. Phones decide at run time from what their CPU actually supports.
- `uvdoc_flat_int8` needs `NhwcFusedConv`, which only the KleidiAI build has.

The handwriting model itself (47.4 MB int8, 43.8 MB compressed) is what keeps it off the phone. A distilled model of
about 8 MB plus this runtime would add about 9 MB to the APK.
