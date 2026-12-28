## Android and iPhone routing

Android defaults to **Print first**. A weak single-line print reading gets a second pass with the bundled INT8 graph (`handwriting_lines=True`). Choose **Off** in Reading settings to disable it. Saved preferences, including Off in 0.4.15, survive upgrades. The iPhone still starts with handwriting off. With HeOCR 0.4.16, **Handwriting first** additionally enables `--hw-auto-line` in Hebrew with the default Modern documents preset. HeOCR checks for a wide single-frame image with one text band and tries the mobile reader before print. An empty read or a failed attempt returns to ordinary OCR. Other presets and Hebrew + English keep the print-first fallback. Switching back restores the saved preference.

Both phones run offline with the same bridge, preprocessing and decoder. Each platform pins its own graph. They do not ship a page segmenter, Kraken, custom model loaders or the non-commercial bundle. The page path, mode and external model flags (`--hw-page-*`) and the NC flags (`--hw-nc`, `--hw-nc-bundle`, `--hw-nc-line`, `--hw-nc-half-char-lm`) are unavailable.

## Model

Android uses the **v1.4A QAT INT8 student**. HeOCR distilled a regular-stride convolutional front end and four visual transformer blocks from its v1.4A handwriting reader. A final 2,000 steps of quantization-aware training simulated activation and weight rounding while keeping the convolutional front end fixed. Each line uses the existing CTC beam decoder.

`pins.json` records the source INT8 ONNX graph (7,666,426 bytes) and the deployed ARM ORT graph (7,788,280 bytes). The Android graph must fit in 8,000,000 bytes. The existing reduced runtime supports all required operators. The iPhone retains the [mobile v1.0 graph](https://huggingface.co/HeOCR/heocr-reader-handwriting-mobile/tree/34df66cec5b8680cd4007e9de18044e84a60ab99) (8,054,968 bytes). Both models use Apache-2.0. See LICENSE and NOTICE.

On an API 35 ARM64 emulator with two virtual CPUs, native inference took 4.47 seconds per line at the median and 6.73 seconds at p95. This run used the v0.4.16 native libraries with the new graph, 20 warmup lines and 20 timed lines. Timings sum three width views and exclude preprocessing and beam decoding. Emulator load affects the result. Measure on a handset for device latency.

The released HeOCR decoder converts each line crop to Pillow grayscale and resizes it with bilinear sampling to height 64. The input is ink-high float32, and widths are aligned to four pixels and clamped to 4–2048. The decoder uses width scales `1.0`, `0.9`, `1.1` in that order, keeps the earlier scale on a confidence tie, and uses a CTC beam of 12 with top-k 8 and the pinned priors (`priors.json.gz` beside each platform's graph; heocr's own copy belongs to its desktop reader and may change). It converts the selected decode to logical text once.

The Android CI job builds ONNX Runtime 1.32.0 at the pinned revision with the student operator list. To reproduce the runtime locally, point `ORT_SRC` at that revision, set `ANDROID_SDK` to an SDK with NDK 30.0.16248370, and run `android/handwriting/build.sh` before `python scripts/prepare_android_heocr.py`. The latter stages the verified weights and notices alongside the reduced library and bridge. The runtime uses the C API on arm64 and leaves the photo detector on ncnn.

### A new reader

The full handwriting readers are about 47 MB. The phones take an INT8 student distilled from one, as an ONNX graph.

1. Convert it once, in an environment with `onnx`, `heocr` and the pinned ONNX Runtime:

   ```sh
   python scripts/convert_handwriting_reader.py student-int8.onnx --sha256 "$SHA256" --alphabet alphabet.json --out "$DIR"
   ```

   The script refuses a student with other characters than heocr's alphabet, an operator the apps' runtime lacks, more than 8,000,000 bytes, or output that differs from the source graph's.
2. Score `$DIR/reader.ort` itself on development data, with the decoder priors it will ship with. If those are new, replace `priors.json.gz` and its pin in the same change. Do not score the ONNX file in its place: at ONNX Runtime's default level it runs other kernels and gives slightly different scores. Do not convert again either: every conversion has another hash. Compare with the reader the app has now, with three views per line and with one, as whole pages are read.
3. If it is no worse, run `python scripts/convert_handwriting_reader.py --install "$DIR" --platform android ios`. It lists the files that still name the old reader. Update them, and the TRAIN control's output digest below.
4. The Android workflow checks the package and reads with it in the emulator. Run the iPhone smoke in the simulator, and the timing harness below on an arm64 emulator.

## Package checks

- `python scripts/check_android_handwriting_apk.py <apk>` verifies the APK's ORT graph, alphabet, priors and notices. The Android workflow checks both debug and release APKs against a 10,000,000-byte budget for the compressed handwriting payload, including the native libraries.
- For the local ARM64 emulator parity check, stage the approved TRAIN control's `smoke.json` and `smoke-lines/` under `android/tests/fixtures/handwriting-train/`, then run the Briefcase Android test build. Keep the control in local test storage and out of commits and release APKs.

The TRAIN control checks the original manifest and image hashes, all 60 CTC tensor shapes, finite scores and two digests. Use Pillow 13.0.0 and the pinned decoder. The emulator reproduced the same logical strings on consecutive passes. The desktop ARM64 output digest differed even with identical input tensors. Refresh the output digest from the Android ARM64 bridge and pinned decoder after checking repeatability.

1. In manifest order, call `line_pixels` at each of the three scales. Feed the contiguous little-endian float32 bytes into a single SHA-256 in order.
2. Decode each original image through the Android bridge and the released decoder. Hash the UTF-8 bytes of `json.dumps(texts, ensure_ascii=False, separators=(",", ":"))` for the ordered list of logical strings. Order them with `logical_left_to_right`, as the check does: the digest was recorded that way, though the app shows its lines in `logical_with_order`.

## Measure a candidate on an arm64 emulator

The timing harness loads the bridge and reduced ONNX Runtime library from a checksum-verified release APK. It checks the shipping pins, measures the bundled reader and optionally measures a second ARM ORT graph in a fresh process on the same emulator. It leaves the APK, its pins and installed apps unchanged.

Start a disposable arm64 emulator and use the serial shown by `adb devices`. Use the app's pinned HeOCR package on the host, the matching Android NDK and a local TRAIN smoke set. Each entry under `lines` needs a relative `image` path, the image's `sha256` and `split` set to `TRAIN`. The top-level `split` must also be `TRAIN`. Use trusted graphs and libraries only.

```sh
python scripts/benchmark_android_handwriting.py \
  --apk "$APK" --apk-sha256 "$APK_SHA256" --serial "$SERIAL" \
  --cc "$TOOLCHAIN/bin/aarch64-linux-android24-clang" \
  --manifest "$SMOKE/manifest.json" --candidate "$CANDIDATE/reader.ort"
```

The host prepares input tensors with the release preprocessing code. The harness sends those tensors, the models, two native libraries and a small executable to a fresh temporary directory on the emulator and removes them on exit. It sends no transcripts. The probe warms up on one complete pass, then times three passes by default. Each sample sums the three native calls for one line. The p50 and p95 are nearest-rank milliseconds across all timed lines. They exclude session startup, image preparation, file transfers and beam decoding. Compare runs with identical input hashes and similar host load. Emulator timings do not predict handset latency.
