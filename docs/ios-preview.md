# iPhone preview

The Briefcase app `mobile` uses bundle ID `io.github.heocr.mobile`. It shares
the Android app's offline Hebrew and English screens, saved readings and export
formats. It uses the system Files, Photos, camera and sharing interfaces. The
Android custom scanner and incoming share target are platform-specific.

The app embeds Tesseract 5.5.3 and the same traineddata pins used by the other
HeOCR apps. The iOS transport runs the released reader's recognition requests
in-process through the Tesseract C API. The existing reader still owns model
selection, page ordering, OCR records and export. The PDFium framework and
NumPy wheels are pinned for both arm64 platforms. See
[third-party licences](../THIRD_PARTY_LICENSES.md#ios-app).

## Headless simulator build

Use an Apple-silicon Mac with Xcode, an iOS 26 runtime, Python 3.13 and Briefcase
0.4.7. The Tesseract workflow can build the native input on GitHub using
`gh workflow run tesseract.yml --ref "$(git branch --show-current)" -f ios=true`. Extract its `ios-tesseract.tar.gz` into `build/ios-frameworks/`.
On a local build host, `scripts/build_ios_tesseract.py` produces the same two
framework directories and notices from pinned source.

Use the release model environment when staging uncached models. Credentials
stay outside the checkout. The command also accepts the previously verified
Android model cache when present. Apple's simulator runtime can be installed
with `xcodebuild -downloadPlatform iOS -architectureVariant arm64`.

If Xcode 26.3 reports that SDK build `23C57` cannot use the installed iOS 26.2
runtime `23C52`, pair them with
`xcrun simctl runtime match set iphoneos26.2 23C52 --sdkBuild 23C57`.

```sh
python scripts/prepare_ios.py
briefcase create iOS -a mobile --no-input
python scripts/ios_patch_xcode.py
briefcase build iOS -a mobile --no-input
```

Run `briefcase update iOS -a mobile --no-input` after staging updated sources.
Use `xcrun simctl boot`, `install`, `launch` and `io screenshot` for manual
checks. These commands work without opening Xcode or Simulator.

## Invented-document smoke

```sh
briefcase update iOS -a mobile --test --no-input
briefcase build iOS -a mobile --test --no-input
scripts/ios_smoke.sh build/mobile/ios/xcode/build/Debug-iphonesimulator/HeOCR.app dist/ios-smoke
briefcase update iOS -a mobile --no-input
briefcase build iOS -a mobile --no-input
```

The test bundle verifies offline DNS blocking, Hebrew OCR on an imported image,
Copy and JSON output, a PDF text layer and OCR of a scanned PDF. It supplies
invented file selections through the Files picker’s native delegate on a fresh
simulator. Test the system camera on an iPhone.

## Signing

The simulator uses the local Xcode build and requires no distribution
credentials. Use the app's Apple Developer team for the device archive.
Make the archive with automatic signing and
`xcodebuild -allowProvisioningUpdates`, passing the App Store Connect
authentication key path, key ID and issuer ID from the private release
configuration. Keep those credentials outside the repository and command
logs. Internal TestFlight requires the App Store Connect app record and a
successful signed upload.
