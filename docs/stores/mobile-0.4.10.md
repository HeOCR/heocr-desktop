# HeOCR 0.4.10 mobile internal builds

Both apps use the public HeOCR 0.4.10 engine wheel, the same SHA-256-pinned v1.2
student ORT graph and the released decoder. The handwriting option starts off.

## Versions and checks

1. Before merging this bump, check the public HeOCR 0.4.10 PyPI record
   against the approved wheel and sdist SHA-256 hashes below. Confirm the
   public `v0.4.10` engine tag points to the commit in `tesseract/pins.json`.
   The Android version is 0.4.10 with version code 41000. The iOS marketing
   version is 0.4.10 for the app and its Share extension. Use a fresh iOS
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

- Play Console: copy the [English](../../fastlane/metadata/android/en-US/changelogs/41000.txt)
  and [Hebrew](../../fastlane/metadata/android/iw-IL/changelogs/41000.txt)
  release notes to version code 41000, then use the **Internal testing** track.
- TestFlight: use the [English](../../fastlane/metadata/ios/en-US/what_to_test.txt)
  and [Hebrew](../../fastlane/metadata/ios/he/what_to_test.txt) text for **What
  to Test** on the processed 0.4.10 build. The archive export uses
  `testFlightInternalTestingOnly`. Confirm the build is available to the
  existing **HeOCR testers** internal group.
- Store review, external testers and public track promotion require Shay's
  separate approval.

## Approved release artifacts

| PyPI file | SHA-256 |
|---|---|
| `heocr-0.4.10-py3-none-any.whl` | `438fc4f36c257bb800411f43265d8d76ffd642f2d55ce9e4d23b5200de5f55ef` |
| `heocr-0.4.10.tar.gz` | `8c0a063a8029a1d52b7b76c762bc5d2cefbb91442659fb5e05d761316a81d5f5` |

Wait for both files to appear on [PyPI](https://pypi.org/project/heocr/0.4.10/)
and verify their hashes before building or distributing release apps.
