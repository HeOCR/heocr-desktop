#!/bin/bash
# Archive the staged Briefcase device app and optionally upload it to internal TestFlight.
set +x
set -euo pipefail

if [[ $# != 2 || ( $1 != --dry-run && $1 != --upload ) ]]; then
    printf 'Usage: %s --dry-run|--upload OUTPUT_DIRECTORY\n' "$0" >&2
    exit 2
fi
mode=$1
root=$(cd "$(dirname "$0")/.." && pwd -P)
project="$root/build/mobile/ios/xcode/HeOCR.xcodeproj"
test -d "$project" || { echo 'Create and stage the Briefcase iOS project first.' >&2; exit 1; }
mkdir -p "$2"
output=$(cd "$2" && pwd -P)
archive="$output/HeOCR.xcarchive"
options="$output/ExportOptions.plist"
test ! -e "$archive" || { echo 'Choose an output directory without an existing archive.' >&2; exit 1; }

python3 - "$root/scripts" <<'PY'
import sys

sys.path.insert(0, sys.argv[1])
from assemble_resources import heocr_wheel

heocr_wheel(pin_key="heocr_ios_wheel")
PY

archive_args=(-project "$project" -scheme HeOCR -configuration Release -destination 'generic/platform=iOS'
              -derivedDataPath "$output/DerivedData" -archivePath "$archive")
if [[ $mode == --upload ]]; then
    env_file="$HOME/.config/heocr/appstoreconnect.env"
    key_file="$HOME/.config/heocr/appstoreconnect.p8"
    for path in "$env_file" "$key_file"; do
        if [[ ! -f $path || -L $path || $(stat -f %Lp "$path") != 600 ]]; then
            echo 'App Store Connect signing files must exist with mode 600.' >&2
            exit 1
        fi
    done
    # shellcheck disable=SC1090
    source "$env_file"
    : "${HEOCR_IOS_TEAM_ID:?Set HEOCR_IOS_TEAM_ID to the app’s Apple Developer team ID.}"
    if [[ ! ${ASC_KEY_ID:-} =~ ^[A-Z0-9]+$ || ! ${ASC_ISSUER_ID:-} =~ ^[0-9a-fA-F-]+$ ]]; then
        echo 'Invalid App Store Connect key configuration.' >&2
        exit 1
    fi
    export ASC_KEY_ID ASC_ISSUER_ID
    export HEOCR_ASC_KEY_PATH="$key_file"
    auth=(-allowProvisioningUpdates -authenticationKeyPath "$key_file" -authenticationKeyID "$ASC_KEY_ID"
          -authenticationKeyIssuerID "$ASC_ISSUER_ID")
    # Keep Xcode's diagnostics, including errors, without printing authentication arguments.
    xcode_private() {
        xcodebuild "$@" 2>&1 | python3 -c '
import os
import sys
hidden = [os.environ[key] for key in ("ASC_KEY_ID", "ASC_ISSUER_ID", "HEOCR_ASC_KEY_PATH")]
for line in sys.stdin:
    for value in hidden:
        line = line.replace(value, "[redacted]")
    print(line, end="", flush=True)
'
    }
    team="$HEOCR_IOS_TEAM_ID"
    xcode_private "${archive_args[@]}" "${auth[@]}" "DEVELOPMENT_TEAM=$team" CODE_SIGN_STYLE=Automatic archive
else
    team=DRYRUNONLY
    xcodebuild "${archive_args[@]}" CODE_SIGNING_ALLOWED=NO EXPANDED_CODE_SIGN_IDENTITY=- archive
fi

python3 - "$root/pyproject.toml" "$archive" "$options" "$team" <<'PY'
import plistlib
import sys
import tomllib
from pathlib import Path

project, archive, options, team = sys.argv[1:]
app = Path(archive) / "Products/Applications/HeOCR.app"
with open(project, "rb") as stream:
    version = tomllib.load(stream)["tool"]["briefcase"]["app"]["mobile"]["version"]
info = plistlib.loads((app / "Info.plist").read_bytes())
if (info["CFBundleIdentifier"], info["CFBundleShortVersionString"], info["MainModule"]) != (
        "io.github.heocr.mobile", version, "mobile"):
    sys.exit("The archive does not contain the requested release app.")
if (app / "app/tests").exists():
    sys.exit("The archive contains test sources.")
if info.get("ITSAppUsesNonExemptEncryption") is not False:
    sys.exit("The archive is missing HeOCR's approved encryption exemption.")
privacy = plistlib.loads((app / "PrivacyInfo.xcprivacy").read_bytes())
if privacy["NSPrivacyTracking"] or privacy["NSPrivacyCollectedDataTypes"]:
    sys.exit("The archive does not match the reviewed no-data-collection manifest.")
engine = app / f"app_packages/heocr-{version}.dist-info/METADATA"
if not engine.is_file():
    sys.exit("The archive does not contain the requested HeOCR engine.")
with open(options, "wb") as stream:
    plistlib.dump({"method": "app-store-connect", "destination": "upload", "teamID": team,
                   "signingStyle": "automatic", "testFlightInternalTestingOnly": True,
                   "uploadSymbols": False}, stream)
print(f"Validated {version} device archive and TestFlight export options.")
PY
plutil -lint "$options"
if [[ $mode == --upload ]]; then
    codesign --verify --deep --strict "$archive/Products/Applications/HeOCR.app"
    xcode_private -exportArchive -archivePath "$archive" -exportOptionsPlist "$options" \
        -exportPath "$output/distribution" "${auth[@]}"
else
    echo 'Dry run finished. No credentials were read and no upload was attempted.'
fi
