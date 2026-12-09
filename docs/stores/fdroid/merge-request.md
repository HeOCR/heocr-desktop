# New App: io.github.heocr.heocr_mobile

**Maintainer handoff. Submit after the checks in the F-Droid audit are resolved.**

HeOCR reads Hebrew PDFs, Word documents and images on an arm64 Android device. It reads a PDF’s text layer when available and uses bundled Tesseract and Hebrew models for scans and photos. It requests no Internet permission. The app is Apache-2.0 and its source, icon, descriptions and invented-page screenshots are public.

- Website [heocr.org](https://heocr.org)
- [Source](https://github.com/HeOCR/heocr-desktop) and [Android 0.4.7 β release](https://github.com/HeOCR/heocr-desktop/releases/tag/android-v0.4.7)
- App ID `io.github.heocr.heocr_mobile`, version `0.4.7`, code `40700`, source commit `fc7965b82720bfeaee7e524fc3cb1953cc75d400`
- [Buildserver probe and logs](https://github.com/HeOCR/heocr-desktop/actions/runs/48231070609)
- [F-Droid audit and provenance](https://github.com/HeOCR/heocr-desktop/blob/codex/fdroid-047/docs/stores/f-droid.md) and [licence inventory](https://github.com/HeOCR/heocr-desktop/blob/android-v0.4.7/THIRD_PARTY_LICENSES.md)

The recipe builds Tesseract, Pillow and NumPy from source. It uses the pinned PyPI and Maven packages documented in the audit. All four HeOCR model deposits and associated notices match the release hashes. Android pip installs exclusively from the staged wheelhouse. Please review the embedded PDFium and Chaquopy components and the listed host-tool prebuilts under the inclusion policy.

The proposed initial distribution uses F-Droid signing. The published beta is independently signed upstream. No upstream verification fields are requested. No non-free library or runtime network feature is declared. The audit tracks the remaining verification and eligibility decisions.

## Before opening the MR

- Resolve the build, binary scanner and dependency review gates in the audit. Attach the final honest build, scanner and reproducibility outcomes.
- Supply an applicable public-development eligibility exception with evidence, or wait for three months of active Android development.
- Copy the YAML to `metadata/io.github.heocr.heocr_mobile.yml` and add the English and Hebrew `40700.txt` files under the app’s localized metadata. Remove the candidate build’s `disable` field when the maintainer has approved enabling it. Leave automatic updates off until a verified update scheme is agreed.
