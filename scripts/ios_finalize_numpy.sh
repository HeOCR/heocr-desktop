#!/bin/sh
# Validate NumPy's framework metadata after Briefcase wraps the native extensions.
set -eu

frameworks=$1
resources=$2

# NumPy ships these for compiling third-party extensions. HeOCR only needs the
# already linked runtime frameworks in its iOS app bundle.
rm -f -- "$resources/app_packages/numpy/_core/lib/libnpymath.a" \
    "$resources/app_packages/numpy/random/lib/libnpyrandom.a"

for framework in "$frameworks"/numpy.*.framework; do
    test -d "$framework" || { echo 'The bundled NumPy frameworks are missing.' >&2; exit 1; }
    info="$framework/Info.plist"
    executable=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleExecutable' "$info")
    build_info=$(xcrun vtool -show-build -arch arm64 "$framework/$executable")
    minimum_os=$(printf '%s\n' "$build_info" | awk '$1 == "minos" {print $2}')
    test -n "$minimum_os" || { echo "No minimum iOS version in $executable." >&2; exit 1; }
    existing=$(/usr/libexec/PlistBuddy -c 'Print :MinimumOSVersion' "$info")
    if [ "$existing" != "$minimum_os" ]; then
        plutil -replace MinimumOSVersion -string "$minimum_os" "$info"
        if [ "${CODE_SIGNING_ALLOWED:-NO}" = YES ] && [ -n "${EXPANDED_CODE_SIGN_IDENTITY:-}" ]; then
            codesign --force --sign "$EXPANDED_CODE_SIGN_IDENTITY" --timestamp=none "$framework"
        fi
    fi
done
