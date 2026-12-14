#!/bin/bash
# Run only a Briefcase test build, using a disposable headless simulator.
set -euo pipefail
app=$1
output=$2
family=${3:-iPhone}  # iPhone or iPad: the app ships for both
mkdir -p "$output"
app=$(cd "$app" && pwd -P)
output=$(cd "$output" && pwd -P)
root=$(cd "$(dirname "$0")/.." && pwd -P)
info="$app/Info.plist"
test "$(/usr/libexec/PlistBuddy -c 'Print :MainModule' "$info")" = tests.mobile
bundle=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$info")
group=$(/usr/libexec/PlistBuddy -c 'Print :HeOCRShareGroup' "$info")
PYTHONPATH="$root/scripts" python3 - "$app" <<'PY'
import plistlib
import sys
from pathlib import Path

from ios_identity import load_identity

identity = load_identity()
app = Path(sys.argv[1])
for package, bundle in ((app, identity.bundle_id), (app / "PlugIns/HeOCRShare.appex", identity.share_bundle_id)):
    info = plistlib.loads((package / "Info.plist").read_bytes())
    if (info["CFBundleIdentifier"], info["HeOCRShareGroup"]) != (bundle, identity.app_group):
        sys.exit(f"{package.name} does not match the iOS identity config")
PY

sdk_version=$(xcrun --sdk iphonesimulator --show-sdk-version)
sim_target=$(xcrun simctl list runtimes available -j | python3 -c '
import json, sys
runtimes = json.load(sys.stdin)["runtimes"]
preferred_device = "com.apple.CoreSimulator.SimDeviceType.iPhone-17"
eligible = [
    (runtime, device["identifier"])
    for runtime in runtimes if runtime["isAvailable"] and ".iOS-" in runtime["identifier"]
    for device in runtime["supportedDeviceTypes"] if device["productFamily"] == sys.argv[2]
]
if not eligible:
    sys.exit(f"Install an {sys.argv[2]} simulator runtime with xcodebuild before running the smoke.")
runtime, device = max(eligible, key=lambda pair: (
    pair[0]["version"] == sys.argv[1], tuple(map(int, pair[0]["version"].split("."))), pair[1] == preferred_device,
))
print(runtime["identifier"], device)
' "$sdk_version" "$family")
read -r runtime device <<< "$sim_target"
printf 'Smoke simulator: %s on %s\n' "$device" "$runtime"
sim=$(xcrun simctl create "HeOCR headless smoke" "$device" "$runtime")
log_stream=
scratch=
cleanup() {
    if [[ -n $log_stream ]]; then
        kill "$log_stream" >/dev/null 2>&1 || true
        wait "$log_stream" >/dev/null 2>&1 || true
    fi
    xcrun simctl terminate "$sim" "$bundle" >/dev/null 2>&1 || true
    xcrun simctl shutdown "$sim" >/dev/null 2>&1 || true
    xcrun simctl delete "$sim" >/dev/null 2>&1 || true
    if [[ -n $scratch ]]; then
        rm -r -- "$scratch"
    fi
}
trap cleanup EXIT

xcrun simctl boot "$sim"
xcrun simctl bootstatus "$sim" -b
xcrun simctl install "$sim" "$app"
test -x "$app/PlugIns/HeOCRShare.appex/HeOCRShare"
inbox="$(xcrun simctl get_app_container "$sim" "$bundle" "$group")/Shared Documents"
scratch=$(mktemp -d "$output/.share-smoke.XXXXXX")
xcrun --sdk iphonesimulator swiftc -target arm64-apple-ios17.0-simulator \
    -sdk "$(xcrun --sdk iphonesimulator --show-sdk-path)" \
    "$root/ios/share/ShareInbox.swift" "$root/ios/share/Smoke.swift" -o "$scratch/share-smoke"
xcrun simctl spawn "$sim" "$scratch/share-smoke" "$app/app/heocr_mobile/resources/sample/sample.png" \
    "$app/app/tests/fixtures/garden.pdf" "$inbox" | tee "$output/providers.log"
python_logs='process == "HeOCR" AND senderImagePath ENDSWITH "/Python"'
xcrun simctl spawn "$sim" log stream --level info --style compact --predicate "$python_logs" > "$output/app.log" 2>&1 &
log_stream=$!
xcrun simctl launch --console "$sim" "$bundle" > "$output/console.log" 2>&1 &
launcher=$!
# Only a hang guard: the app's smoke fails on its own when a read exceeds its runner-scaled allowance.
deadline=$((SECONDS + 900))
while (( SECONDS < deadline )); do
    if grep -q HEOCR_IOS_SMOKE_OK "$output/app.log"; then
        xcrun simctl io "$sim" screenshot "$output/result.png"
        cat "$output/app.log"
        exit 0
    fi
    if grep -q HEOCR_IOS_SMOKE_FAILED "$output/app.log" || ! kill -0 "$launcher" 2>/dev/null; then
        break
    fi
    sleep 2
done
xcrun simctl io "$sim" screenshot "$output/failed.png" || true
cat "$output/console.log"
xcrun simctl spawn "$sim" log show --last 5m --style compact --predicate "$python_logs" || cat "$output/app.log"
exit 1
