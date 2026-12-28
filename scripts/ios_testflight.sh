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
team=$(PYTHONPATH="$root/scripts" python3 -c 'from ios_identity import load_identity; print(load_identity().team_id or "")')
if [[ $mode == --upload ]]; then
    : "${team:?Set team_id in the iOS identity config before enabling signing.}"
    env_file="${HEOCR_IOS_ASC_ENV_FILE:?Set HEOCR_IOS_ASC_ENV_FILE to the selected team’s credentials file.}"
    key_file="${HEOCR_IOS_ASC_KEY_FILE:?Set HEOCR_IOS_ASC_KEY_FILE to the selected team’s private key file.}"
fi
mkdir -p "$2"
output=$(cd "$2" && pwd -P)
archive="$output/HeOCR.xcarchive"
options="$output/ExportOptions.plist"
test ! -e "$archive" || { echo 'Choose an output directory without an existing archive.' >&2; exit 1; }

python3 - "$root/scripts" <<'PY'
import sys

sys.path.insert(0, sys.argv[1])
from assemble_resources import heocr_wheel

heocr_wheel(mobile=True)
PY
python3 "$root/scripts/ios_patch_xcode.py"

archive_args=(-project "$project" -scheme HeOCR -configuration Release -destination 'generic/platform=iOS'
              -derivedDataPath "$output/DerivedData" -archivePath "$archive")
if [[ $mode == --upload ]]; then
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
    xcode_private "${archive_args[@]}" "${auth[@]}" CODE_SIGN_STYLE=Automatic archive
else
    # The app and its embedded extension need matching signatures for archive validation.
    xcodebuild "${archive_args[@]}" CODE_SIGN_STYLE=Manual CODE_SIGNING_ALLOWED=YES \
        CODE_SIGN_IDENTITY=- AD_HOC_CODE_SIGNING_ALLOWED=YES archive
fi

PYTHONPATH="$root/scripts" python3 - "$root/pyproject.toml" "$archive" "$options" <<'PY'
import hashlib
import json
import plistlib
import sys
import tomllib
from email.parser import BytesParser
from pathlib import Path

from assemble_resources import PINS
from ios_identity import load_identity

project, archive, options = sys.argv[1:]
identity = load_identity()
app = Path(archive) / "Products/Applications/HeOCR.app"
with open(project, "rb") as stream:
    version = tomllib.load(stream)["tool"]["briefcase"]["app"]["mobile"]["version"]
info = plistlib.loads((app / "Info.plist").read_bytes())
if (info["CFBundleIdentifier"], info["CFBundleShortVersionString"], info["MainModule"]) != (
        identity.bundle_id, version, "mobile"):
    sys.exit("The archive does not contain the requested release app.")
share = plistlib.loads((app / "PlugIns/HeOCRShare.appex/Info.plist").read_bytes())
if (share["CFBundleIdentifier"], share["CFBundleShortVersionString"], share["CFBundleVersion"]) != (
        identity.share_bundle_id, version, info["CFBundleVersion"]):
    sys.exit("The archive does not contain the requested Share extension.")
if info["HeOCRShareGroup"] != identity.app_group or share["HeOCRShareGroup"] != identity.app_group:
    sys.exit("The archive does not use the configured App Group.")
if (app / "app/tests").exists():
    sys.exit("The archive contains test sources.")
if info.get("ITSAppUsesNonExemptEncryption") is not False:
    sys.exit("The archive is missing HeOCR's approved encryption exemption.")
privacy = plistlib.loads((app / "PrivacyInfo.xcprivacy").read_bytes())
if privacy["NSPrivacyTracking"] or privacy["NSPrivacyCollectedDataTypes"]:
    sys.exit("The archive does not match the reviewed no-data-collection manifest.")
engine_version = PINS["heocr_mobile_wheel"]["version"]
engine = app / f"app_packages/heocr-{engine_version}.dist-info/METADATA"
if not engine.is_file() or BytesParser().parsebytes(engine.read_bytes())["Version"] != engine_version:
    sys.exit(f"The archive does not contain the pinned HeOCR {engine_version} engine.")
resources = app / "app/heocr_mobile/resources"
model = resources / "models/handwriting/reader.ort"
graph_pin = Path(project).parent / "ios/handwriting/pins.json"
pins = json.loads(graph_pin.read_bytes())
if not model.is_file() or hashlib.sha256(model.read_bytes()).hexdigest() != pins["model_sha256"]:
    sys.exit("The archive does not contain the pinned mobile handwriting graph.")
priors = model.with_name("priors.json.gz")
if not priors.is_file() or hashlib.sha256(priors.read_bytes()).hexdigest() != pins["priors_sha256"]:
    sys.exit("The archive does not contain the pinned handwriting priors.")
with open(options, "wb") as stream:
    plistlib.dump({"method": "app-store-connect", "destination": "upload", "teamID": identity.team_id or "DRYRUNONLY",
                   "signingStyle": "automatic", "testFlightInternalTestingOnly": True,
                   "uploadSymbols": False}, stream)
print(f"Validated {version} device archive and TestFlight export options.")
PY
plutil -lint "$options"
codesign --verify --deep --strict "$archive/Products/Applications/HeOCR.app"
if [[ $mode == --upload ]]; then
    xcode_private -exportArchive -archivePath "$archive" -exportOptionsPlist "$options" \
        -exportPath "$output/distribution" "${auth[@]}"
else
    echo 'Dry run finished. No credentials were read and no upload was attempted.'
fi
