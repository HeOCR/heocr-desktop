# Desktop release checklist

## Prepare 0.4.16

1. Wait for the final HeOCR v0.4.16 tag and PyPI wheel. Run `python scripts/bump_heocr.py 0.4.16` on the release branch. Review the wheel SHA-256, engine tag commit, Tesseract transport, model pins, licences and shared mobile changes. The Windows product version must be 0.4.1600. Never publish an RC under a final version.
2. Complete the [bilingual notes](release-notes/0.4.16.md) with changes from the final engine. Confirm that the desktop upgrade remains opt-in, the daily check defaults on and model downloads ask first. Test offline launch, refusal, changed-file reuse and rollback. Review and merge the release PR. The mobile apps have their own release decisions.
3. Freeze the full green main SHA. Use that same SHA for both builds. Any change requires new verification. Windows is unsigned (manual install) while SignPath is not configured at all. If any SignPath variable or the API token is set, all four must be, and the build is signed with manual approval or fails.

## Verify real files before asking lead to tag

- **Windows.** Run `gh workflow run release.yml --ref main -f version=0.4.16 -f commit="$sha"` for the approved green commit. The workflow verifies that the MSI and its extracted desktop launcher are unsigned, checks the product version and smoke-tests the launcher. Retain the run URL, artifact ID and windows-verification.json with both hashes. Confirm the MSI hash and the `unsigned-manual` policy before tagging. Test a manual upgrade from 0.4.15 and check that the updater refuses automatic installation on unsigned Windows builds.
- **Mac.** Use a fresh checkout at the same SHA on the maintainer’s Mac. Run `python3 scripts/release_check.py 0.4.16 "$sha"` before building. With approval use `scripts/release_mac.sh build/tess/macos-arm64 build/tess/macos-x86_64` with both Tesseract artifacts from that revision. Verify the Apple acceptance records for the app and DMG. The script checks the final signed, stapled DMG and mounts it read-only. It checks Gatekeeper, the signing team, bundle ID, version and stapled ticket of the app inside. Retain build/notarize/mac-verification.json, the DMG and its matching appcast.xml. Verify the signed app on Apple Silicon and Intel. Use the approved build scheduler for heavy local builds.
- **Both.** On macOS exercise a signed upgrade. On Windows verify manual installation and refusal of unsigned automatic updates. Test a fresh profile, explicit opt-in, quit and relaunch, revoked consent, a wrong signer and an unwritable installation. Use an updater-equipped test source with a lower version for the automatic path. Public 0.4.15 and older clients need one manual upgrade. Keep the installers, model manifest and nine verified files unchanged. Give lead the SHA, run, verification records and upgrade results. Resolve every failure before tagging.

## After explicit lead approval

Only the approved revision may be tagged. A v-tag reuses the latest successful Release dispatch for the exact main commit and checks the run ID, version and MSI digest. Do not rerun signing between approval and tagging. Confirm the draft matches the approved receipt. If the artifact expired or another build replaced it, stop and repeat approval for the new hashes.

Attach the verified DMG and matching appcast.xml, checksums and release notes to the draft. Compare GitHub digests and sizes for both installers, feed, manifest and all nine model files to the retained records. Publish as stable and latest only with maintainer approval. Check the anonymous latest endpoint and that 0.4.16 does not offer itself. Keep the previous installers for recovery. Withdraw a bad offer and ship a higher corrected version instead of replacing bytes at the same release URL.
