# Scan-table detector on Android and iPhone

heocr finds tables on scanned pages with a small detector, `heocr/models_data/scan_tables.onnx`
(heocr-scan-table-detector v1.3, 258 kB, int8). Neither phone has Python ONNX Runtime. Both apps run this
directory's ORT-format copy, `scan_tables.ort`, with the reduced ONNX Runtime and the native bridge that also run
the handwriting reader (`android/handwriting/reader.c`, `heocr_ort_run`). The same graph ships in both apps.

- `src/heocr_mobile/tables.py` serves `heocr.pdf.scantables` from this graph. The released `scan_tables.onnx` stays
  in the mobile wheel, so heocr's own pin check (`scantables.available()`) still holds.
- `pins.json` ties the graph to the ONNX file it came from (`source_onnx_sha256`, `name`). When the app's heocr pin
  ships another detector, the phones turn the detector off until a matching graph is added here, and
  `tests/test_mobile_tables.py` fails until then.
- heocr does not use the detector on camera photos or on straightened pages. On the phones it helps PDFs and scans
  that are opened or shared into the app.

## Making the graph

Convert the released ONNX file with ONNX Runtime 1.32.0. Use the `extended` level, not the handwriting reader's
`basic`: it fuses the int8 convolutions (QLinearConv) as the desktop runtime does, so the phones get the same scores.

```bash
ORT_CONVERT_ONNX_MODELS_TO_ORT_OPTIMIZATION_LEVEL=extended python -m onnxruntime.tools.convert_onnx_models_to_ort \
  --target_platform arm --optimization_style Fixed --enable_type_reduction <directory with scan_tables.onnx>
```

Rename `scan_tables.extended.ort` to `scan_tables.ort` and update `model_sha256` in `pins.json`. Regenerate
`android/ort-min/configs/student.required_operators_and_types.config` from this graph and both handwriting graphs
(`onnxruntime.tools.ort_format_model.create_config_from_models`, with type reduction), because both apps build their
runtime from it.

## Checks

The bridge with this graph (built against ONNX Runtime 1.32.0 on an arm64 Mac) gave the same tables, scores and boxes
as heocr 0.4.16 with the ONNX file, to the last digit, on 40 real scanned pages and 41 invented ones:

- 40 pages from two public-domain scans of US Statistical Abstracts (1902, 1914, archive.org). heocr found 25
  tables on 25 pages; centre probabilities and box outputs matched exactly.
- 41 invented pages (ruled and partly ruled tables, prose, a blank page); link logits for invented pairs matched too.

A `basic` graph keeps the int8 steps unfused. On the real pages it differed by up to 0.044 in centre probability and
found one more table, scoring 0.254 against heocr's 0.25 threshold. `android/tests/test_tables.py` checks the APK's
detector on an invented ruled table against the desktop result. The iPhone smoke runs the graph through the bridge.
