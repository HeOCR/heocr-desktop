## Android and iPhone routing

Android 0.4.16 defaults to **Print first**. A weak single-line print reading gets a second pass with the bundled INT8 graph (`handwriting_lines=True`). Choose **Off** in Reading settings to disable it. Saved preferences, including Off in 0.4.15, survive upgrades. The iPhone still starts with handwriting off. With HeOCR 0.4.16, **Handwriting first** additionally enables `--hw-auto-line` in Hebrew with the default Modern documents preset. HeOCR checks for a wide single-frame image with one text band and tries the mobile reader before print. An empty read or a failed attempt returns to ordinary OCR. Other presets and Hebrew + English keep the print-first fallback. Switching back restores the saved preference.

Both phones run offline with the same bridge, preprocessing and decoder. Each platform pins its own graph. They do not ship a page segmenter, Kraken, custom model loaders or the non-commercial bundle. The page path, mode and external model flags (`--hw-page-*`) and the NC flags (`--hw-nc`, `--hw-nc-bundle`, `--hw-nc-line`, `--hw-nc-half-char-lm`) are unavailable.

## Model

Android uses the **regular-stride INT8 student**. It comes from [HeOCR handwriting mobile v1.0](https://huggingface.co/HeOCR/heocr-reader-handwriting-mobile/tree/34df66cec5b8680cd4007e9de18044e84a60ab99), distilled from the v1.2 handwriting reader and adapted with screened training lines. The [compression recipe](https://github.com/HeOCR/heocr-compute/tree/1ce8abaee4b34167e4cdbddee6b8e262d87bd213/experiments/handwriting/mobile_ladder) reduces the last two visual blocks to 256 channels and the sequence feed-forward layers to width 512. The horizontal pooling factors stay 2, 2, 1. The reduced runtime needs the same operators as before.

`pins.json` records the INT8 ONNX source (6,752,378 bytes), ARM ORT graph (6,874,224 bytes) and decoder assets. This saves 1,180,744 bytes of uncompressed weights. The iPhone keeps the original mobile v1.0 graph (8,054,968 bytes). Both models are Apache-2.0. See LICENSE and NOTICE.

The released HeOCR decoder converts each line crop to Pillow grayscale and resizes it with bilinear sampling to height 64. The input is ink-high float32, and widths are aligned to four pixels and clamped to 4–2048. The decoder uses width scales `1.0`, `0.9`, `1.1` in that order, keeps the earlier scale on a confidence tie, and uses a CTC beam of 12 with top-k 8 and the pinned priors. It converts the selected decode to logical text once.

The Android CI job builds ONNX Runtime 1.32.0 at the pinned revision with the student operator list. To reproduce the runtime locally, point `ORT_SRC` at that revision, set `ANDROID_SDK` to an SDK with NDK 30.0.16248370, and run `android/handwriting/build.sh` before `python scripts/prepare_android_heocr.py`. The latter stages the verified weights and notices alongside the reduced library and bridge. The runtime uses the C API on arm64 and leaves the photo detector on ncnn.

For a model update, convert the new graph with the pinned ORT version. Set `ORT_CONVERT_ONNX_MODELS_TO_ORT_OPTIMIZATION_LEVEL=basic` and pass `--target_platform arm --optimization_style Fixed --enable_type_reduction`. Update the graph hash and operator list together. Compare the deployed ORT graph on development data and run the on-device handwriting check before switching the model pin.

## Package checks

- `python scripts/check_android_handwriting_apk.py <apk>` verifies the APK's ORT graph, alphabet, priors and notices. The Android workflow checks both debug and release APKs against a 10,000,000-byte budget for the compressed handwriting payload, including the native libraries.
- For the local ARM64 emulator parity check, stage the approved TRAIN control's `smoke.json` and `smoke-lines/` under `android/tests/fixtures/handwriting-train/`, then run the Briefcase Android test build. Keep the control in local test storage and out of commits and release APKs.

The original TRAIN control predates the reduced graph and Android's Pillow 13 bilinear rounding. The test checks the original manifest and image hashes, all 60 CTC tensor shapes, finite scores and two host digests. Reproduce them with Pillow 13.0.0, ONNX Runtime 1.32.0 CPU and HeOCR's `HandwritingLineReader` using this directory's graph and the wheel's pinned decoder assets.

1. In manifest order, call `line_pixels` at each of the three scales. Feed the contiguous little-endian float32 bytes into a single SHA-256 in order.
2. Decode each original image with `reader.read`. Hash the UTF-8 bytes of `json.dumps(texts, ensure_ascii=False, separators=(",", ":"))` for the ordered list of logical strings.
