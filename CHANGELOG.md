# Changelog

## 0.3.0 (2026-11-28)

First public release of the HeOCR desktop app for macOS and Windows with HeOCR's own models.
(Earlier 0.1.0 and 0.2.0 builds were withdrawn.)

- Reads Hebrew text out of PDFs, Word files and images, fully offline: no network, no telemetry.
- Includes four HeOCR models (Apache-2.0): modern documents, literature, old print and pointed text.
  The app starts on **Modern documents**; **Automatic** is available and experimental.
- Copy the text, or save it as plain text, Markdown, Word or JSON. Markdown, Word, JSON and the
  folder report say which model read the file.
- Whole-folder reading with a report.
- Built on heocr 0.3.0 and Tesseract 5.
- macOS: signed with an Apple Developer ID and notarized. Windows: **not code-signed yet**.
