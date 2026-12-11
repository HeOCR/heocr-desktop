# HeOCR 0.4.11 mobile internal builds

Both apps use the public HeOCR 0.4.11 engine wheel, a SHA-256-pinned v1.2
student ORT graph for each platform and the released decoder. The handwriting
option starts off.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.11 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.11` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.11 with version code 41100. The iOS marketing
   version is 0.4.11 for the app and its Share extension. Use a fresh iOS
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

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/41100.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/41100.txt)
  release notes to version code 41100, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.11 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.11-py3-none-any.whl` | `df8c13547caad5ce9aca81b2dd9faaf0d312877585f9af01b9c8c5b0c282cfdd` |
| `heocr-0.4.11.tar.gz` | `62c8f6a9e164329b4cad59e122003d9adc5ebd073b314e34e52dc72c46f3017a` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.11/)
and verify their hashes before building or distributing release apps.
