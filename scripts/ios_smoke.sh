#!/bin/bash
# Run only a Briefcase test build, using a disposable headless simulator.
set -euo pipefail
app=$1
output=$2
mkdir -p "$output"
info="$app/Info.plist"
test "$(/usr/libexec/PlistBuddy -c 'Print :MainModule' "$info")" = tests.mobile
bundle=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$info")
test "$bundle" = io.github.heocr.mobile

runtime=$(xcrun simctl list runtimes available -j | python3 -c '
import json, sys
r = json.load(sys.stdin)["runtimes"]
eligible = [x for x in r if x["isAvailable"] and ".iOS-" in x["identifier"]]
if not eligible:
    sys.exit("Install an iOS simulator runtime with xcodebuild before running the smoke.")
print(max(eligible, key=lambda x: tuple(map(int, x["version"].split("."))))["identifier"])
')
sim=$(xcrun simctl create "HeOCR headless smoke" com.apple.CoreSimulator.SimDeviceType.iPhone-17 "$runtime")
log_stream=
cleanup() {
    if [[ -n $log_stream ]]; then
        kill "$log_stream" >/dev/null 2>&1 || true
        wait "$log_stream" >/dev/null 2>&1 || true
    fi
    xcrun simctl terminate "$sim" "$bundle" >/dev/null 2>&1 || true
    xcrun simctl shutdown "$sim" >/dev/null 2>&1 || true
    xcrun simctl delete "$sim" >/dev/null 2>&1 || true
}
trap cleanup EXIT

xcrun simctl boot "$sim"
xcrun simctl bootstatus "$sim" -b
xcrun simctl install "$sim" "$app"
python_logs='process == "HeOCR" AND senderImagePath ENDSWITH "/Python"'
xcrun simctl spawn "$sim" log stream --level info --style compact --predicate "$python_logs" > "$output/app.log" 2>&1 &
log_stream=$!
xcrun simctl launch --console "$sim" "$bundle" > "$output/console.log" 2>&1 &
launcher=$!
deadline=$((SECONDS + 120))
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
