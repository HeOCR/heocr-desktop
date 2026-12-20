#!/bin/sh
# Invoked by the Briefcase Xcode target after assembling its Python packages.
set -eu

root=$(cd "$(dirname "$0")/.." && pwd)
target="$TARGET_BUILD_DIR/$FRAMEWORKS_FOLDER_PATH"
mkdir -p "$target"
/bin/cp "$root/ios/PrivacyInfo.xcprivacy" "$TARGET_BUILD_DIR/$UNLOCALIZED_RESOURCES_FOLDER_PATH/"
/bin/sh "$root/scripts/ios_finalize_numpy.sh" "$target" "$TARGET_BUILD_DIR/$UNLOCALIZED_RESOURCES_FOLDER_PATH"
for framework in Tesseract pdfium HeOCRPhoto onnxruntime HeOCRHandwriting; do
    source="$root/build/ios-frameworks/$PLATFORM_NAME/$framework.framework"
    destination="$target/$framework.framework"
    test -f "$source/$framework"
    ditto "$source" "$destination"
    if [ "${CODE_SIGNING_ALLOWED:-NO}" = YES ] && [ -n "${EXPANDED_CODE_SIGN_IDENTITY:-}" ]; then
        codesign --force --sign "$EXPANDED_CODE_SIGN_IDENTITY" --timestamp=none "$destination"
    fi
done
# Python's _ssl and _hashlib embed OpenSSL, which App Store Connect lists as a commonly used SDK (ITMS-91061): each needs its own manifest.
for framework in _ssl _hashlib; do
    destination="$target/$framework.framework"
    test -f "$destination/$framework"
    /bin/cp "$root/ios/OpenSSLPrivacyInfo.xcprivacy" "$destination/PrivacyInfo.xcprivacy"
    if [ "${CODE_SIGNING_ALLOWED:-NO}" = YES ] && [ -n "${EXPANDED_CODE_SIGN_IDENTITY:-}" ]; then
        codesign --force --sign "$EXPANDED_CODE_SIGN_IDENTITY" --timestamp=none "$destination"
    fi
done
