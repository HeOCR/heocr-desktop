# HeOCR 0.4.17 mobile internal builds

Both apps use the public [HeOCR 0.4.17 wheel](https://pypi.org/project/heocr/0.4.17/)
from [the engine tag](https://github.com/HeOCR/heocr/tree/v0.4.17).
Both apps find tables on scanned pages and read their cells with the bundled
heocr-reader-table v1.0. Android uses the 7.79 MB INT8 handwriting reader
(v1.4A). Both phones pin 0.4.17's handwriting word prior (`8ad5e9c9…`).
Saved settings are preserved. Handwriting starts off on iOS.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.17 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.17` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.17 with version code 41700. The iOS marketing
   version is 0.4.17 for the app and its Share extension. Use a fresh iOS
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

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/41700.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/41700.txt)
  release notes to version code 41700, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.17 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.17-py3-none-any.whl` | `7be3da770ee688c4dd851a66ccd42fb7bfde927c2d4a30df75551365daa04633` |
| `heocr-0.4.17.tar.gz` | `942d6550f423b32f7a6d6297938464d5de00b90393e65f4edca686c981153d6e` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.17/)
and verify their hashes before building or distributing release apps.
