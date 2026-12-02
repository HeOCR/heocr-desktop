# Changelog

## 0.4.0 (not released yet)

Built on heocr 0.4.0.

- **Photos have a reader of their own.** It finds the lines of a photographed page itself, follows the bend
  of the sheet, and reads columns and open books in order.
- **Photos can be taken any way up.** A page on its side or on its head is turned before it is read.
- **Whole paragraphs** in the reading pane, in copied text and in saved Word, text and Markdown files. Where
  a scan or a photo has running text, its printed lines are joined. Lists, verse and tables keep their
  lines, and where there is doubt the lines stay.
- Check figures in photographed tables against the page: single ones can be misread without a warning.
- PDFs with two columns of text are read one column after the other.
- The app still downloads nothing and sends nothing. onnxruntime, which reads photos, emits trace events on
  Windows unless told not to; the app switches them off.
- Windows: the C++ runtime files the photo reader needs come with the app.
- macOS: the release build now leaves out unused parts, as the test builds already did.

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
