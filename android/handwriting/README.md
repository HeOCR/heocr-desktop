The Android app can try a compact CPU reader when the print engine returns a weak result for a single line. Enable Handwriting in Reading settings. The option starts off and is available only in builds that package the reader.

The committed ORT graph is an Android export of an INT8 CTC student distilled from HeOCR's G1 v1.1 reader. `pins.json` records the graph, its ONNX source and the decoder assets from the released HeOCR wheel. The model is distributed under Apache-2.0. See LICENSE and NOTICE.

The Android CI job builds ONNX Runtime 1.32.0 at the pinned revision with the student operator list. To reproduce the runtime locally, point `ORT_SRC` at that revision, set `ANDROID_SDK` to an SDK with NDK 30.0.16248370, and run `android/handwriting/build.sh` before `python scripts/prepare_android_heocr.py`. The latter stages the verified weights and notices alongside the reduced library and bridge. The runtime uses the C API on arm64 and leaves the photo detector on ncnn.

For a model update, convert the new graph with the pinned ORT version. Set `ORT_CONVERT_ONNX_MODELS_TO_ORT_OPTIMIZATION_LEVEL=basic` and pass `--target_platform arm --optimization_style Fixed --enable_type_reduction`. Update the graph hash and operator list together. Compare the deployed ORT graph on development data and run the on-device handwriting check before switching the model pin.
