# Ben-Yehuda (פב"י) Word export: Boris's rules mapped to code

Module: `src/heocr_desktop/pby_export.py` (`export_pby_docx`, `export_pby_docx_with_report`). Tests: `tests/test_pby_export.py`.
Source: scan2word by Boris Segal, MIT, re-implemented in Python. Input here is HeOCR's local reading
(`heocr_document.v1`); there is no network, no LLM and no API key. Status: **done**, **partial** or **skipped** (reason).

| # | Boris's rule (scan2word) | Code | Status |
|---|---|---|---|
| 1 | Copy the text exactly; no adding, completing or correcting | The export never rewrites words; only the typographic rules below | done |
| 1b | Never add niqqud; keep it if present | Niqqud and cantillation kept as read; marks normalised to canonical order, duplicated marks removed (`_unligate`) | done |
| 1c | Letters of another script inside a Hebrew word are replaced when unambiguous, otherwise highlighted yellow | `fix_foreign_letters` (Arabic, Cyrillic, Latin look-alikes, final forms); `suspect_flags` + yellow highlight; page list in the report | done |
| 2 | Columns: right column top to bottom, then the next | Not re-derived: HeOCR's own reading order is kept. Boris's x/y-cut and mirror repair worked on Gemini boxes | partial (relies on HeOCR order) |
| 3 | Drop running headers and page numbers | Blocks with role `header`/`footer`/`navigation`/`notes`/`comment` are dropped | done |
| 3b | Drop Pull Quotes | A short paragraph repeating a sentence of a longer paragraph on its page is dropped (`_drop_pull_quotes`). Boris's size-based rule (big font between the two halves of a sentence) needs font size, which HeOCR does not give | partial |
| 4 | Paragraphs as in the source; a paragraph cut at a column or page end is joined | `_join_flow`: an unfinished paragraph continues in the next block when it starts a new page or a new column | done |
| 4b | Word cut at a line end with a hyphen is rejoined | `tidy` (`_RX_HYPHEN_SPACE`, `_RX_PREFIX_HYPHEN`) | done |
| 4c | Splitting a block by short last lines into paragraphs | HeOCR already gives paragraph blocks; not needed | skipped (not applicable) |
| 5 | Lists and bullets (■ • stay as text) | `list_item` blocks keep their label as text; ■ and • are never merged into the previous paragraph | done |
| 6 | Tables, right-to-left | `<w:tbl>` with `bidiVisual`, borders, `gridSpan`; rowspan ignored | partial (no rowspan) |
| 7 | Images: off by default; captions green and italic | Figures are not copied; the report lists the pages. Green caption shading is not produced (HeOCR has no caption type) | skipped (no images, no caption type) |
| 8 | Real Word footnotes anchored where referenced | Footnote/endnote blocks become `word/footnotes.xml` entries with `<w:footnoteReference>`. Anchoring: reader's `note_refs`, then `[^mark]`, then a superscript number after a word; a note with no reference is anchored at the end of its page and reported | done (reference matching is partial for OCR) |
| 9 | Text inside images is not read | HeOCR decides this; the export ignores figures | n/a |
| 10 | Bold marked with `**` | `**x**` in a block's text becomes bold. HeOCR does not detect bold, so nothing is bold unless a reader supplies it | partial |
| 11 | Foreign language copied as it is, as an LTR run with invisible RLM marks | `_Writer.run` (`_LTR`, RLM wrapping, `w:lang en-US`) | done |
| 11b | Rashi script in the Noto Rashi Hebrew font, from `<r>...</r>` | `<r>` tags give the font run. HeOCR does not detect Rashi script, so tags appear only if a reader writes them | partial |
| 12 | No space before , . ; : ! ? | `tidy` | done |
| 13 | Straight quotes `"` `'`, `...`, no control or zero-width characters | `_simplify` | done |
| 14 | Dashes: maqaf U+05BE joins words and prefixes, en dash with spaces for a break, without spaces for number ranges; hard space before the en dash | `_fix_dashes`, `tidy` | done |
| 15 | Poetry: stanzas, line breaks kept, stanza gap, margin line numbers `{5}` | Verse detection from line geometry (3+ short lines; option `poetry`: `auto`/`off`/`all`), stanzas split by vertical gap, one paragraph per line with space after the stanza, `{n}` numbers as margin numbers with a hanging indent. Two-column poems and half-lines (hemistichs) are not handled | partial |
| 16 | RTL page and styles (Narkisim 12 pt, Heading style, footnote styles, A4) | `_styles`, `_package` | done |
| 17 | Summary notes at the end (unread pages, orphan footnotes, odd characters) | Returned as a list of Hebrew lines by `export_pby_docx_with_report` (for the app to show) | done |
| 18 | "Ilan Be'er's Word macro rules" | The macro itself is not in the HTML or the documentation. The typographic clean-up above (dashes, quotes, spaces, ligatures, niqqud order) is the part of scan2word that plays this role; if Boris or Ilan can send the macro, we can compare line by line | partial (macro not seen) |
| 19 | Gemini calls, API key, model fallback, quota, batch, retries, image deskew/contrast, saved progress | None of this applies: HeOCR reads locally | skipped (by design) |
| 20 | Free-form per-item instructions | They steered the LLM | skipped |
