# HeOCR 0.4.16 mobile internal builds

Both apps use the public [HeOCR 0.4.16 wheel](https://pypi.org/project/heocr/0.4.16/)
from [the engine tag](https://github.com/HeOCR/heocr/tree/v0.4.16).
Android starts in Print first mode and tries the bundled INT8 reader on weak
single-line readings. Saved settings are preserved. Handwriting starts off on iOS.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.16 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.16` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.16 with version code 41600. The iOS marketing
   version is 0.4.16 for the app and its Share extension. Use a fresh iOS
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

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/41600.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/41600.txt)
  release notes to version code 41600, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.16 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.16-py3-none-any.whl` | `c0bce78b2cf96c294ff3d9c23803ce3ab0364f26bb967a2ad2765a906ff981ab` |
| `heocr-0.4.16.tar.gz` | `23e1e776ab9ddc7048be47e2b70f020385a6bad9e6355629f3ac9870d1a3adde` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.16/)
and verify their hashes before building or distributing release apps.
