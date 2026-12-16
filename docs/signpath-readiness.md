# SignPath Foundation readiness

## What shipped

The [0.4.13 notes](https://github.com/HeOCR/heocr-desktop/releases/tag/v0.4.13) explicitly describe an unsigned Windows installer. The [0.4.15 notes](https://github.com/HeOCR/heocr-desktop/releases/tag/v0.4.15) report the MSI version only. The [Windows job](https://github.com/HeOCR/heocr-desktop/actions/runs/49328536963/job/151790974117) skipped SignPath and the [workflow](https://github.com/HeOCR/heocr-desktop/blob/v0.4.15/.github/workflows/release.yml) copied the unsigned MSI into the draft.

The published MSI matches the unsigned artifact byte for byte (SHA-256 `161ef140b2de5f75281a84ce8a1a016073e083b0008b262e427fc2b80002de8f`). It contains no digital signature stream. The desktop launcher in the MSI has an empty PE certificate directory. A checksum establishes file identity, not publisher identity.

## Readiness

Check the [Foundation conditions](https://signpath.org/terms) and confirm application status with the maintainer.

| Condition | Status | Where |
|---|---|---|
| OSI-approved licence, no commercial dual licensing | ✅ Apache-2.0 | `LICENSE` |
| All components open source (OSI) | ✅ with one note: Python's Windows build ships Microsoft's VC++ runtime DLLs (`vcruntime140*.dll`), as every Python on Windows does; the WebView2 runtime is part of Windows | `THIRD_PARTY_LICENSES.md` |
| No malware, no potentially unwanted features | OCR is offline. The optional updater contacts GitHub. | `src/heocr_desktop/engine.py`, README "Privacy" |
| The project is maintained and already released in the form to be signed | Windows installers are published. See the 0.4.15 verification above. | [Releases](https://github.com/HeOCR/heocr-desktop/releases) |
| Functionality described on the download page | ✅ live | [download page](https://heocr.github.io/download.html) |
| Own binaries built verifiably in CI from source | GitHub Actions builds the MSI from the approved main revision before tagging. | `.github/workflows/` |
| Third-party binaries are not signed with the SignPath certificate | Configure signing for only the MSI and its desktop launcher. Upstream binaries stay unmodified and unsigned by us, `tesseract.exe` included: it is upstream Tesseract, though our CI builds it | `docs/code-signing-policy.md` |
| MFA for all team members on GitHub and SignPath | ✅ GitHub: the HeOCR org requires 2FA. ⏳ SignPath: MFA at account creation | — |
| Defined roles: committers/reviewers, approvers | ✅ drafted | `docs/code-signing-policy.md` |
| "Code signing policy" section on the home and download pages, with the SignPath attribution, the team roles and the privacy statement | ✅ live, in both languages | site |
| Manual approval of every signing request | ✅ policy; set in SignPath's project config ("approval required") when the project exists | — |
| Release workflow ready to submit signing requests | Requires the SignPath setup below. Only 0.4.16 uses a separately verified unsigned installer. A signing failure always stops a signed release. | `.github/workflows/release.yml` |

Draft form answers are not in this repository; they go to the maintainer for review first.

## Decided with the maintainer

The answers to the open questions (team description, Microsoft binaries, contact) go to the maintainer for confirmation and are not kept here. The scope is decided in this repository: **sign the MSI and `HeOCR.exe` only**. The Microsoft DLLs in the MSI (`vcruntime140*.dll` from CPython's Windows build; the WebView2 SDK's `WebView2Loader.dll` and `Microsoft.Web.WebView2.*.dll`, BSD-3-Clause) already carry Microsoft's signature and are not signed again.

## Maintainer setup

1. Confirm approval or [apply to SignPath Foundation](https://signpath.org/apply). Configure the project and a manual-approval signing policy for the approved main commit before tagging. Sign the installed desktop launcher `HeOCR/HeOCR.exe` and the enclosing MSI. Exclude the separate `HeOCR/app_packages/bin/heocr.exe` CLI wrapper.
2. Under [Settings → Secrets and variables → Actions → Variables](https://github.com/HeOCR/heocr-desktop/settings/variables/actions) set `SIGNPATH_ORGANIZATION_ID`, `SIGNPATH_PROJECT_SLUG` and `SIGNPATH_SIGNING_POLICY_SLUG`.
3. Under [Actions → Secrets](https://github.com/HeOCR/heocr-desktop/settings/secrets/actions/new) store the [submitter token](https://docs.signpath.io/trusted-build-systems/github) as `SIGNPATH_API_TOKEN`. Never put the token in a PR or log.
4. Follow the [desktop release checklist](desktop-release.md). Verify both signatures and retain the signed artifact before requesting a tag.
