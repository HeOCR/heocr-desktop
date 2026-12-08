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

## TestFlight archive and upload

Before PyPI publication, place the pipeline candidate wheel in `build/wheels/`.
The iOS wheel pin records its SHA-256 and source commit. After publication the
stager can retrieve the matching wheel from PyPI. The archive script verifies
the wheel against the release pin. Match the staged app against the published
engine before any public distribution.

After staging and running the simulator smoke, build the normal Briefcase app
to select its `mobile` entry point. Use a fresh output directory per archive.

```sh
briefcase update iOS -a mobile --no-input
python scripts/ios_patch_xcode.py
briefcase build iOS -a mobile --no-input
scripts/ios_testflight.sh --dry-run dist/ios-archive-check
```

The dry run builds an arm64 device archive, verifies its release identity and
privacy manifest, and writes the export options. It requires no signing account.
With the bundle ID and App Store Connect app record in place, set
`HEOCR_IOS_TEAM_ID` to the app's Developer team ID and run
`scripts/ios_testflight.sh --upload dist/ios-internal`. The script uses the
owner's 0600 `appstoreconnect.env` and `appstoreconnect.p8` files under
`~/.config/heocr`, enables automatic provisioning, and uploads for internal
TestFlight. After the build processes, answer any outstanding export prompts
and confirm the build is assigned to the internal group **HeOCR testers**.

The archive privacy manifest declares on-device file metadata access, elapsed
time measurement, and the free-space display. The generated Xcode project
omits the template's automatic encryption exemption. The Python runtime
includes standard OpenSSL support, so review the actual export questions in
App Store Connect before distribution.
