# iPhone preview

The Briefcase app `mobile` shares the offline Hebrew and English reader,
result screens and saved history with
Android. Use **Open file** to pick a PDF, Word document or image from Files, or
**Photo library** to choose an image. The result share menu opens the iOS share
sheet with plain text, a `.txt` or `.docx` file, or the JSON record.

The screens are the shared ones, with an iPhone layer: `ios.css` (bars, toolbar,
grouped settings), and in `ios_device.py` SF Symbols drawn at launch, the
text size from Dynamic Type, the window tint, native menus for **Share** and
**Delete all**, and the edge swipe for Back. A reading ends only with
**Cancel**; the swipe leaves it alone.

From Photos or Files, share one supported file to **HeOCR** and choose **Save
to HeOCR**. Open or return to HeOCR to read the oldest waiting file. The
extension stores the input in a private App Group directory excluded from
backup. The app removes the queued copy after accepting it into its read
cache. Physical-device signing requires the configured App Group capability
on both App IDs and in both provisioning profiles.

## iOS build identity

`ios/identity.json` supplies the simulator defaults. For another Apple team,
copy that file outside the checkout and set `HEOCR_IOS_CONFIG` to its path.
Set `team_id`, `bundle_id`, `share_bundle_id` and `app_group` together.
The Share extension ID must begin with the full app ID followed by a dot.
Leave `team_id` null for a simulator-only configuration.

Run `python scripts/ios_patch_xcode.py` with the selected config after
creating or updating the Briefcase project. The patch applies the identifiers
to both Xcode targets. Keep the same `HEOCR_IOS_CONFIG` when running the
smoke test or archiving. For a custom bundle ID, launch with `simctl` using
the app's built `CFBundleIdentifier`.

