## Android and iPhone routing

Handwriting starts off. **Print first** keeps the existing opt-in fallback for weak readings (`handwriting_lines=True`). Previously saved choices keep their meaning. With HeOCR 0.4.16, **Handwriting first** additionally enables `--hw-auto-line` in Hebrew with the default Modern documents preset. HeOCR checks for a wide single-frame image with one text band and tries the mobile reader before print. An empty read or a failed attempt returns to ordinary OCR. Other presets and Hebrew + English keep the print-first fallback. Switching back restores the saved preference.

Both phones use the same offline line graph. They do not ship a page segmenter, Kraken, custom model loaders or the non-commercial bundle. The page path, mode and external model flags (`--hw-page-*`) and the NC flags (`--hw-nc`, `--hw-nc-bundle`, `--hw-nc-line`, `--hw-nc-half-char-lm`) are unavailable.

## Model

The Android ORT graph uses the same INT8 CTC student as [HeOCR handwriting mobile v1.0](https://huggingface.co/HeOCR/heocr-reader-handwriting-mobile/tree/34df66cec5b8680cd4007e9de18044e84a60ab99), distilled from the HeOCR v1.2 handwriting reader and adapted with screened Pinkas training lines. `pins.json` records the graph, its ONNX source and the decoder assets from the released HeOCR wheel. The INT8 ONNX weighs 7,933,178 bytes. The Android ORT export weighs 8,054,968 bytes. The model is distributed under Apache-2.0. See LICENSE and NOTICE.

The released HeOCR decoder converts each line crop to Pillow grayscale and resizes it with bilinear sampling to height 64. The input is ink-high float32, and widths are aligned to four pixels and clamped to 4–2048. The decoder uses width scales `1.0`, `0.9`, `1.1` in that order, keeps the earlier scale on a confidence tie, and uses a CTC beam of 12 with top-k 8 and the pinned priors. It converts the selected decode to logical text once.

The Android CI job builds ONNX Runtime 1.32.0 at the pinned revision with the student operator list. To reproduce the runtime locally, point `ORT_SRC` at that revision, set `ANDROID_SDK` to an SDK with NDK 30.0.16248370, and run `android/handwriting/build.sh` before `python scripts/prepare_android_heocr.py`. The latter stages the verified weights and notices alongside the reduced library and bridge. The runtime uses the C API on arm64 and leaves the photo detector on ncnn.

For a model update, convert the new graph with the pinned ORT version. Set `ORT_CONVERT_ONNX_MODELS_TO_ORT_OPTIMIZATION_LEVEL=basic` and pass `--target_platform arm --optimization_style Fixed --enable_type_reduction`. Update the graph hash and operator list together. Compare the deployed ORT graph on development data and run the on-device handwriting check before switching the model pin.

## Package checks

- `python scripts/check_android_handwriting_apk.py <apk>` verifies the APK's ORT graph, alphabet, priors and notices. The Android workflow checks both debug and release APKs against a 10,000,000-byte budget for the compressed handwriting payload, including the native libraries.
- For the local ARM64 emulator parity check, stage the approved TRAIN control's `smoke.json` and `smoke-lines/` under `android/tests/fixtures/handwriting-train/`, then run the Briefcase Android test build. The check pins the manifest, asserts 20 logical decodes and all 60 input and output shapes, and reports input tensor digest matches. Keep the control in local test storage and out of commits and release APKs.
