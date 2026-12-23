# Table models on Android and iPhone

## Scan-table detector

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

### Making the graph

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

### Checks

The bridge with this graph (built against ONNX Runtime 1.32.0 on an arm64 Mac) gave the same tables, scores and boxes
as heocr 0.4.16 with the ONNX file, to the last digit, on 40 real scanned pages and 41 invented ones:

- 40 pages from two public-domain scans of US Statistical Abstracts (1902, 1914, archive.org). heocr found 25
  tables on 25 pages; centre probabilities and box outputs matched exactly.
- 41 invented pages (ruled and partly ruled tables, prose, a blank page); link logits for invented pairs matched too.

A `basic` graph keeps the int8 steps unfused. On the real pages it differed by up to 0.044 in centre probability and
found one more table, scoring 0.254 against heocr's 0.25 threshold. `android/tests/test_tables.py` checks the APK's
detector on an invented ruled table against the desktop result. The iPhone smoke runs the graph through the bridge.

## Table cell reader

heocr reads the cells of tables on modern scans with its own line reader, heocr-reader-table (v1.0 from 0.4.17, v1.2
from 0.4.23; `heocr.ocr.crnn.table_document`). On the desktop it is a 16.9 MB download on first use; it is not in heocr's wheel.
The phones cannot download it, so both apps bundle `table_reader.ort`, an ORT-format copy with the released float16
weights, and run it through the same reduced runtime and bridge as the detector.

- `src/heocr_mobile/tables.py` (`configure_reader`) hands heocr this reader in place of the download, where heocr
  would read a table with it: OCR with HeOCR's modern model and the line reader on. Which tables, and what is done
  with the readings, stay heocr's. The graph opens once, on the first such table.
- `pins.json` (`table_reader`) ties the graph to the released ONNX file (`source_onnx_sha256`, Hugging Face revision
  `source_revision`) and holds what heocr reads from the ONNX metadata (alphabet, height, minimum confidence), which
  the bridge does not expose. `tests/test_mobile_tables.py` checks those against the graph's own metadata.
- With an older heocr (0.4.16 has no cell reader) or another released reader, the phones leave heocr as it is and the
  page reader reads the cells, as on a desktop without the download.
- `table_reader-LICENSE.txt`, `-NOTICE.txt` and `-CREDITS.txt` come from the model's Hugging Face revision; the apps
  show them as `table-reader-*.txt`.

### Making the graph

```bash
ORT_CONVERT_ONNX_MODELS_TO_ORT_OPTIMIZATION_LEVEL=disable python -m onnxruntime.tools.convert_onnx_models_to_ort \
  --target_platform arm --optimization_style Fixed --enable_type_reduction <directory with the released ONNX file>
```

with ONNX Runtime 1.32.0. Rename `<name>.disable.ort` to `table_reader.ort`, update `table_reader.model_sha256`, and
regenerate the runtime config as for the detector. The `disable` level keeps the float16 weights and the casts the
released graph has; every higher level folds them into float32 constants and doubles the file (33.9 MB). The phones'
bridge opens every graph with optimizations off.

### Size

`table_reader.ort` is 17,062,016 bytes, 15.6 MB compressed. `scripts/check_android_handwriting_apk.py` fails an APK
whose copy is over 16,000,000 bytes compressed. The runtime grows by the kernels the reader adds (float16 `Cast`,
`Split`, `Sqrt`, `Squeeze`, int64 `Slice`).

An int8 copy (dynamic quantization of the MatMuls, 11.6 MB) was not taken: on the same 1,743 desktop cells as below it
changed the text of 58 (3.3%), 52 of them by crossing the reader's 0.94 confidence gate.

### Checks

v1.2 has the operators and types of v1.0, so the runtime config is unchanged. Its `table_reader.ort` on ONNX Runtime
1.32.0 against the released ONNX file on the desktop app's 1.23.2 (Python on an arm64 Mac, not the bridge): the same
best path on 61 of 61 invented cell images, largest logit difference 2.7e-5. The v1.0 graph had the fuller check below,
which was not repeated for v1.2.

The bridge with v1.0's `table_reader.ort` (ONNX Runtime 1.32.0, arm64 Mac) against heocr 0.4.17 on the desktop app's
ONNX Runtime 1.23.2 with the released ONNX file, on every cell heocr's table path sent to the reader:

| Pages | Cells read | Same text | Below the 0.94 gate on both | Largest logit difference |
| --- | --- | --- | --- | --- |
| 22 public-domain scans of a US Statistical Abstract (archive.org, `statisticalabstr0000vari_f5i2`, n400–n421; 20 with tables) | 9,037 | 9,037 | 1,484 | 4.1e-5 |
| 12 invented Hebrew tables (made-up stock lists, four fonts, ruled and unruled; 11 with tables) | 1,053 | 1,053 | 94 | 3.3e-5 |

Same text includes the same cells falling below the gate (heocr then keeps Tesseract's reading). The int8 trial above
used the first 1,743 public-domain cells.

`android/tests/test_tables.py` checks the APK's reader on one invented Hebrew cell against the desktop's reading.