The app embeds Tesseract 5.5.3 and the same traineddata pins used by the other
HeOCR apps. The iOS transport runs the released reader's recognition requests
in-process through the Tesseract C API. Photo detection and orientation use
the released engine's bundled weights with ncnn, as on Android. The existing
reader still owns model selection, page ordering, OCR records and export.
Reading settings offers **Handwriting** for weak single-line readings. The setting
starts off. The iPhone stages the v1.0 mobile INT8 student from its own pin under
`ios/handwriting/`. Android uses a narrower student with the same CPU bridge and decoder.
No model conversion runs on the iPhone.
The PDFium framework and NumPy wheels are pinned for both arm64 platforms. See
[third-party licences](../THIRD_PARTY_LICENSES.md#ios-app).

## Headless simulator build

Use an Apple-silicon Mac with Xcode, a matching iOS simulator runtime,
CMake, Ninja, Python 3.13 and Briefcase 0.4.7. The Tesseract workflow builds the native input
on GitHub's `xcode-27` runner using
`gh workflow run tesseract.yml --ref "$(git branch --show-current)" -f ios=true`. Extract its `ios-tesseract.tar.gz` into `build/ios-frameworks/`.
On a local build host, `scripts/build_ios_tesseract.py` produces the same two
framework directories and notices from pinned source. Add `-f verify_preview=true`
to the workflow command to build and smoke-test the simulator app after the
engine release tag and matching PyPI wheel are public. Android and iOS use
the same version, source commit and wheel SHA-256 in `tesseract/pins.json`.

The staging command also builds the ncnn and reduced ONNX Runtime frameworks
from pinned source for iPhone and simulator. It converts the two photo models
from the pinned wheel. Install `flatbuffers==25.12.19` in the build Python
for ONNX Runtime's operator-list tooling. `ORT_SRC` can point to an existing
checkout of the pinned ONNX Runtime commit.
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
python scripts/ios_patch_xcode.py
briefcase build iOS -a mobile --test --no-input
scripts/ios_smoke.sh build/mobile/ios/xcode/build/Debug-iphonesimulator/HeOCR.app dist/ios-smoke
briefcase update iOS -a mobile --no-input
briefcase build iOS -a mobile --no-input
```

The smoke runs native item providers for an image and a file URL on a fresh
simulator. The test app exercises the private App Group handoff, Files picker
selection and cancellation, all four native share payloads, offline DNS
blocking, Hebrew image OCR, a PDF text layer and OCR of a scanned PDF. It
compares the result text for three photo orientations with desktop 0.4.7.
It also checks the bars' position, the symbols, both native menus and Back.
The providers and picker selections use the invented garden fixtures.

## VisionKit scanner prototype

On a supported iPhone, **Camera** offers **Scan a document** and **Take a
photo**. VisionKit returns ordered, cropped page images. HeOCR assembles them
into a multipage TIFF for its existing offline reader. The single-photo
camera remains available, and devices without a camera use Photos.

| | VisionKit on iOS | HeOCR camera screen on Android |
|---|---|---|
| Capture and review | System document camera with multipage capture, crop and review | HeOCR’s CameraX controls, page framing, steady-page guidance and crop review |
| Controls | iOS owns the capture controls, wording and screen layout | HeOCR owns the wording, frame, stability criteria, torch and fallback |
| Integration | Native controller plus an ordered image handoff to the existing reader | HeOCR maintains the camera, page geometry, perspective crop and review code |

VisionKit is the better fit for an iPhone-native first pass. It supplies the
document capture and review workflow without an iOS camera-screen port. Use
the custom camera design if HeOCR needs the same frame guidance and capture
criteria across platforms. Headless tests verify the ordered-page handoff
with invented UIImages. Capture, crop UI and permissions still need a physical
iPhone check because the simulator has no document-camera hardware.
[Apple's VisionKit document camera](https://developer.apple.com/documentation/visionkit/vndocumentcameraviewcontroller)

## TestFlight archive and upload

App Store Connect's ITMS-90725 warning for 0.4.7 (1) sets April 2027 as the
start of its iOS 27 SDK upload requirement. Use Xcode 27 for the next archive
on a compatible Mac. It requires macOS Tahoe 26.6 or later. Prefix the Briefcase
build and archive commands with `DEVELOPER_DIR` for that Xcode installation.
Confirm the selected SDK and inspect `DTSDKName` in the archive's app and Share
extension plists before export. Both should start with `iphoneos27.`.
[Apple’s Xcode requirements](https://developer.apple.com/xcode/system-requirements/)

The stager and archive script check the public engine tag against the pinned
commit and resolve the matching PyPI wheel. The downloaded or cached wheel
must match the pinned SHA-256.

After staging and running the simulator smoke, build the normal Briefcase app
to select its `mobile` entry point. Use a fresh output directory per archive.

```sh
heocr_xcode=/Applications/Xcode_27.2.app/Contents/Developer
DEVELOPER_DIR="$heocr_xcode" xcrun --sdk iphoneos --show-sdk-version
DEVELOPER_DIR="$heocr_xcode" briefcase update iOS -a mobile --no-input
python scripts/ios_patch_xcode.py
DEVELOPER_DIR="$heocr_xcode" briefcase build iOS -a mobile --no-input
DEVELOPER_DIR="$heocr_xcode" scripts/ios_testflight.sh --dry-run dist/ios-archive-check
```

The dry run builds an arm64 device archive with an ad hoc signature,
verifies both targets' identity and the privacy manifest, and writes the
export options. It uses no Apple account credentials.
For an authorised internal upload, use the local identity config with the
selected team's ID, registered App IDs, App Group and App Store Connect app
record. Set `HEOCR_IOS_ASC_ENV_FILE` and `HEOCR_IOS_ASC_KEY_FILE` to that
team's 0600 credentials and private-key files outside the repository.
The credentials file supplies `ASC_KEY_ID` and `ASC_ISSUER_ID`.
Run `DEVELOPER_DIR="$heocr_xcode" scripts/ios_testflight.sh --upload dist/ios-internal`.
After the build processes, confirm it is assigned to the internal group
**HeOCR testers**.

The archive privacy manifest declares on-device file metadata access, elapsed
time measurement, and the free-space display. The generated iOS `Info.plist`
records the approved encryption exemption with
`ITSAppUsesNonExemptEncryption = false`. Review the declaration if the app's
cryptography or bundled dependencies change.
