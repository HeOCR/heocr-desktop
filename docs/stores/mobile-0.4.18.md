# HeOCR 0.4.18 mobile internal builds

Both apps use the public [HeOCR 0.4.18 wheel](https://pypi.org/project/heocr/0.4.18/)
from [the engine tag](https://github.com/HeOCR/heocr/tree/v0.4.18).
No new models: both apps keep the 0.4.17 table reader, table detector and handwriting readers. Android uses the 7.79 MB INT8 handwriting reader
(v1.4A). Both phones pin 0.4.18's handwriting word prior (`8ad5e9c9…`).
Saved settings are preserved. Handwriting starts off on iOS.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.18 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.18` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.18 with version code 41800. The iOS marketing
   version is 0.4.18 for the app and its Share extension. Use a fresh iOS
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

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/41800.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/41800.txt)
  release notes to version code 41800, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.18 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.18-py3-none-any.whl` | `8b778ffc378bdbeb9123bd1d50c0d0f3ae6aa6fca79db90e93db2fe0544d0d86` |
| `heocr-0.4.18.tar.gz` | `65d761699a5b37b13febe9b73411a70a10111bc691bc87013e9853e91d40f00f` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.18/)
and verify their hashes before building or distributing release apps.

## App Store review approval

Shay approved submitting iOS 0.4.18 for App Store review on 2026-12-19, in his own words in the lead chat:
"כן, תגישו ל-App Store" ("Yes, submit to the App Store"). TestFlight build 0.4.18 (1) was uploaded as
internal-only (`testFlightInternalTestingOnly`) and cannot be submitted, so the App Store submission uses
build 0.4.18 (2), exported without that option from the same commit (`3faec14`). The release type is manual:
a public release after approval is a separate decision.
