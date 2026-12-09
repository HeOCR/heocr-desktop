# F-Droid readiness for Android 0.4.7

The F-Droid build entry targets the public [Android 0.4.7 beta](https://github.com/HeOCR/heocr-desktop/releases/tag/android-v0.4.7), release commit `fc7965b82720bfeaee7e524fc3cb1953cc75d400`, app ID `io.github.heocr.heocr_mobile`, version code `40700`, arm64. The metadata uses the app’s Apache-2.0 licence and the official site. Its build and automatic updates are held for review. The GitHub beta uses the Tesseract path. The ncnn photo runtime merged later in #105 and would need its own tagged build and dependency review.

## Build and reproducibility

[desktop #53](https://github.com/HeOCR/heocr-desktop/pull/53) established a source-scanned 0.2.0 build in an official F-Droid CI image. The 0.4.7 probe uses the same approach with the current amd64 `buildserver-trixie` image from [fdroiddata CI](https://gitlab.com/fdroid/fdroiddata/-/blob/master/.gitlab-ci.yml). The workflow pins the image digest and uses its fdroidserver source revision. It activates the candidate entry in a disposable metadata copy and launches two fresh builds. Each runs the source scanner and, if it produces an APK, the binary scanner and permission check. The comparison checks raw unsigned bytes, lists differing ZIP payloads, and tests copying the public beta’s signature. [F-Droid reproducibility guidance](https://f-droid.org/docs/Reproducible_Builds/)

The first two completed builds passed both scanners. The repeat comparison found NumPy's random cibuildwheel target path in its Python build configuration and native binaries, affecting compiler build IDs, wheel hashes and Chaquopy's asset manifest. The recipe now gives this pinned build tool a fixed temporary path. The same comparison found six changed payload entries against the public APK and could not verify a copied upstream signature. [First completed build and comparison](https://github.com/HeOCR/heocr-desktop/actions/runs/48232595614)

With the fixed path, all payloads matched between the two builds except the ordering of keys in Chaquopy's generated asset manifest. The recipe sorts that manifest before packaging and preserves its keys and values. [Fixed-path comparison](https://github.com/HeOCR/heocr-desktop/actions/runs/48233893265) · [Chaquopy's asset task](https://github.com/chaquo/chaquopy/blob/17.2.0/product/gradle-plugin/src/main/kotlin/PythonTasks.kt#L489-L504)

The public APK’s verified SHA-256 is `4f4f84b7f44f905e2461d2e06cb7b10861862b9902f650f22692d8457e901f6f`. The manifest has min SDK 24, target SDK 36, arm64 and the camera and app-internal broadcast permissions. It has no Internet or network-state permission.

The recipe stages the engine wheel and four models from the published release pins. The modern model is in the engine wheel. The other three weights and the notices and licence texts come from the public Zenodo deposits by matching SHA-256 before the resource assembler runs. The two stock traineddata are fetched through the tag’s existing Tesseract pins. Zenodo’s four weights and eight notice/licence files were independently hash-verified against the tag. [Modern](https://doi.org/10.5281/zenodo.24615080) · [Literature](https://doi.org/10.5281/zenodo.24620176) · [Historical](https://doi.org/10.5281/zenodo.24581274) · [Pointed](https://doi.org/10.5281/zenodo.24620184)

The PyPI wheel manifest supplies pypdfium2, defusedxml, Toga Android, Toga Core and Travertino. The tagged manifest also includes setuptools from the earlier Git-based engine build. Chaquopy pip uses the staged wheel directory with indexes disabled. Tesseract and its vcpkg static libraries, Pillow and NumPy are built from pinned source inputs. The recipe uses the published APK’s Tesseract NDK revision, `30.0.16248370` (r30), and SDK build-tools 36.0.0 for 16 KiB alignment. Production buildserver SDK availability and repeat or upstream equality need their own evidence.

## Dependency review

No proprietary app dependency is declared. The runtime and build scopes need separate review under the [F-Droid inclusion policy](https://f-droid.org/docs/Inclusion_Policy/).

| Scope | Provenance and review |
|---|---|
| HeOCR reader and traineddata | Apache-2.0 reader from PyPI. Tesseract stock data and four HeOCR weights and notices match their release pins. Document any model source and redistribution questions with F-Droid. |
| Android shell, UI and camera | Toga/Travertino BSD-3-Clause. AndroidX AppCompat, WebKit, CameraX and ExifInterface Apache-2.0 via Google Maven. Verify resolved Maven dependencies and binary scanner results. |
| Chaquopy and CPython | Chaquopy MIT via Maven Central. CPython PSF-2.0. The public APK contains OpenSSL, SQLite and Chaquopy’s native bridge. For the native wheels, the recipe pins the CPython 3.13.15 build target archive after confirming that Maven Central and its Google mirror serve identical bytes. Check the exact interpreter and support-library sources and notices, plus the Maven artifacts’ eligibility. |
| PDF rendering and Python wheels | pypdfium2 Apache-2.0 OR BSD-3-Clause and embedded PDFium BSD-3-Clause with its bundled subcomponent notices. Check the exact wheel and bundled native libraries, not only the wheel’s top-level licence. defusedxml is PSF-2.0. |
| Native OCR and imaging | Tesseract Apache-2.0, Leptonica BSD-style and vcpkg image libraries under their individual permissive licences. Pillow HPND/MIT-CMU and NumPy BSD-3-Clause. The NDK C++ runtime carries LLVM exceptions. Confirm the linked APK contents and licence notices. |
| Fonts | Noto Sans Hebrew and JetBrains Mono use OFL-1.1. The Android PDF fallback font Arimo uses Apache-2.0. |
| Build tools | Debian packages, Android SDK/NDK, Briefcase/Temurin, Gradle, cibuildwheel/standalone Python and vcpkg. Review the downloaded build-only bootstraps and their transitive inputs. In particular, review vcpkg’s automatic tool downloads and the Briefcase/Chaquopy toolchain. A clean scanner result alone does not settle provenance. |

See [bundled notices](../../THIRD_PARTY_LICENSES.md), the [tagged app configuration](https://github.com/HeOCR/heocr-desktop/blob/android-v0.4.7/pyproject.toml), [release model and tool pins](https://github.com/HeOCR/heocr-desktop/blob/android-v0.4.7/tesseract/pins.json) and the [wheel manifest](fdroid/android-pypi-wheels.txt).

## Submission gates

- **Eligibility.** The desktop repository was created on 18 November 2026. The first Android commit was 19 November. Three months of Android history reaches 19 February 2027 if development continues. The policy allows exceptions such as evidence of existing users. Ask the maintainer for qualifying evidence or wait for eligibility. A download count alone does not establish active users. [Inclusion policy](https://f-droid.org/docs/Inclusion_Policy/)
- **Rebuild and scan.** Verify an exact 0.4.7 build with F-Droid’s source and APK scanners, validate it with the invented test pages, and resolve the dependency provenance and production SDK questions. Evidence from desktop #53 is for 0.2.0.
- **Signing.** The draft uses normal F-Droid signing. The GitHub APK has the upstream signature and Android generally requires the same signing certificate for in-place updates. For a shared signing identity, obtain a successful signature-copy comparison and a maintainer decision before adding `Binaries` or a signer pin. [App developer FAQ](https://f-droid.org/docs/FAQ_-_App_Developers/)
- **Store files.** The tag contains the English and Hebrew descriptions, icons and invented-page screenshots. It still contains the placeholder change note. Supply the prepared `40700.txt` in both fdroiddata locales. Review the final listing and only enable the build after the relevant checks and maintainer approval. Use the [staged MR text](fdroid/merge-request.md) to submit through [fdroiddata](https://gitlab.com/fdroid/fdroiddata). No F-Droid submission was made.
