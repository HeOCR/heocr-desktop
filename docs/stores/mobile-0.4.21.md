# HeOCR 0.4.21 mobile internal builds (whole handwritten pages)

Both apps use the public [HeOCR 0.4.21 wheel](https://pypi.org/project/heocr/0.4.21/)
from [the engine tag](https://github.com/HeOCR/heocr/tree/v0.4.21).
New in the apps: the 5 MB page segmenter graph (`android/segmenter`, shared by the iPhone build) and the reduced runtime with its operators, which
heocr 0.4.20 and later accept through `register_phone_runtime`, so a whole handwritten page is read on the phone. The table reader,
table detector and handwriting readers are byte-identical to 0.4.18 (checked in the wheel and pins). Both phones pin the handwriting
word prior (`8ad5e9c9…`, unchanged). The engine's new line router (186 KB) is not staged on the phones: without its file it names nothing.
Saved settings are preserved. Handwriting starts off on iOS.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.21 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.21` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.21 with version code 42100. The iOS marketing
   version is 0.4.21 for the app and its Share extension. Use a fresh iOS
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

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/42100.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/42100.txt)
  release notes to version code 42100, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.21 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.21-py3-none-any.whl` | `0170f07dba9f03ae93b16366289b3968ccbb1e0b2c3f627b87fc30023517452f` |
| `heocr-0.4.21.tar.gz` | `2b065c37da8285bad575321922a3c158d1a04aaefec5564a3c65e70b1b685f66` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.21/)
and verify their hashes before building or distributing release apps.

## App Store review approval

Shay approved submitting iOS 0.4.21 for App Store review on 2026-12-19, in his own words in the lead chat:
"כן, תגישו ל-App Store" ("Yes, submit to the App Store"). TestFlight build 0.4.21 (1) was uploaded as
internal-only (`testFlightInternalTestingOnly`) and cannot be submitted, so the App Store submission uses
build 0.4.21 (2), exported without that option from the same commit (`3faec14`). The release type is manual:
a public release after approval is a separate decision.
