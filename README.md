# HeOCR for the desktop

**Drop in a PDF, a Word file or an image, and get its Hebrew text out, with its headings, paragraphs and tables.** For macOS and Windows. Free and open source (Apache-2.0).

**Works offline.** Documents stay on this computer. On launch the desktop app can check GitHub for a newer release. Turn this off in About. There is no telemetry.

It is a window around [heocr](https://github.com/HeOCR/heocr), HeOCR's open pipeline for Hebrew documents, with Tesseract OCR and its Hebrew model built in.

> Status: built with heocr 0.4.28. Release builds bundle HeOCR's four models, chosen from the model menu: Modern documents (the default), Literature, Old print and Pointed; Automatic is in the menu as experimental. Automatic can use the matching line reader on eligible pages. Word export uses the same headings and tables shown in the reading. The desktop bundle includes both line readers for offline use.

## What it does

- **Opens** PDF, Word (DOCX), and images (PNG, JPEG, TIFF; also GIF, BMP, WebP, JPEG 2000), plus Excel (XLSX), PowerPoint (PPTX) and saved web pages (HTML). Drag a file into the window, or use **Open file…**. The format is decided from the file's content, not its name.
  - With the current engine pin, **older Word files (.doc), RTF and OpenDocument** need LibreOffice to convert, which the app does not include (its licence is copyleft). The app says so, and asks you to save the file as DOCX or PDF.
  - With the combined readers in HeOCR 0.4.33, choose or drop **EPUB books**, **saved web pages** (HTML, HTM, MHTML, MHT) and **saved email** (EML, Outlook MSG). Attachments are listed at the end. Save an attachment separately to read it.
  - With that engine on macOS, **DOC and RTF** also open as plain text through the sandboxed system reader. Pictures and the structure of tables, notes and fields are unavailable. Save as DOCX in Word or LibreOffice for a fuller reading.
- **Shows** the text right to left where it is Hebrew and left to right where it is English, with headings, paragraphs, lists and tables. Three views: formatted, plain text, and Markdown.
- **Says how it was read:**
  - from the PDF's own text layer, when it can be trusted;
  - by OCR, for scans and photos;
  - from the document file itself, for Word, Excel and PowerPoint.
  It also says when parts could not be read (details in the JSON record), and marks OCR text as a reading that may have mistakes.
- **Copies** the text, or **saves** it as Word (`.docx`), `.txt`, `.md` (Markdown, tables kept) or `.json` (heocr's full `heocr_document.v1` record).
- **Progress:** page by page for long PDFs, with Cancel.
- **Language:** Hebrew or English, following your system, with a toggle.

## Download

Not yet. Releases will be on [heocr.github.io](https://heocr.github.io) and on this repository's Releases page:
- **macOS** 13 or later, one app for Apple silicon and Intel: a signed and notarized DMG.
- **Windows** 10 and 11, 64-bit: an MSI installer.

## Privacy

OCR works without a connection. The optional update check is on by default. It makes one anonymous GET to GitHub’s [latest desktop release](https://api.github.com/repos/HeOCR/heocr-desktop/releases/latest) at most once per 24 hours, even if the request fails. GitHub sees ordinary network information such as the IP address. No identifier, installed version, filename or document data is sent. Click Download installer or What’s new to open the official GitHub link in your browser. A computer still on 0.3.0 needs one manual upgrade to get the notice.

The app separates document handling from this check.
- the window is one page passed to the system web view as a string, with a content security policy that lets it load nothing (`default-src 'none'`, `connect-src 'none'`);
- the app's own process refuses every network connection except to itself (`engine.install_offline_guard`); a library that tried to connect would fail instead of sending anything;
- heocr's optional model download is never called; OCR uses bundled models or a locally verified [model update](docs/model-updates.md). Downloads require approval unless you choose Always download;
- the app keeps language and update preferences, the last check time and public release metadata locally. The fixed update request uses system curl, outside the offline engine.

Only when you press Send in Report a problem does system curl send the message, optional reply address, random report ID and displayed technical details over HTTPS. No document text, filename or path is added. The ID stays in memory through retries and edits until delivery is confirmed.

## Inside

| Part | Version | Licence |
|---|---|---|
| [heocr](https://github.com/HeOCR/heocr) | [0.4.28](https://pypi.org/project/heocr/0.4.28/), with the photo text detector, the photo sheet flattener, the modern scan line reader and the handwriting line reader | Apache-2.0 |
| onnxruntime, NumPy | 1.23.2, 2.5.5: heocr reads photos with them. onnxruntime's Windows trace events are switched off | MIT, BSD-3-Clause |
| [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) | 5.5.3, built from source in CI by `scripts/build_tesseract.py`: static, without network code (no libcurl, no libarchive) | Apache-2.0 |
| Leptonica and image libraries | 1.87.0, via vcpkg `2026.10.16` | BSD-style, see the list |
| OCR models | `heb` from [tessdata_best](https://github.com/tesseract-ocr/tessdata_best) 4.1.0 (`e12c65a`) and `eng` from [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) 4.1.0 (for heocr's second reading of numbers): exactly the files heocr's release gate ran with, pinned by sha256 in `tesseract/pins.json` | Apache-2.0 |
| pypdfium2 / PDFium, Pillow, defusedxml | 5.15.2, 13.0.0, 0.7.1: the versions heocr's gate ran with | Apache-2.0/BSD-3, MIT-CMU, PSF |
| [pywebview](https://pywebview.flowrl.com) | 6.2.1: the system's own web view (WebKit on macOS, WebView2 on Windows) | BSD-3-Clause |
| Python | 3.12, from Briefcase's support packages | PSF |

Every bundled component is permissive; none is copyleft. The full list, with each component's licence, is in [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md) and in the app's About box. Licence texts ship inside the app.

### Why pywebview inside Briefcase

[Briefcase](https://briefcase.readthedocs.io) builds a signed, notarizable macOS app and a Windows MSI from one Python codebase, which matters because heocr is Python. For the window, Toga (Briefcase's own toolkit) has no drop target, and right-to-left text mixed with English, numbers and tables is what a web view renders best. pywebview gives dropped files as full paths on both systems and uses the web view the OS already has, so nothing heavy is bundled.

## Building

Requires Python 3.12, and for Tesseract CMake, Ninja and a C++ compiler (Xcode command line tools, or MSVC on Windows).

```sh
python -m pip install -e ".[test,desktop]" briefcase==0.4.7
python -m pytest                                     # unit tests; OCR tests need a Tesseract (below)

python scripts/build_tesseract.py --target macos-arm64  --out build/tess/macos-arm64
python scripts/build_tesseract.py --target macos-x86_64 --out build/tess/macos-x86_64
python scripts/prebuild_wheels.py                     # proxy_tools has no wheel on PyPI; heocr too, when pinned by commit
python scripts/assemble_resources.py build/tess/macos-arm64 build/tess/macos-x86_64

briefcase create macOS && briefcase build macOS
python scripts/prune_desktop_bundle.py build/heocr_desktop/macos/app/HeOCR.app/Contents/Resources/app_packages
python scripts/smoke_app.py macos                     # the packaged app reads every fixture
```

Instead of building Tesseract, you can download the `tesseract-<target>` artifacts of the **Tesseract** workflow into `build/tess/`.

- **macOS release:** `scripts/release_mac.sh build/tess/macos-arm64 build/tess/macos-x86_64` signs with the Developer ID Application identity (hardened runtime), smoke-tests the signed app, builds and signs the DMG, and requires notarization and stapling of both the app and the DMG. See the [desktop release checklist](docs/desktop-release.md).
- **Windows:** CI builds the MSI on `windows-latest`, smoke-tests the built app, installs the MSI silently and smoke-tests the installed app. Released versions are signed from 0.4.24 on; see [docs/code-signing-policy.md](docs/code-signing-policy.md).

In development, without bundled resources, point the app at a local Tesseract:
`HEOCR_DESKTOP_DEV_TESSERACT=/path/to/tesseract HEOCR_DESKTOP_DEV_TESSDATA=/path/to/tessdata python -m heocr_desktop`.

Test fixtures in `tests/fixtures/` hold invented text only (a made-up community-garden memo, `garden.source.html`). They were made with LibreOffice from that HTML in the OFL fonts David Libre and Alef, and the "scan" is the PDF rendered and degraded with Pillow.

## Code signing policy

Windows releases are signed from 0.4.24 on. Earlier versions are unsigned, so upgrading from them needs a manual installation. Automatic installation requires signed builds. The policy, the team's roles and what gets signed are in [docs/code-signing-policy.md](docs/code-signing-policy.md). macOS builds are signed with the maintainer's Apple Developer ID and notarized by Apple.

## Licence

Apache-2.0. See [LICENSE](LICENSE), [NOTICE](NOTICE) and [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

HeOCR is an open Hebrew OCR project: [github.com/HeOCR](https://github.com/HeOCR), [heocr.github.io](https://heocr.github.io).

### Automatic app updates

Enable automatic installation in About to download a verified installer in the background and apply it when you quit. It is off by default. If permissions or signing prevent the upgrade, use the banner’s installer link. See the [code-signing and upgrade requirements](docs/code-signing-policy.md#optional-automatic-installation). Turning off the daily check suspends automatic installation too.
