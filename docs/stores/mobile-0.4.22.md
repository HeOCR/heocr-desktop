# HeOCR 0.4.22 mobile internal builds

Both apps use the public [HeOCR 0.4.22 wheel](https://pypi.org/project/heocr/0.4.22/)
from [the engine tag](https://github.com/HeOCR/heocr/tree/v0.4.22).
New in the apps: the engine pin only. heocr 0.4.22 lets the competing handwriting attempt use the phone's reader;
whole-page handwriting on phones is not claimed until a real-page phone check passes. The handwriting readers, tables
and handwriting word prior are as in 0.4.21.
Saved settings are preserved. Handwriting starts off on iOS.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.22 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.22` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.22 with version code 42200. The iOS marketing
   version is 0.4.22 for the app and its Share extension. Use a fresh iOS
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

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/42200.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/42200.txt)
  release notes to version code 42200, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.22 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.22-py3-none-any.whl` | `781af977e1c5015eb5e02061becacfc8e2db95867e55e30b817e4e4e4e6385a6` |
| `heocr-0.4.22.tar.gz` | `b5e47b2adcdeea0185a2070fa012d93d9aa06dc8af1c1c73a6e80f746a45281a` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.22/)
and verify their hashes before building or distributing release apps.
