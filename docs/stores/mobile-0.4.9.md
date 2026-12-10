# HeOCR 0.4.9 mobile internal builds

Both apps use the public HeOCR 0.4.9 engine wheel, the same SHA-256-pinned v1.2
student ORT graph and the released decoder. The handwriting option starts off.

## Versions and checks

1. When HeOCR 0.4.9 is published, run `python scripts/bump_heocr.py 0.4.9`.
   This checks the public tag, the exact PyPI wheel, and the app's engine and
   model compatibility before changing the pins. The Android version is 0.4.9
   with version code 40900. The iOS marketing version is 0.4.9 for both the
   app and its Share extension. Use a fresh iOS build number for any later
   upload of this version.
2. On Android, use the [Android workflow](../../.github/workflows/android.yml)
   to run the native handwriting, API 34 and API 35 smoke checks and build
   the release AAB. Use the existing upload-key signing path on the merged
   commit and verify the AAB signature plus application ID and version.
3. On iOS, use the [preview and archive recipe](../ios-preview.md) to run the
   headless simulator smoke and device archive check. Verify the app and Share
   extension versions, their signatures and the pinned model. Use the
   configured Apple team and signing identity for the distribution build.

## Internal store metadata

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/40900.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/40900.txt)
  release notes to version code 40900, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.9 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.
