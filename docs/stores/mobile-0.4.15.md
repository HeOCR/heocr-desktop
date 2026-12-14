# HeOCR 0.4.15 mobile internal builds

Both apps use the public HeOCR 0.4.15 engine wheel, a SHA-256-pinned v1.2
student ORT graph for each platform and the released decoder. The handwriting
option starts off.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.15 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.15` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.15 with version code 41500. The iOS marketing
   version is 0.4.15 for the app and its Share extension. Use a fresh iOS
   build number for any later upload of this version.
2. On Android, use the [Android workflow](../../.github/workflows/android.yml)
   to run the native handwriting, API 34 and API 35 smoke checks and build
   the release AAB. Use the existing upload-key signing path on the merged
   commit and verify the AAB signature plus application ID and version.
3. On iOS, use the [preview and archive recipe](../ios-preview.md) to run the
   headless simulator smoke and device archive check. Verify the app and Share
   extension versions, their signatures and the pinned model. Use the
   configured Apple team and signing identity for the distribution build.

## Internal store metadata

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/41500.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/41500.txt)
  release notes to version code 41500, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.15 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.15-py3-none-any.whl` | `d3fca23fa5b88e23d10709b0a7d4b5f1bebaa599b832da21dc59f46498cd06f8` |
| `heocr-0.4.15.tar.gz` | `24b7b3e8ff4f288dda20a6c7f4b5925f2c51440525aefa169025c60b82b9094f` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.15/)
and verify their hashes before building or distributing release apps.
