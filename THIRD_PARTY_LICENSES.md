# Third-party components in HeOCR desktop

HeOCR desktop is Apache-2.0. This is every component its macOS app and Windows installer contain, with each one's licence. **All are permissive. None is copyleft.** The licence texts ship inside the app: Python packages carry theirs in their `*.dist-info` folders; Tesseract, Leptonica and the image libraries have theirs in `resources/licenses/`.

- **Audited:** 2026-11-18, on the macOS universal2 bundle (Briefcase 0.4.7, Python 3.12 support revision 13) and on the contents of the Windows x64 MSI built in CI (every PE file identified by its version resource; every licence text in the cabinet scanned for GPL terms).
- **Method:** each Python package's own licence metadata and files; each native library's licence from its vcpkg `copyright` file; `otool -L` / `dumpbin /dependents` on every executable we build, to check it links only to the OS.

## The pipeline

| Component | Version | Licence | Notes |
|---|---|---|---|
| heocr | [0.4.19](https://pypi.org/project/heocr/0.4.19/) from PyPI | Apache-2.0 | Its NOTICE ships in its `dist-info`. heocr's own audit of its dependencies: [THIRD_PARTY_LICENSES.md](https://github.com/HeOCR/heocr/blob/main/THIRD_PARTY_LICENSES.md) |
| pypdfium2 | 5.15.2 | Apache-2.0 or BSD-3-Clause | Bundles PDFium (BSD-3-Clause) with Abseil, Highway, AGG, Dragonbox, fast_float, FreeType (FTL), HarfBuzz (MIT), ICU (Unicode-3.0), Little CMS (MIT), libjpeg-turbo, OpenJPEG, libpng, libtiff, simdutf, zlib, Brotli, libyuv and LLVM libc pieces, all permissive; listed in heocr's audit |
| Pillow | 13.0.0 | MIT-CMU (HPND) | Bundles libjpeg-turbo, libtiff, libwebp, OpenJPEG, libpng, zlib-ng, FreeType (FTL), HarfBuzz, Little CMS, libavif, Brotli, liblzma (0BSD), libxcb/libXau (MIT); listed in heocr's audit |
| defusedxml | 0.7.1 | PSF-2.0 | |
| scan2word (rules and DOCX logic, re-implemented in Python) | n/a | MIT | By Boris Segal, a Project Ben-Yehuda volunteer: the Word export in פב"י format. Source code of this repository, not a bundled package |
| PP-OCRv5 mobile text detection (`ppocrv5_mobile_det.onnx`) | PaddlePaddle's ONNX release | Apache-2.0 | Inside the heocr wheel, with its LICENSE and NOTICE. Finds the text of photos. The mobile apps run the same weights converted to ncnn. |
| HeOCR orientation classifier (`orient-v1.onnx`) | v1 | Apache-2.0 | Inside the heocr wheel, with its NOTICE. The mobile apps run the same weights converted to ncnn. |
| UVDoc sheet flattener (`uvdoc_flat_int8.onnx`) | [Pinned release](https://huggingface.co/HeOCR/heocr-uvdoc-int8/tree/38c989780fa2738c9797c0b43f47287e4bd7638d), made from [tanguymagne/UVDoc](https://github.com/tanguymagne/UVDoc) at `4c9b82b5`, weights packed as int8 by HeOCR | MIT | Inside the heocr wheel (8.0 MB), with its LICENSE and NOTICE. Flattens curled or folded photographed sheets. Desktop only |
| HeOCR reading order v1 (`order.onnx`) | v1 | Apache-2.0 | Inside the heocr wheel (2.5 MB), with its NOTICE. Off by default; the app does not turn it on. Desktop only |
| HeOCR modern scan line reader | [Pinned release](https://huggingface.co/HeOCR/heocr-lines-modern/tree/9d25e1cbe2dcfea9a436e52e2617c31d744fcf8d) | Apache-2.0 | Inside the heocr wheel (16.9 MB). Its license, notice and training-text credits also ship under `resources/licenses`. Desktop only |
| HeOCR old, literary and pointed line reader | [Pinned v1.1](https://huggingface.co/HeOCR/heocr-reader-print/tree/b273382ed4cdfe4c8939ed9f3192dbf9f1c366af) | Apache-2.0 | Inside the heocr wheel (16.6 MB, int8), shared by the three named print modes on desktop. Its license, notice and training-text credits ship under `resources/licenses`. |
| HeOCR handwriting line reader | [Pinned release](https://huggingface.co/HeOCR/heocr-reader-handwriting/tree/72cf80e96d29636979009efa5e55132e67104677) | Apache-2.0 | Inside the heocr wheel (47.2 MB, int8), desktop only. The phone apps bundle a compact student. Its license and notice ship in `licenses/`. |
| onnxruntime | 1.23.2 | MIT | Runs the photo, orientation, flattening and line-reading models. Its `ThirdPartyNotices.txt` ships with it. Its conversion tools and its separate C library are removed by `scripts/prune_desktop_bundle.py`; the packages only those use (sympy, protobuf, flatbuffers, coloredlogs, packaging) are not installed. Microsoft's Windows build emits trace events by default; the app switches them off before any model is loaded (`engine.quiet_onnxruntime`). Desktop only |
| [ZXing-C++](https://github.com/zxing-cpp/zxing-cpp/tree/v2.3.0) | 2.3.0 | Apache-2.0 | Offline barcode protection for handwritten responses. See `licenses/zxing-cpp-LICENSE.txt`. |
| NumPy | 2.5.5 | BSD-3-Clause | Bundles OpenBLAS and LAPACK (BSD-3-Clause) with parts of GCC's runtime (GPL-3.0 with the GCC Runtime Library Exception, see below); its licence texts are in its `dist-info`. Desktop only |
| SciPy | 1.18.1 | BSD-3-Clause | heocr's `handwriting-lite` extra (manuscript pages, desktop only). Bundles OpenBLAS and parts of GCC's runtime like NumPy; its licence texts are in its `dist-info` |
| scikit-image | 0.26.0 | BSD-3-Clause | heocr's `handwriting-lite` extra, desktop only. Needs networkx (BSD-3-Clause 3.7), imageio (BSD-2-Clause 2.38.2), tifffile (BSD-3-Clause 2026.12.12), lazy_loader (BSD-3-Clause 0.6) and packaging (Apache-2.0 or BSD-2-Clause 26.4), all installed with their licence files |
| Shapely | 2.2.0 | BSD-3-Clause | heocr's `handwriting-lite` extra, desktop only. Its wheel carries GEOS 3.14.1 (LGPL-2.1) as separate shared libraries (`libgeos`, `libgeos_c`) under `shapely/.dylibs`, with `LICENSE_GEOS` in its `dist-info`; they are unmodified and replaceable |
| HeOCR handwriting line segmenter (ONNX) | [Pinned release](https://huggingface.co/HeOCR/heocr-seg-handwriting/tree/99ad4f5ccaf96cb28d7ade2f7b77a6d3d7cb6ca4) | Apache-2.0 | 5.1 MB, `heocr_seg_handwriting.onnx` in `resources/models`, checked against heocr's own pin by `scripts/assemble_resources.py`. Not in the heocr wheel; the desktop bundle carries it so manuscript pages read offline |

## OCR

| Component | Version | Licence | Notes |
|---|---|---|---|
| Tesseract OCR | 5.5.3 | Apache-2.0 | Built from the release tarball by `scripts/build_tesseract.py`: one static executable; no libcurl, no libarchive, no OpenMP, no training tools. Its `configs` folder ships with it |
| tessdata_best `heb` (`e12c65a`), tessdata_fast `eng` | 4.1.0 | Apache-2.0 | sha256 `dbaa827a…` and `7d4322bd…`, pinned in `tesseract/pins.json`: the files heocr's release gate ran with |
| HeOCR modern MEASURED (`modern_measured`) | v1.0 | Apache-2.0 | HeOCR/heocr-modern-measured, doi:10.5281/zenodo.24615080. Bundled with the model menu (`assemble_resources.py --models`) |
| heocr-tess-literature (`heocr_literature`) | v1.1 | Apache-2.0 | HeOCR/heocr-tess-literature @ccac0784, no DOI yet. Bundled with the model menu |
| heocr-tess-oldprint (`heocr_phist_measured`) | v1.2 | Apache-2.0 | HeOCR/heocr-tess-oldprint @57d1addb, no DOI yet. Bundled with the model menu |
| HeOCR Pointed MEASURED (`heocr_pointed`) | v1.0 | Apache-2.0 | HeOCR/heocr-pointed-measured, doi:10.5281/zenodo.24620184. Bundled with the model menu |
| Leptonica | 1.87.0 | Leptonica licence (BSD-2-Clause style) | Static, via vcpkg 2026.10.16 |
| libpng | 1.6.59 | PNG Reference Library License v2 | Static, inside Tesseract |
| zlib | 1.3.2 | zlib | Static, inside Tesseract |
| libjpeg-turbo | 3.2.0 | IJG, BSD-3-Clause and zlib | Static, inside Tesseract |
| libtiff | 4.7.2 | libtiff licence (BSD-style) | Static, inside Tesseract |
| liblzma (XZ Utils) | from vcpkg | 0BSD | Static, inside Tesseract (libtiff's LZMA codec) |
| giflib | 6.1.3 | MIT | Static, inside Tesseract |
| libwebp | 1.6.0 | BSD-3-Clause | Static, inside Tesseract |
| OpenJPEG | 2.5.4 | BSD-2-Clause | Static, inside Tesseract |
| libspng | from vcpkg | BSD-2-Clause | Static, inside Tesseract |

The four HeOCR models are fine-tunes of **Rivok Full** (`heb_rivok`, Copyright 2026 Rivok Labs, Apache-2.0), itself a derivative of the tessdata_best models (Copyright Google, Apache-2.0). Each model's NOTICE (credits for the training data, including CC BY-SA 4.0 labels) and LICENSE ship in the app as `licenses/heocr-model-<name>-NOTICE.txt` and `-LICENSE.txt`, pinned by sha256 with the weights in `tesseract/pins.json` (`heocr_models`).

heocr passes Tesseract PNG images only; Leptonica's other image libraries come with its vcpkg port.

## The window

| Component | Version | Licence | Platform |
|---|---|---|---|
| pywebview | 6.2.1 | BSD-3-Clause | both |
| bottle | 0.13.5 | MIT | both (a pywebview dependency; the app never starts its server) |
| proxy_tools | 0.1.0 | MIT | both |
| typing_extensions | 4.16.0 | PSF-2.0 | both |
| PyObjC (core, Cocoa, Quartz, WebKit, Security, UniformTypeIdentifiers) | 13.1 | MIT | macOS |
| pythonnet, clr_loader | 3.2.1, 0.3.1 | MIT | Windows |
| distlib launcher (`t64.exe`, the console-script stubs pip writes) | from pip | PSF-2.0 / MIT | Windows |
| cffi, pycparser | 2.1.1, 3.12 | MIT, BSD-3-Clause | Windows |
| Microsoft WebView2 SDK 1.0.3856.49 (`WebView2Loader.dll`, `Microsoft.Web.WebView2.Core.dll`, `.WinForms.dll`) | inside pywebview | BSD-3-Clause (its NuGet package's LICENSE.txt; its NOTICE lists ANTLR 3 and StringTemplate 4, both BSD-3-Clause) | Windows. Published by Microsoft as binaries. pywebview omits the texts, so the app ships them (`third_party/webview2/`). The WebView2 runtime itself is part of Windows 10 and 11 and is not bundled |

## Python

| Component | Licence | Notes |
|---|---|---|
| CPython 3.12 | PSF-2.0 | From Briefcase's support packages (macOS: Python-Apple-support; Windows: python.org's embeddable distribution). Its `LICENSE.txt` ships with it and lists the libraries below |
| OpenSSL 3 | Apache-2.0 | `_ssl`, `_hashlib`; the app never opens a connection |
| libffi | MIT | `ctypes` |
| SQLite | Public domain | |
| XZ Utils (liblzma) | 0BSD | |
| bzip2 | bzip2 licence (BSD-style) | |
| libmpdec | BSD-2-Clause | `decimal` |
| Expat | MIT | |
| Microsoft Visual C++ runtime (`vcruntime140*.dll`, `msvcp140*.dll`) | Microsoft redistributable | Windows only, not modified. `vcruntime140*.dll` ships with every python.org Windows Python; `msvcp140.dll` and `msvcp140_1.dll`, which onnxruntime needs, are copied from Visual Studio's redistributable folder by the build |

On macOS the app removes the parts of Python it never uses: Tcl/Tk, curses (ncurses), IDLE and the test suite (`cleanup_paths` in `pyproject.toml`). Python's `readline` module links to macOS's own libedit.

## Copyleft words found, and why none apply

- **FreeType** (inside PDFium and Pillow) is dual-licensed; its FTL applies, not the GPLv2 alternative.
- **pypdfium2** ships `BUILD_LICENSES/cibw_musl/libgcc_and_libstdc++.txt` (GCC's licence with the Runtime Library Exception) in every wheel; it applies to its musl-Linux builds, not to the macOS or Windows binaries, and the exception allows use in non-GPL programs anyway.
- **NumPy**'s OpenBLAS contains parts of GCC's runtime library, under GPL-3.0 **with the GCC Runtime Library Exception 3.1**. The exception allows use in programs under any licence, so it puts no condition on the app.
- **Microsoft's WebView2 NOTICE** carries Microsoft's standard sentence about LGPL libraries; the components it lists are BSD-3-Clause.

## Not bundled, on purpose

- **LibreOffice** (MPL-2.0), which heocr can use for DOC, RTF, ODT, XLS, ODS, PPT and ODP. The app turns conversion off and says so for those files.
- **HeOCR's trained models.** Both apps use the stock Tesseract `heb` model selected explicitly.

## Acknowledgements the licences ask for

FreeType (inside PDFium and Pillow):

> Portions of this software are copyright © 2025 The FreeType Project (www.freetype.org). All rights reserved.

## App typefaces

The desktop and Android apps embed these WOFF2 subsets in their stylesheets and
ship the corresponding SIL Open Font License 1.1 texts in their resources.

| Font | Weights in the design | Licence text in the source tree |
|---|---|---|
| Noto Sans Hebrew | 400, 500, 700 | `third_party/fonts/OFL-NotoSansHebrew.txt` |
| JetBrains Mono | 500, 700 | `third_party/fonts/OFL-JetBrainsMono.txt` |

## Android app

The Android beta packages the Python code from the hash-pinned [heocr 0.4.19 wheel](https://pypi.org/project/heocr/0.4.19/). Tesseract reads scans and recognizes the photo text. Android runs the released PP-OCRv5 detector and orientation classifier with ncnn. The build verifies the original ONNX files and converts them at full precision with pinned pnnx. Android can also read weak single-line images with a compact handwriting reader and reduced ONNX Runtime. The modern and older print line readers, order network and UVDoc remain desktop features. It also bundles the pinned stock Hebrew and English and HeOCR old-print, literature and pointed Tesseract models (Apache-2.0 with bundled licence and NOTICE files). It builds Pillow for Android with `scripts/build_pillow_android.py`.

The Android build bundles these components:

| Component | Version | Licence | Notes |
|---|---|---|---|
| Tencent ncnn CPU | 20261020 | BSD-3-Clause | ARM64 library from the versioned, SHA-256-pinned Android release archive. Its license ships in the app. pnnx is a build tool only. |
| HeOCR Android handwriting reader | v1.4A QAT student | Apache-2.0 | Bundled INT8 weights distilled from the HeOCR v1.4A handwriting reader with quantization-aware fine-tuning. The model's license and attribution ship in the app. |
| ONNX Runtime CPU | 1.32.0 | MIT | Reduced arm64 build from the pinned source revision. The license and third-party notices ship in the app. |
| AndroidX CameraX | 1.5.3 | Apache-2.0 | Camera2, lifecycle, view and core for private document capture. AndroidX leaves the camera and flash access to Android. |
| AndroidX ExifInterface | 1.4.2 | Apache-2.0 | Normalizes the camera photo orientation before cropping. |
| Chaquopy runtime | 17.2.0 | MIT | Python on Android, from Maven Central (Briefcase's Android template) |
| CPython | 3.13 | PSF-2.0 | Chaquopy's Android interpreter and standard library |
| NumPy | 2.5.5 | BSD-3-Clause | Built from the pinned NumPy source with its internal C BLAS/LAPACK fallback. Includes the vendored source notices from NumPy. |
| NDK LLVM libc++ | 18.0.3 | Apache-2.0 with LLVM exceptions | Bundled by the NumPy Android wheel; the build copies the NDK notices into the app. |
| Arimo Regular | 1.31 | Apache-2.0 | Unmodified ChromeOS Croscore font. Android PDFium uses it as a Helvetica substitute so it can read unembedded Hebrew and Latin glyphs. The font and its notices are bundled. |
| Toga (toga-core, toga-android) | 0.5.7 | BSD-3-Clause | The native shell |
| cpu_features (ndk_compat) | 0.11.0 | Apache-2.0 | Static, inside the Android Tesseract (its CPU detection) |


## iOS app

The iPhone app uses the same pinned HeOCR engine and traineddata as Android. It runs
Tesseract in-process, uses ncnn for the two mobile photo models, and offers the optional v1.2 handwriting student with a reduced ONNX Runtime. It includes the typefaces above
and bundles the following iOS components.

| Component | Version | Licence | Origin |
|---|---|---|---|
| Tencent ncnn CPU | 20261020 | BSD-3-Clause | Compiled from the SHA-256-pinned source with the C API. The framework and its licence are bundled. |
| HeOCR mobile handwriting reader | v1.2 student | Apache-2.0 | The v1.2 student graph and attribution pinned under `ios/handwriting/`. |
| ONNX Runtime CPU | 1.32.0 | MIT | Reduced device and simulator frameworks built from the Android runtime's pinned source and operator list. The licence and third-party notices ship in the app. |
| Tesseract and Leptonica | 5.5.3 and 1.87.0 | Apache-2.0 and BSD-style | Compiled from the pinned source archives by `scripts/build_ios_tesseract.py`, with image codecs, archives and curl disabled. Both notices ship in the app. |
| pypdfium2 and PDFium | 5.15.2 and 159.0.8152.0 | Apache-2.0 OR BSD-3-Clause for pypdfium2; BSD-3-Clause and bundled notices for PDFium | Released Python bindings and the hash-pinned device and simulator frameworks from [PDFium binaries](https://github.com/bblanchon/pdfium-binaries/releases/tag/chromium%2F8152). The framework archive’s third-party licences ship in the app. |
| CPython | 3.13 | PSF-2.0 | Briefcase's BeeWare iOS support package, including its dependency notices. |
| Toga and Rubicon-ObjC | 0.5.7 | BSD-3-Clause | The native shell and Objective-C bridge. |
| Pillow | 13.0.0 | HPND/MIT-CMU | Platform wheels from PyPI, with included image library notices. |
| NumPy | 2.5.2.post1 | BSD-3-Clause | Hash-pinned BeeWare device and simulator wheels, including their bundled library notices. |
| FontTools | 4.69.1 | MIT | Toga’s font metadata support. |
