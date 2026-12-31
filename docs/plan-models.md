# Plan: one desktop app, four HeOCR models, automatic by default

Status: plan for review (the lead), 2026-11-28. Owner decision 2026-11-28: one app for macOS and Windows, with automatic model selection by default and a manual override. Public releases need the owner's go.

## Where the app stands (main 88d79ca)

- **Reading:** the app reads with stock Tesseract `heb` only (`engine.convert` passes `ocr_model=None`, `ocr_lang="heb"`; #62). The bundled tessdata is `heb` and `eng`. No HeOCR model ships.
- **heocr:** pinned to `heocr==0.3.0` from PyPI. The app passes heocr's selectors (`auto`, `modern-documents`, `modern-literature`, `old-print`, `pointed`), bundles the four files under heocr's model names and sets `HEOCR_MODELS` to them; heocr checks each sha256 on load. The build checks the app's model pins against the table in the sha-pinned 0.3.0 wheel. (Earlier pins were Git commits: `86cd364`, then `af7acf0`, the merge of HeOCR/heocr#264.)
- **Releases:** none (all deleted). Tags `v0.1.0` and `v0.2.0` remain.
- **Signing:** the Developer ID (8X657D2YAU) and the keychain profile `heocr-notary` work on the maintainer's Mac. Windows is unsigned; no SignPath configuration.

## The four models

| Menu label (EN) | Model | Hugging Face repo | File |
|---|---|---|---|
| Modern documents | modern-measured v1.0 | HeOCR/heocr-modern-measured | `modern_measured.traineddata` |
| Literature | heocr-tess-literature v1.1 | HeOCR/heocr-tess-literature | `heocr-tess-literature-v1.1.traineddata` |
| Old print | heocr-tess-oldprint v1.2 | HeOCR/heocr-tess-oldprint | `heocr-tess-oldprint-v1.2.traineddata` |
| Pointed | pointed-measured v1.0 | HeOCR/heocr-pointed-measured | `heocr_pointed.traineddata` |

All are Apache-2.0, with cards and DOIs. The app also keeps stock `heb` (heocr's fallback and escape hatch) and `eng` (the second reading of numbers).

## 1. Choosing the model (UI)

- **Where:** a "Reading with" control on the start screen, under the drop zone: a native `<select>` labelled by the current choice, with the options **Automatic** (default), **Modern documents**, **Literature**, **Old print** and **Pointed**. The same choice applies to folder runs.
- **On the result:** the "How it was read" row (`#how`, `#routes`) gains a chip with the model used. With Automatic it reads "Automatic: Old print", and a tooltip and the About-style details give the route reason. A **Read again with…** menu next to Save re-runs the same file with another model.
- **Persistence:** the choice lasts for the session and resets to Automatic at launch, so a forgotten override never sticks silently. (To decide; see the open questions.)
- **Default (2026-11-28, the lead):** until heocr's automatic routing passes eval (0.3.1), each launch starts on **Modern documents** (`models.DEFAULT`), heocr 0.3.0's own default family. Automatic stays in the menu as **Automatic (experimental)** / **אוטומטי (ניסיוני)**. Both flip back when 0.3.1's routing passes.
- **Strings:** the five labels, "Reading with", "Read again with…" and the route-reason phrases are new Hebrew. They go to the owner for review before release; the labels reuse the site's model names where they exist.
- **No numbers:** the app shows no accuracy figures. About gets one line per model (name, version, licence, DOI) and a link to the held-out tables on heocr.org.

## 2. Routing (integration with heocr)

- The app calls `heocr.extract(path, ocr_model=<choice>)`, with `"auto"` for Automatic and pipeline's names for the four models. Nothing in the app decides the route: the router is heocr's, so the app and the package read alike.
- **Needed from pipeline, through the lead:**
  1. The `ocr_model` values for the four models and for `auto`.
  2. Whether the four files ship inside the heocr wheel (`models_data/`, as `heocr_modern_v1` did) or the app passes paths.
  3. Where the record carries the chosen model and the route reason, per page and per document. The app shows and saves exactly that.
  4. A heocr version or tag to pin. Until heocr publishes a release, integration pins heocr at the router PR's merge commit (`heocr @ git+…@<sha>`, as #62 does now). It moves to the tagged release once one exists.
- **Written to the output:**
  - The JSON record carries heocr's own fields.
  - Word stores the reading credit in the Comments property. Markdown keeps the same credit on its final line. "Read with HeOCR <version>, model <name> (<automatic: reason>)."
  - Plain text stays plain (no added line), and the folder report gets `model` and `route_reason` columns.

## 3. Bundling

- **Either way works:** the app is built so it doesn't depend on which path pipeline picks.
  - **If heocr bundles the four files** in its wheel (`models_data/`), the app uses them as they come.
  - **If it doesn't,** `scripts/assemble_resources.py` fetches the four files from Hugging Face at a pinned revision, checks each against a sha256 pin in `tesseract/pins.json` (a new `heocr_models` section, like tessdata today), and puts them in `resources/models/`. The app then passes heocr each file's path, or sets `HEOCR_MODELS` to that folder.
  - In both cases, a missing or mismatched file fails the build, not the user's reading.
- **Licences:** each model's LICENSE and NOTICE ship in the app, and `THIRD_PARTY_LICENSES.md` gains a row per model with its DOI.
- **Size:** the models add about 30–40 MB (5–12 MB each) to the DMG and MSI, which were about 58 MB and 30 MB. #67 (trim unused bundle files and debug symbols) offsets part of that.

## 4. Updates

- The optional desktop update notice links to the official release. OCR continues to work without a network connection.
- **Models update only with an app release.** About lists each model's version and DOI, so a user can tell which they have.
- **Windows:** the MSI keeps Briefcase's stable upgrade code, so a new version installs over the old one (to verify in the test matrix). **macOS:** replace the app in Applications.
- **Version:** this becomes app **0.3.0**.

## 5. Test matrix (CI, plus the maintainer's Mac for signing)

| Platform | Built app | Installed or signed app |
|---|---|---|
| macOS arm64 (macos-15) | smoke, every route | the signed, notarized DMG's app on the maintainer's Mac |
| macOS x86_64 (Rosetta, same job) | smoke, every route | n/a |
| Windows x64 (windows-latest) | smoke, every route | the installed MSI, smoke, every route, then an upgrade over the previous MSI |

- **Fixtures:** one page per route (born-digital PDF, modern scan, literature page, old print, pointed print), invented or public-domain text, no test-set material. They test routing and plumbing, not accuracy.
- **Assertions:**
  - With **Automatic**, each fixture reads with its expected model and route reason.
  - Each **manual** choice forces its model.
  - A missing model file fails (no silent fallback to stock `heb`, as `bundled_model_unavailable` does today).
  - Every save format carries the model line.
- **Licences:** a check that each bundled model's NOTICE and DOI are in About and THIRD_PARTY_LICENSES.

## 6. Order of work

1. This plan, then the open questions settled.
2. The UI menu and output lines behind a flag, against the current pin, using the two models heocr already routes. This lands the plumbing while pipeline finishes the router.
3. Switch to pipeline's 4-route heocr: pin, bundle, fixtures, test matrix.
4. Hebrew strings to the owner; site download builder for 0.3.0.
5. Release candidate builds. Release on the owner's go, via the lead.

## Open questions (for the lead or the owner)

1. Should the manual choice persist across launches? (Proposed: no, Automatic at every launch.)
2. Markdown and Word get the "Read with…" line; plain text does not. Agreed?
3. Is Android in scope for this round? (Proposed: no; desktop first, Android after.)
4. **For the owner:** did SignPath Foundation answer the application of 2026-11-19 (heocrproject@gmail.com, which I can't read)? If it's approved, the Windows build gets signed before 0.3.0; if not, 0.3.0 ships unsigned with the asterisk, as 0.2.0 did.
