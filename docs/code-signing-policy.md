# Code signing policy

This text also appears, shortened, on the [download page](https://heocr.github.io/download.html) and the [home page](https://heocr.github.io).

## Windows

Windows releases are signed from version 0.4.24 on, under the name "Open Source Developer Shay Palacci Affek". Earlier versions are unsigned, so upgrading from them needs a manual installation. Automatic installation remains restricted to upgrades from one signed version to the next. A release is signed only when the `WINDOWS_SIGNER` variable is set for its build; see [Signing the Windows app](windows-signing.md).

- **What is signed:** only the HeOCR desktop installer (`HeOCR-<version>-windows-x64.msi`) and the app's entry point `HeOCR.exe` in it, built from an approved commit on this repository’s main branch by the **Release** workflow on GitHub Actions. Nothing built on a personal computer is signed for Windows. The maintainer's Mac makes the signature, and the workflow attaches it to the file it built ([how](windows-signing.md)).
- **What is not signed with this certificate:** every upstream binary inside the installer, unmodified: for example Python's DLLs, the Microsoft C runtime and WebView2 SDK DLLs, PDFium, and `tesseract.exe` (upstream Tesseract, built by our CI from its pinned source). They keep their publishers' signatures or none.
- **Every release is signed by hand**, by an approver below, who logs in to the certificate with a one-time code from their phone, after checking that the build came from the approved commit on `main` that passed CI. The tag follows verification of both signed installers.

## macOS

Signed with the maintainer's Apple Developer ID (`Developer ID Application: Shay Palachy Affek (8X657D2YAU)`), with the hardened runtime, and notarized by Apple. macOS builds are made on the maintainer's Mac by `scripts/release_mac.sh` from the same approved commit. Follow the [pre-tag checks](desktop-release.md).

## Team roles

| Role | Who |
|---|---|
| Committers and reviewers | Shay Palachy Affek ([@shaypal5](https://github.com/shaypal5)), with AI coding agents (Claude Code) that work through pull requests; every change is reviewed before it merges to `main` |
| Approvers (signing) | Shay Palachy Affek ([@shaypal5](https://github.com/shaypal5)) |

All members use multi-factor authentication on GitHub. The signing certificate also needs a one-time code from the approver's phone.

## Privacy policy

Documents stay on the computer. There is no analytics, crash reporting or telemetry. By default, at launch, the desktop app checks the official GitHub release at most once in 24 hours. GitHub receives a normal HTTPS request and can see the network address. The check sends no user or device identifier, document data, file names or installed version. Turn off checks in About. Manual installer links and release notes open in the browser on request.

Model downloads use the same official release and its SHA-256 digests. The app asks before downloading changed files unless you choose Always download. Turn them off in About.

## Optional automatic installation

In About, opt in to download signed desktop updates automatically and install when quitting. This is off by default. Turning off the daily check also suspends installation. The browser links remain available if an update cannot be applied. No updater runs at login. The app never grants itself new privileges or requests a restart. The installed version, signing identity, paths and identifiers stay local. The operating system may contact its own trust services during verification.

### Mac release checklist

1. Build with `scripts/release_mac.sh` on the maintainer’s Mac. Both the app and DMG must pass notarization and stapling. The script writes `dist/appcast.xml` only after verification. Upload that file and the final DMG to the same GitHub draft before publishing. Never reuse an old feed.
2. The app consumes a single-item Sparkle-style XML enclosure. It compares every byte with the expected enclosure for the official URL, version, size and SHA-256. Both feed and DMG must match GitHub’s asset digests. The trust check uses Developer ID and Gatekeeper. This custom feed does not use Sparkle.framework or its EdDSA keys.
3. The installed app must be writable in Applications or the user's Applications folder. The installed and replacement apps must pass strict signature checks for HeOCR’s bundle ID and team 8X657D2YAU. Gatekeeper must report notarized Developer ID for the apps and disk image. The app mounts the DMG read-only without opening Finder, verifies and stages the bundle beside its destination, verifies the copy again, then exchanges directories atomically as the window closes. A missing ticket, relocated bundle, unsupported volume, changed team or restricted permissions requires manual installation.

### Windows release checklist

Sign both the installed HeOCR.exe and the next MSI as described in [Signing the Windows app](windows-signing.md). Each must have a valid Authenticode signature and the same leaf certificate thumbprint. Before showing that an installer is ready, the app verifies both signatures, the MSI digest and its product version, including for a cached download. The helper waits for app exit, checks the MSI’s SHA-256 again while holding it open against writes, validates the signatures and checks WiX’s encoded product version before calling Windows Installer with `/i`, `/qn`, and `/norestart`. Leave the MSI upgrade identity stable. An unsigned app, certificate renewal, restricted PowerShell, or a machine-wide installation that requires elevation needs manual installation. The updater cannot sign anything or bypass Windows policy.

Before enabling a release, exercise a signed upgrade from a previous installation on each OS and confirm the new version on relaunch. Also exercise failed signatures, revocation of consent and a read-only installation. Ad-hoc developer builds cannot perform signed upgrades.
