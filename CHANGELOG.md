# Changelog

## Unreleased

- Desktop with HeOCR 0.4.33 can open EPUB books, saved web pages (HTML and MHTML) and saved email (EML and Outlook MSG). Attachments are listed and stay closed. On a Mac, DOC and RTF can open as plain text.

- Desktop: when a file needs converting, the instructions now name the right app and format for spreadsheets and presentations.

- Phones: “Report a problem”, on the About screen, opens an email to the HeOCR team in your mail app. Nothing from your
  documents is added, and you send it yourself.
- iPhone: Excel and PowerPoint files and saved web pages can be sent to HeOCR from the share sheet of other apps, like
  PDF and Word files. Documents shared before HeOCR is opened are all read in one visit, and kept in the saved readings.
- Phones: reading a partly read document again updates its saved reading instead of saving a second one. The saved photo of
  a document with several pages shows all of them, not only the first.

## 0.4.28

Built on [HeOCR 0.4.28](https://github.com/HeOCR/heocr/tree/v0.4.28).

- Desktop: “Report a problem”, in the About window and the Help menu, opens an email to the HeOCR team in your own mail program,
  with the app version and your system filled in. Nothing from your documents is added, and you send it yourself.
- PDFs whose letters are drawn as shapes: such a page is also read with OCR when a whole line is drawn as one shape. It could
  come back empty. A page with only a few words can still come back empty.
- Scans: lines that were passed over are looked for on every scan. What is found but can't be read surely counts under “parts
  not read”, so the app can show that note more often, now and then where nothing is missing.
- Scans: a line read twice, or a number cut into two lines, is given once. More rows that ran together are read apart.
- Scanned tables: letters and digits at the edge of a cell are read whole. Number tables below each other stay separate, and
  codes beside the row names get a column of their own. An upright page with a ruled table is no longer read on its side.
- Scans: the +, − or ± of a figure on a line of its own is told by its shape, and a printed maqaf is kept more often.
- Scans with hidden text: numbers that came out backwards are in the right order. A page whose hidden text has damaged words
  is read with OCR too, and takes longer.
- PDFs: list items and unfinished sentences are broken into lines less often in the text, Markdown and Word views.

See the [release notes](docs/release-notes/0.4.28.md).

## 0.4.27

Built on [HeOCR 0.4.27](https://github.com/HeOCR/heocr/tree/v0.4.27). It also brings what is new in 0.4.26, which had no app release.

- Desktop: phone photos of modern print are read by HeOCR's own line reader, which used to read mostly scans.
- Desktop and phones: in handwriting, a full stop, question mark or number that ends a line stays at its end. It used to
  come out at the start of the line.
- Phones: reading a page needs less memory at its peak, and the app holds much less between pages. The text is the same.
- Text in columns: short texts side by side are read one after the other. The line at the foot of a two-column scan is read last.
- Scanned tables: rows piled into one are read again, each in its own row, and more number tables in Hebrew start at the right.
- Lists of numbers on scans: more of them are read from the right, and fewer numbers are joined.
- PDFs: a poor hidden text layer with every Hebrew word reversed is recognized more often, and the page is read with OCR
  instead. Pages with long lists or large statistics tables are read much faster. Fewer round brackets face the wrong way.

See the [release notes](docs/release-notes/0.4.27.md).

## 0.4.25

Built on [HeOCR 0.4.25](https://github.com/HeOCR/heocr/tree/v0.4.25).

- Desktop and phones: an original iPhone photo no longer comes out with its text twice. Such a photo can hold a second,
  smaller picture of the same view, and it was read as another page. Some Pixel photos got an extra empty page.
- Desktop: upright handwritten pages are read faster. Up to four lines are read side by side, and a page that is surely
  handwriting is no longer read as print first. A handwritten page that lies on its side or upside down can be read
  as handwriting on ruled and squared paper too, and takes about 15% longer on average.
- Scanned number tables in Hebrew start at the row names, on the right. Column names above the table belong to it, and a
  name that wraps to a second line stays in one row.
- PDFs: statistics tables without row lines keep each number in its own cell, and tables and pictures inside a form are
  read in their place. Lines that the first reading of a scan skipped are read.
- Word: light grey text is no longer dropped.
- Desktop: the line reader for modern scans is now heocr-reader-modern v1.1, trained without the images of Rivok Labs'
  benchmark. It is not a gain in accuracy.

See the [release notes](docs/release-notes/0.4.25.md).

## 0.4.24

Built on [HeOCR 0.4.24](https://github.com/HeOCR/heocr/tree/v0.4.24).

- Desktop: the reading screen shows what is being done on the page, and "Line 12 of 40" with a bar that fills by lines.
  Cancel stops in the middle of a page. heocr 0.4.24 reports both.
- Newspaper pages are put in order in seconds instead of minutes. Text in Excel drawings and charts is read, and more
  SmartArt text in PowerPoint. More scanned tables with broken or faint rules are found, and more tables that lie on
  their side are turned. In PDFs, footnotes and bulleted lists are recognised more often, and brackets and English words
  inside Hebrew lines keep their place. A handwritten page that lies on its side is read.
- iPhone: the app looks and behaves like an iPhone app. A navigation bar with Back and Settings, a toolbar under each
  result (Copy all, Share, With image, More) with Apple's own symbols, and settings in groups with a check mark on the
  chosen row.
- iPhone: Share opens iOS's own menu of formats, and "Delete all" asks in iOS's own dialog.
- iPhone: the text follows the size chosen in iOS Settings, up to the largest accessibility sizes.
- iPhone: a swipe from the edge of the screen goes back, from the right in Hebrew and from the left in English.
- Phones: Excel (XLSX), PowerPoint (PPTX) and saved web pages (HTML) can be opened, as in the desktop app. On Android they
  can also be shared to HeOCR.
- Android: several pictures shared to HeOCR together are read in order as one document.
- Android: switching to the dark theme, changing the text size or opening split screen no longer sends the app back to
  its first screen in the middle of a reading. The page takes the new look where it is.
- Android: Back from Settings during a reading returns to the reading. It used to stop it.
- Android: a photo that its app hands over larger than it announced is no longer refused as incomplete.
- Phones: a document named with a date ("letter 3.12.2026") keeps the whole name when it is saved or shared.
- Phones: the lines of a handwritten page are found faster. The network that finds them uses up to four of the phone's
  cores instead of one; the text is the same.

See the [release notes](docs/release-notes/0.4.24.md).

## 0.4.23

Built on [HeOCR 0.4.23](https://github.com/HeOCR/heocr/tree/v0.4.23).

- Verse in two columns divided by a printed rule is read column by column, and a scanned table of contents is read as a
  list. PowerPoint charts and more Excel number formats are read. Undecodable PDF letters appear as `�` instead of being
  dropped. Paragraphs in narrow columns are joined again.
- Update notices lead to the download and release-notes pages on heocr.org instead of GitHub.
- Phones: the bundled table reader is v1.2, the same as on the desktop.
- Phones: the screen stays on while a file is being read, so a long reading is no longer interrupted by the phone
  going to sleep.
- Phones: "Pick a picture" can take several pictures at once; they are read in order as one document. A scanned
  TIFF among them keeps all its pages.
- Phones: a document shared to HeOCR while it is reading another one is read next. It was dropped without a word on
  Android, and waited for the next visit to the app on the iPhone.
- Phones: tapping the HeOCR logo while a file is read stops the reading, as Cancel does. It used to go on unseen, and
  the next file waited for it to finish.
- Android: a photo taken with the system camera keeps its rotation, and its original no longer stays in the app's cache.
- Android 9 and later: HEIC photos, the usual format of many phones' cameras, are read. They were refused as an
  unsupported format.
- Android: "Copy all" on a very long text, over 250,000 characters, opens the share sheet with a text file. The
  clipboard cannot hold it, and the button did nothing.
- Android: opening a file from Google Drive or another cloud app no longer freezes HeOCR while the file downloads.
- Phones: "Delete all" also deletes the app's working copy of the last document and the files it shared with other
  apps. These copies are cleared when the app starts, too.
- Android: returning to HeOCR after the phone had closed it in the background no longer tries to read the last shared
  document again.
- Phones: low-resolution pictures picked together are read as well as when picked one by one.
- iPhone: a shared photo that cannot be decoded is reported once. It used to show an error on every visit to the app and
  hold up everything shared after it.
- Phones: the names of your files no longer appear in the phone's own log.
- Phones: a document with a very long Hebrew title can be shared as a file. Sharing it ended on the error screen.

See the [release notes](docs/release-notes/0.4.23.md).

## 0.4.22

Built on [HeOCR 0.4.22](https://github.com/HeOCR/heocr/tree/v0.4.22).

- Phones: handwritten pages are now recognised, and take longer than printed pages (the engine's competing handwriting
  attempt now uses the phone's reader instead of failing silently).
- Desktop: no change since 0.4.21.

See the [release notes](docs/release-notes/0.4.22.md).

## 0.4.21

Built on [HeOCR 0.4.21](https://github.com/HeOCR/heocr/tree/v0.4.21). Benchmark figures: every difference against 0.4.19 is 0, none worse.

- Phones: the same engine pin, with its print gains. Handwriting on phones is unchanged from 0.4.18.
- Modern handwritten single lines reach the handwriting reader far more often (a 186 KB line router in the engine; desktop only,
  the phones keep their own rule). Partly pointed prose is read better. Numbered PDF lists are read as list items. A very small
  line image no longer crashes the reader.
- Optional non-commercial handwriting reader v1.2 on the desktop (off by default).

See the [release notes](docs/release-notes/0.4.21.md).

## 0.4.19

Built on [HeOCR 0.4.19](https://github.com/HeOCR/heocr/tree/v0.4.19). Benchmark figures are unchanged against 0.4.18.

- Born-digital files: PDF endnotes are linked to their anchors, brackets around Latin identifiers in Hebrew PDF
  text are recovered, side-by-side PowerPoint text boxes are separated and DOCX list items state their level.
- Desktop: manuscript pages now go through heocr's handwriting route offline. The app bundles the
  `handwriting-lite` packages (SciPy, scikit-image, Shapely and what they need) and the 5 MB ONNX line
  segmenter, so nothing is downloaded on first use. The installer is larger because of them.
- Mobile: the same engine pin. The phones still read handwriting pages as print, as in 0.4.18.

See the [release notes](docs/release-notes/0.4.19.md).

## 0.4.18

Built on [HeOCR 0.4.18](https://github.com/HeOCR/heocr/tree/v0.4.18). No new models: every model, including the
table and handwriting readers and the handwriting word prior, is unchanged.

- Hebrew scan repairs: slanted gershayim and geresh, missing spaces and closing quotes, ה versus ח, missing list
  numbers, split words in headings and contact fields are fixed and logged. Rows below a boxed header stay in
  their table, small ruled tables stay apart from prose, and pale ruled forms keep questions, answers and notes
  together. Handwriting keeps row order and reads margin notes after the body.
- Faster on sparse forms and small tables.
- Mobile: the same engine pin; the phones' models, settings and handwriting prior are unchanged.

See the [release notes](docs/release-notes/0.4.18.md).

## 0.4.17

Built on [HeOCR 0.4.17](https://github.com/HeOCR/heocr/tree/v0.4.17).

- Table cells on modern scans are read by heocr-reader-table v1.0 (16.9 MB). The desktop app ships the
  model at its pinned revision, so nothing is downloaded on first use. Fewer paragraphs are cut in two on
  scanned pages, across columns and in PDF text layers. Word output keeps heading and list numbers after a
  manual page break. Short ruled fields on scanned forms are kept again (they could be lost in 0.4.16). The
  handwriting word prior now comes from public-domain and CC0 texts.

- Android now uses a 7.79 MB INT8 handwriting reader distilled from HeOCR v1.4A.
  The new reader runs offline in both handwriting modes. Saved choices, including
  Off, stay in place. The iPhone reader is unchanged.

- Android and iPhone find tables on scanned pages with heocr's scan-table detector (v1.3) and read their cells
  with heocr-reader-table v1.0, both bundled as reduced ONNX Runtime graphs. The phone cell reader gives the
  same text as the desktop on the tested cells.

- The welcome and About screens say that reading is offline and name the daily update check.

See the [release notes](docs/release-notes/0.4.17.md).

## 0.4.16

Built on [HeOCR 0.4.16](https://github.com/HeOCR/heocr/tree/v0.4.16).

- Scanned documents gain reading-order fixes for footnotes and sidebars, and automatic
  column and header detection on dense numeric tables. Some scanned forms can lose short
  field grids. Check the output against the original before using form values.

- Android defaults to Print first. When a single line reads poorly, the app tries the smaller offline
  handwriting reader (6.87 MB). You can turn it off in Reading settings. Saved choices are preserved.

### Desktop 0.4.16

- Check GitHub at launch at most once per day and offer the matching installer and release notes.
  Automatic installation of signed updates on quit requires explicit consent.
- Ask before downloading compatible model updates, reuse unchanged files and keep the previous set for rollback.
- Verify the notarized Mac disk image and app, and the unsigned Windows MSI and its executable, before tagging.
  See the [desktop release checklist](docs/desktop-release.md) and [release notes](docs/release-notes/0.4.16.md).
- The app build can now read models from companion wheels when HeOCR requires them at exact versions.
  It verifies the pins, keeps mobile builds self-contained and lets the desktop model menu find installed companions.

## 0.4.15

Built on HeOCR 0.4.15.

- The old-print and literature Tesseract models move to HeOCR 0.4.15's retrained versions, heocr-tess-oldprint v1.2
  (`a60a51ca…`) and heocr-tess-literature v1.1 (`bd371300…`), under the gate record HeOCR/heocr-restricted-eval#3452.
  The pointed and modern models are unchanged. Neither new version has a Zenodo DOI yet, so the About screen leaves the
  DOI out for them.
- HeOCR 0.4.15's fixes reach the apps: a scanned PDF page under a partial text layer is read in full, a ruled table of
  one row on a scan is a table, a text layer's misplaced words go to the cell of their print, DOCX keeps explicit page
  breaks and XLSX timestamps keep their fractional seconds.
- The pointed-print line reader is still a download in HeOCR and stays out of the apps.
- The Windows installer version is 0.4.1500 and Android's version code is 41500. See the [release notes](docs/release-notes/0.4.15.md).

## 0.4.14

Built on HeOCR 0.4.14.

- Modern documents, the starting choice, now reads as HeOCR does by default: a line of old, literary or pointed print
  may be read with that kind's model, which the apps already ship. The other menu choices are unchanged. The smoke
  check reads a modern document both ways and fails if the text or flags differ.
- The iOS build no longer copies a model that HeOCR's own package already holds (as the desktop and Android builds
  already do), so HeOCR 0.4.14, which bundles all four print models, does not put them in the app twice.
- HeOCR 0.4.14's fixes reach the apps: a table in a photo read in pieces keeps its column names, an unruled table survives
  a row read across two of its columns, a scan with pale print all over is read, an image with no resolution shaped like
  an A4 or Letter page is read at that page's resolution, and Markdown tables keep a cell under a row span in its column.
- The bundled models are those of 0.4.13. HeOCR 0.4.14's pointed-print line reader is a download in HeOCR and stays out
  of the apps (`tesseract/pins.json` `heocr_line_readers_not_shipped`; `scripts/bump_heocr.py` accepts a reader listed
  there only while HeOCR keeps it out of its wheel).
- The Windows installer version is 0.4.1400 and Android's version code is 41400. See the [release notes](docs/release-notes/0.4.14.md).

## 0.4.13

Built on HeOCR 0.4.13.

- Scanned PDFs whose text layer holds only a header and a page number no longer lose the body of the page: headings in white text on coloured bars and one-word answers are read from the scan, in page order.
- The bundled models are those of 0.4.12. HeOCR 0.4.13's other changes (a warning when the library's phone profile falls back to the default model, and new addresses for three model downloads) do not change the apps, which bundle their models.
- The Windows installer version is 0.4.1300 and Android's version code is 41300. See the [release notes](docs/release-notes/0.4.13.md).

## 0.4.12

Built on HeOCR 0.4.12.

- Hebrew lines in digital PDFs keep quoted Latin phrases with brackets, number ranges beside bracket pairs and LibreOffice's one-character brackets in their drawn order.
- The bundled models are those of 0.4.11. The app chooses its model from the menu, so HeOCR 0.4.12's automatic switch to the pointed model applies only to the library's default model; choose Pointed for pointed print.
- The Windows installer version is 0.4.1200 and Android's version code is 41200. See the [release notes](docs/release-notes/0.4.12.md).

## 0.4.11

Built on HeOCR 0.4.11.

- Digital PDFs keep amounts, dates and bracketed references in their drawn order, and numbers in PDFs saved by LibreOffice keep their digits.
- Scans of modern Hebrew documents get line and word boundaries checked against the ink, clause numbers, dates and slashes confirmed on close rereads, and no doubled paragraph under a stamp.
- The bundled models are those of 0.4.10.
- The Windows installer version is 0.4.1100 and Android's version code is 41100. See the [release notes](docs/release-notes/0.4.11.md).

## 0.4.10

Built on HeOCR 0.4.10. This release follows 0.4.8.4.

- Digital PDFs keep note digits and number ranges apart and recover more rows in shaded tables. Hidden PowerPoint slides are left out.
- OCR handles difficult one-line crops, aged paper and more lines missed in images.
- Desktop bundles the v1.2 handwriting reader and the v1.1 reader for old, pointed and literary print. Android and iPhone offer the compact v1.2 handwriting reader in Reading settings.
- The Windows installer version is 0.4.1000 and Android's version code is 41000. See the [release notes](docs/release-notes/0.4.10.md).

## 0.4.8.4

Built on heocr 0.4.8.4.

- Desktop: a one-line image of handwriting that the print readers read badly is read again by heocr's new handwriting line reader (heocr-reader-handwriting v1.0, bundled), and its reading is kept when it holds more Hebrew. Pages and PDFs read as in 0.4.8.3.
- Android and iPhone: no change in reading. The phone apps run without onnxruntime, so they leave the handwriting reader out and keep the print reading. See the [release notes](docs/release-notes/0.4.8.4.md).
- The Windows installer's version is 0.4.804 and Android's version code is 40804.

## 0.4.8.3

Built on heocr 0.4.8.3 (the desktop app skipped 0.4.7 and 0.4.8).

- Word files keep footnote links inside table cells and record explicit text direction.
- In tables recovered under a PDF's OCR text layer, a blank answer is told apart from ink that was not read.
- PDFs whose broken character map turns letters into question marks can fall back to OCR. Lines missed in image regions are retried, and lines still unread are listed with their place.
- An image of a single line is read as one line; if no text is found that way, it is read as a page, so images of two or three lines on aged paper are read too. See the [release notes](docs/release-notes/0.4.8.3.md).
- The Windows installer's version is 0.4.803: Windows compares only three numbers.

## 0.4.6

Built on heocr 0.4.6.

- Automatic OCR can use the line reader for the selected model. The record identifies the requested and effective OCR models when they differ.
- OCR keeps signs before numbers in logical order and preserves a sign already seen when a later read omits it.
- Searchable PDFs can include text read from embedded images. Unread areas are reported with their locations.
- Faint rulings and ruled tables under an OCR text layer can be recovered. See the [release notes](docs/release-notes/0.4.6.md).

## 0.4.5

Built on heocr 0.4.5.

- On scans and photos, a small network in heocr now puts the lines of a page in order; where it is unsure, heocr's rules still do. On forms with fields side by side, each field comes on its own line with its value, one column of fields after the other. PDFs with a text layer keep the order they had.
- Known limits are those of 0.4.4: a figure misread in a ruled table is shaded, not corrected. See the [release notes](docs/release-notes/0.4.5.md).

## 0.4.4

Built on heocr 0.4.4.

- In a ruled table on a faint scan, a plus is no longer read as a minus without a word: when a cell's readings disagree on the sign, the mark on the page is checked, and a cell it doesn't settle is shaded.
- Only table cells whose reading heocr warns about are shaded (`table_cell_garbled`, `table_cell_not_a_number`, `table_cell_unconfirmed`, `table_cell_sign_unconfirmed`, `table_cell_figures_differ`). Flags that only say how a cell was read no longer shade it.
- A centred title over two columns comes before the columns again, and lines in faint or thin print are no longer lost on photos and old books given as JPEG files without a resolution.
- Known limits: a figure misread in a ruled table is shaded, not corrected (for example +1.75 as 1.157). See the [release notes](docs/release-notes/0.4.4.md).

## 0.4.3

Built on heocr 0.4.3.

- A curled, folded or steeply photographed sheet is also read flattened, and the surer reading is kept. The small flattening network (UVDoc, MIT licence) comes inside heocr and runs offline.
- Ruled tables on photos are read cell by cell, and ruled tables on scans keep their rows and cells in more cases. A page number far above or below one column of a digital two-column page no longer makes the app read across both columns.
- Known limits: in a ruled table on a faint scan a plus sign can be read as a minus (for example +2.25 as -2.25 in an eye prescription), and a centred title over two columns can come after the first lines. See the [release notes](docs/release-notes/0.4.3.md).

## 0.4.2

- Ordinary modern scans use the bundled line reader. Named old, literary and pointed print use a second bundled reader shared by those three modes.
- Close columns, tables and form fields stay in reading order more often. A PDF page that fails to render is reported unread and HeOCR continues with the document.
- See the [release notes](docs/release-notes/0.4.2.md) for current limits on signs and other marks.

## 0.4.1 (2026-12-03)

Built on heocr 0.4.1.

- **Figures alone in their cell on photographed tables** are cut out and read again. Where the readings
  don't agree the cell stays empty, and the app says that a part was not read.
- **Difficult photos** (folded, crumpled, badly lit, taken from the side, a little out of focus) are read
  better, and more of their tables come out as tables.
- **Forms on scans:** ticked and empty boxes come out as ☑, ☒ and ☐, a number written one digit to a box is
  one number, and print under a coloured stamp or signature is read.
- **Scans lose less:** short pieces of text that stood alone, such as a figure or a page number, are read.
  Small lists without ruling lines keep each amount beside its label.
- **Digital PDFs:** formulas inside Hebrew sentences are read in order, and fonts with tall letter boxes no
  longer mix columns or run words together.
- **"<" and ">"** no longer come out reversed in PDFs, scans and photos, as they sometimes did in 0.4.0.
- Check against the page: pages in two columns on old or unevenly lit paper and in some PDFs (the columns can
  be mixed line by line), amounts on forms scanned slightly askew and filled-in fields (a value can come out
  away from its label), verse set in two halves per row (read column by column), figures that matter, short numbers written one
  digit to a box, and photos blurred by motion.

## 0.4.0 (2026-12-03)

Built on heocr 0.4.0.

- **Photos have a reader of their own.** It finds the lines of a photographed page itself, follows the bend
  of the sheet, and reads columns and open books in order.
- **Photos can be taken any way up.** A page on its side or on its head is turned before it is read.
- **Whole paragraphs** in the reading pane, in copied text and in saved Word, text and Markdown files. Where
  a scan or a photo has running text, its printed lines are joined. Lists, verse and tables keep their
  lines, and where there is doubt the lines stay.
- **Digital PDFs are read better.** Slanted text is read, fractions stay with their number, "<" and ">"
  beside Hebrew keep their meaning, English sentences with Hebrew in them keep their order, and columns are
  read one after the other.
- Check against the page: figures in photographed tables (single ones can be misread without a warning),
  formulas inside Hebrew sentences in PDFs, "<" and ">" in Hebrew text on scans and photos, "<" and ">"
  in PDF lines or table cells with only Latin letters or numbers (in a few files also beside Hebrew), and PDFs
  with narrow columns in some fonts, whose columns can be mixed or words run together.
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
