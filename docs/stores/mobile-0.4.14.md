# HeOCR 0.4.14 mobile internal builds

Both apps use the public HeOCR 0.4.14 engine wheel, a SHA-256-pinned v1.2
student ORT graph for each platform and the released decoder. The handwriting
option starts off.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.14 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.14` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.14 with version code 41400. The iOS marketing
   version is 0.4.14 for the app and its Share extension. Use a fresh iOS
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

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/41400.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/41400.txt)
  release notes to version code 41400, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.14 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.14-py3-none-any.whl` | `7d24ea3a3297c06bc9b2ce96686e1ee6aaff45e6c96904fe0edd74c75dad3f9b` |
| `heocr-0.4.14.tar.gz` | `8be13a0b146c265c615ed664b2f8a0f7f7476cd2498841d4a56a8f00aaf0db62` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.14/)
and verify their hashes before building or distributing release apps.
