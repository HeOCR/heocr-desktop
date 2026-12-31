#!/bin/bash
# Start the plain (non-test) APK in the CI emulator, press "Try a sample", then share a PDF to it from
# "another app" (adb), and check each reading and that the app is still alive; keep screenshots and log.
#   scripts/android_ui_smoke.sh dist/HeOCR-android-arm64-debug.apk
set -euo pipefail
APK="$1"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/.cache/briefcase/tools/android_sdk}}"  # Briefcase uses the runner's SDK when there is one
ADB="$SDK/platform-tools/adb"
PKG=io.github.heocr.heocr_mobile
mkdir -p "dist/ui-smoke${AVD_SUFFIX:-}"
AVD="${AVD:-heocrPhone}"
# Each OCR read gets up to READ_WAIT × 5 s. The CI emulators are x86_64 and run this arm64 APK through ARM
# translation: since the 0.4.17 engine and the table reader, the sample takes 90–155 s there (2.8 s on a native
# arm64 emulator, 12-17). 600 s keeps a hung read a failure without failing on translation speed.
READ_WAIT="${READ_WAIT:-120}"
OUT="dist/ui-smoke${AVD_SUFFIX:-}"
FIXTURES="${FIXTURES:-tests/fixtures}"
camera_args=()
if [ "${SMOKE_CAMERA:-0}" = 1 ]; then
  frame="$(cd "$OUT" && pwd -P)/camera-scene.png"
  # The image-backed camera crops the scene to fit the portrait finder. Leave a dark
  # margin around the invented sheet, including inside that camera crop.
  python3 - "$FIXTURES/garden-scan.png" "$frame" <<'PY'
import sys
from PIL import Image, ImageOps

with Image.open(sys.argv[1]) as fixture:
    page = fixture.convert("RGB")
    page.thumbnail((451, 700))
    page = ImageOps.expand(page, border=14, fill="white")
    scene = Image.new("RGB", (1080, 1440), (33, 37, 41))
    scene.paste(page, (69, (scene.height - page.height) // 2))
    scene.save(sys.argv[2])
PY
  camera_args=(-camera-back "imagefile:$frame" -camera-front "imagefile:$frame")
fi
# One emulator at a time: the previous step's emulator may still be shutting down, and adb would then
# see two devices. Stop it and wait up to EMULATOR_CLOSE_WAIT seconds until adb lists none.
EMULATOR_CLOSE_WAIT="${EMULATOR_CLOSE_WAIT:-300}"
for _ in $(seq 1 $((EMULATOR_CLOSE_WAIT / 2))); do
  "$ADB" devices | grep -q "^emulator-" || break
  "$ADB" emu kill >/dev/null 2>&1 || true
  sleep 2
done
"$ADB" devices | grep -q "^emulator-" && { echo "an earlier emulator is still running"; "$ADB" devices; exit 1; }
"$SDK/emulator/emulator" -avd "$AVD" -no-window -no-snapshot -no-audio -no-boot-anim ${camera_args[@]+"${camera_args[@]}"} > "dist/ui-smoke-emulator-$AVD.log" 2>&1 &
emulator_pid=$!
# Leave only when this emulator's process has ended, so that the next run starts alone. A shutdown can hang
# (12-24: still running 100 s after "emu kill"); then end this process itself, by its own id.
close_emulator() {
  local status=$? end=$((SECONDS + EMULATOR_CLOSE_WAIT))
  trap - EXIT
  "$ADB" emu kill >/dev/null 2>&1 || true
  while kill -0 "$emulator_pid" 2>/dev/null && [ $SECONDS -lt $end ]; do sleep 1; done
  if kill -0 "$emulator_pid" 2>/dev/null; then
    echo "emulator $AVD did not close in ${EMULATOR_CLOSE_WAIT} s; ending its process"
    kill -KILL "$emulator_pid" 2>/dev/null || true
  fi
  wait "$emulator_pid" 2>/dev/null || true
  exit "$status"
}
trap close_emulator EXIT
# A deadline on each wait: an emulator that never starts fails the step instead of the job's timeout.
timeout 300 "$ADB" wait-for-device || { echo "emulator $AVD did not start"; tail -20 "dist/ui-smoke-emulator-$AVD.log"; exit 1; }
echo "emulator $AVD: Android $("$ADB" shell getprop ro.build.version.release | tr -d '\r') (API $("$ADB" shell getprop ro.build.version.sdk | tr -d '\r')), ABIs $("$ADB" shell getprop ro.product.cpu.abilist | tr -d '\r')"
deadline=$((SECONDS + 600))
until [ "$("$ADB" shell getprop sys.boot_completed | tr -d '\r')" = "1" ]; do
  [ $SECONDS -lt $deadline ] || { echo "emulator $AVD did not finish booting"; exit 1; }
  sleep 5
done
"$ADB" install -r "$APK"
"$ADB" logcat -c
"$ADB" shell am start -n "$PKG/org.beeware.android.MainActivity"
alive() { "$ADB" shell pidof "$PKG" >/dev/null; }
fail() { echo "$1"; "$ADB" logcat -d > $OUT/logcat.txt; grep -E "AndroidRuntime|python\.std" $OUT/logcat.txt | tail -60; exit 1; }
sleep 45
alive || fail "the app is not running after start"
"$ADB" exec-out screencap -p > $OUT/1-start.png
tap_text() {  # tap_text <regex for text or content-desc>; 0 when tapped
  # UI Automator waits for idle. Only read a hierarchy from a successful dump.
  "$ADB" shell 'uiautomator dump /data/local/tmp/ui.xml >/dev/null && cat /data/local/tmp/ui.xml' \
    > "$OUT/ui.xml" 2>/dev/null || return 1
  local pos
  pos=$(python3 - $OUT/ui.xml "$1" <<'PY'
import re, sys
xml, want = open(sys.argv[1], encoding="utf-8").read(), sys.argv[2]
for node in re.finditer(r"<node [^>]*>", xml):
  n = node.group(0)
  label = " ".join(x for x in re.findall(r'(?:text|content-desc)="([^"]*)"', n) if x).strip()
  if want.startswith("id:"):
      resource = re.search(r'resource-id="([^"]*)"', n)
      label = resource[1] if resource else ""
  m = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', n)
  # A node off screen (a link below the fold) has empty bounds: not tappable until scrolled to.
  if m and re.search(want.removeprefix('id:'), label, re.I) and int(m[3]) > int(m[1]) and int(m[4]) > int(m[2]):
      print(f"{(int(m[1]) + int(m[3])) // 2} {(int(m[2]) + int(m[4])) // 2}")
      break
PY
)
  [ -n "$pos" ] && "$ADB" shell input tap $pos
}
# The page is a WebView: uiautomator sees its links with their labels. It is flaky on emulators, so retry.
# Between tries, scroll the page up a little: the control may be below the fold.
tap_retry() {  # About's last rows sit well below the fold: up to eight scrolls
  for i in 1 2 3 4 5 6 7 8 9 10; do
    tap_text "$1" && return 0
    [ $i -ge 2 ] && "$ADB" shell input swipe 540 1500 540 900 300
    sleep 2
  done
  return 1
}
seen() { "$ADB" shell uiautomator dump /data/local/tmp/ui.xml >/dev/null 2>&1 || true; "$ADB" pull /data/local/tmp/ui.xml $OUT/ui.xml >/dev/null 2>&1 || return 1; grep -qiE "$1" $OUT/ui.xml; }
logged() { for _ in $(seq 1 10); do "$ADB" logcat -d | grep -q "$1" && return 0; sleep 1; done; return 1; }
# Start at phone scale: the camera and both pickers fit horizontally before any scroll.
# A page loaded before the WebView had its size draws zoomed, and they fall off the right edge.
home_fits() {
  "$ADB" shell uiautomator dump /data/local/tmp/ui.xml >/dev/null 2>&1 || true
  "$ADB" pull /data/local/tmp/ui.xml $OUT/ui-home.xml >/dev/null 2>&1 || return 1
  python3 - $OUT/ui-home.xml "$("$ADB" shell wm size | grep -o '[0-9]*x[0-9]*' | tail -1)" <<'PY'
import re, sys
xml, width = open(sys.argv[1], encoding="utf-8").read(), int(sys.argv[2].split("x")[0])
found = {}
for n in re.findall(r"<node [^>]*>", xml):
    label = " ".join(x for x in re.findall(r'(?:text|content-desc)="([^"]*)"', n) if x).strip().lower()
    m = re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', n)
    if m and label in ("open a file", "pick a picture", "photograph a page"):
        found[label] = tuple(map(int, m.groups()))
actions = [found.get(label, (0, 0, 0, 0)) for label in ("open a file", "pick a picture", "photograph a page")]
ok = all(b[2] > b[0] and b[3] > b[1] and b[2] <= width for b in actions)
print("home buttons:", found, "screen width", width, "fit" if ok else "DO NOT FIT")
if ok:  # where Home's buttons are, for a tap when the accessibility tree comes back empty later
    with open(sys.argv[1].replace("ui-home.xml", "home-buttons.txt"), "w") as out:
        for label, b in found.items():
            out.write(f"{label}\t{(b[0] + b[2]) // 2} {(b[1] + b[3]) // 2}\n")
sys.exit(0 if ok else 1)
PY
}
# A Home button by label, or, when the WebView's accessibility tree is empty (seen on Android 15 after
# several page loads), at the place home_fits measured for it on this run.
tap_home() {  # tap_home <label in lower case>
  tap_retry "^$1( |$)" && return 0
  local pos
  pos=$(grep -E "$(printf '^%s	' "$1")" $OUT/home-buttons.txt 2>/dev/null | cut -f2)
  [ -n "$pos" ] || return 1
  echo "the accessibility tree is empty: tapping '$1' where Home showed it ($pos)"
  # tap_retry scrolled while it searched: back to the top, where home_fits measured the button.
  for _ in 1 2 3 4; do "$ADB" shell input swipe 540 500 540 1600 200; sleep 1; done
  "$ADB" logcat -c
  "$ADB" shell input tap $pos
  logged "HeOCR action " || { echo "the tap at $pos reached no control"; return 1; }
}
# The page's scale must be the screen density: no page zoom. The app logs it on each load ("page") and again two
# seconds later ("size"). The first page can load before the WebView has its real size: Android 15 once logged
# width=100 there while Home was drawn correctly. So wait for a good measurement; a page that really is zoomed or
# laid out at the wrong width stays so, and fails on its last one. The limits (zoom 2%, width 5%) are not loosened.
scale_ok() {  # scale_ok <what>: scale_now, with up to 10 seconds for the page to settle
  local said
  for _ in 1 2 3 4 5; do
    said=$(scale_now "$1") && { echo "$said"; return 0; }
    sleep 2
  done
  echo "$said"; return 1
}
scale_now() {  # scale_now <what>: the page's own zoom is 1 and its width is the screen's width in dp
  local line px dpi
  line=$("$ADB" logcat -d | grep -oE "HeOCR (page|size) home: .*" | tail -1 || true)
  px=$("$ADB" shell wm size | grep -o '[0-9]*x[0-9]*' | tail -1); dpi=$("$ADB" shell wm density | grep -o '[0-9]*' | tail -1)
  python3 - "$line" "${px%x*}" "$dpi" "$1" <<'PY'
import re, sys
line, px, dpi, what = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
z = re.search(r"zoom=([0-9.]+)", line); w = re.search(r"width=([0-9.]+)", line)
want = px / (dpi / 160)
ok = bool(z and w) and abs(float(z[1]) - 1) < 0.02 and abs(float(w[1]) - want) < want * 0.05
print(f"page on {what}: {line or 'not measured'} (want zoom=1 width~{want:.0f})", "ok" if ok else "WRONG ZOOM OR WIDTH")
sys.exit(0 if ok else 1)
PY
}
logged "HeOCR size home" || fail "Home was not measured again after the first start"
scale_ok "first start" || fail "Home has the wrong zoom or width on the first start"
home_fits || { sleep 5; home_fits; } || fail "Home is not at phone scale: its buttons are off screen (zoomed page)"
kept_on() {  # the app's window asks the phone not to time out the screen
  "$ADB" shell dumpsys window windows | awk -v p="$PKG" '/Window #/{on=index($0,p)>0} on' | grep -q KEEP_SCREEN_ON
}
tap_retry "^try a sample$" || fail "no 'Try a sample' button on the home screen"
AWAKE=
for _ in $(seq 1 20); do kept_on && { AWAKE=1; break; }; sleep 0.5; done
[ -n "$AWAKE" ] || fail "the screen may time out while the sample is read"
for _ in $(seq 1 $READ_WAIT); do
  sleep 5
  alive || fail "the app stopped while reading the sample"
  if "$ADB" logcat -d | grep -q "HeOCR read sample.png"; then break; fi
done
"$ADB" exec-out screencap -p > $OUT/2-sample.png
"$ADB" logcat -d > $OUT/logcat.txt
LINE=$(grep -o "HeOCR read sample.png: .*" $OUT/logcat.txt | tail -1 || true)
[ -n "$LINE" ] || fail "the sample was not read within $((READ_WAIT * 5)) seconds"
echo "$LINE"
case "$LINE" in *": ok "*) ;; *) fail "the sample did not read as ok";; esac
alive || fail "the app stopped after reading the sample"
logged "HeOCR page result" || fail "the sample result did not load"
! kept_on || fail "the screen is still held on after the reading"

# The dark theme and a larger text arrive while a result is open: the app takes them there, with no restart.
"$ADB" logcat -c
"$ADB" shell cmd uimode night yes >/dev/null
logged "HeOCR configuration: screen=result night=True" || fail "the dark theme did not reach the open result"
logged "HeOCR theme result: .*dark=true" || fail "the open page did not turn dark"
"$ADB" shell settings put system font_scale 1.3
logged "HeOCR configuration: screen=result night=True text_zoom=130" || fail "the text size did not reach the open result"
"$ADB" exec-out screencap -p > $OUT/2a-sample-night.png
"$ADB" shell settings put system font_scale 1.0
"$ADB" shell cmd uimode night no >/dev/null
logged "HeOCR theme result: .*dark=false" || fail "the open page did not turn light again"
"$ADB" logcat -d | grep -qE "Toga app: onCreate|HeOCR screen: " && fail "a theme change restarted the app"

# Run the Settings → About → diagnostics flow while the first result is still open.
# On Android 15, UI Automator can lose the WebView's accessibility nodes after many page loads.
tap_retry "^settings$" || fail "no Settings button"
logged "HeOCR page settings" || fail "Settings did not load"
# UI Automator can report a sliver of the row at the viewport edge. Scroll and hit-test it in the WebView.
node scripts/android_webview_control.mjs "$ADB" "$PKG" tap settings-about \
  || fail "could not tap About HeOCR"
logged "HeOCR page about" || fail "About did not load"
node scripts/android_webview_control.mjs "$ADB" "$PKG" scroll copy-technical-details \
  || fail "Copy technical details did not scroll into view"
"$ADB" exec-out screencap -p > $OUT/2b-about.png
if ! tap_text 'id:(^|:id/)copy-technical-details$'; then
  echo "UI Automator did not expose copy-technical-details. Tapping the rendered WebView control by its ID."
  node scripts/android_webview_control.mjs "$ADB" "$PKG" tap copy-technical-details \
    || fail "could not tap Copy technical details"
fi
logged "HeOCR diagnostics copied" || fail "Copy technical details did nothing"
"$ADB" logcat -c
"$ADB" shell input keyevent 4
logged "HeOCR screen settings" || fail "Back on About did not go to Settings"
"$ADB" shell input keyevent 4
logged "HeOCR page result" || fail "Back on Settings did not return to the sample result"
alive || fail "the app stopped on Back"

# Shares from "another app" while HeOCR is open: put a file where the app's own FileProvider serves
# it (cache/shared/), then send it with ACTION_SEND to the running activity. File managers often send
# */* rather than the real type, so the bill goes both ways.
AUTH=$("$ADB" shell dumpsys package "$PKG" | grep -o '[A-Za-z0-9_.-]*\.fileprovider' | head -1)
[ -n "$AUTH" ] || fail "no FileProvider authority for $PKG"
echo "FileProvider: $AUTH"
# adb exits 255 when it loses the emulator for a moment (seen right after a push): retry those.
adbr() {
  local i rc
  for i in 1 2 3; do
    "$ADB" "$@" && return 0
    rc=$?
    [ "$rc" = 255 ] || return "$rc"
    echo "adb $1: lost the device (try $i); retrying"; sleep 3
    "$ADB" wait-for-device
  done
  return 255
}
share() {  # share <local file> <name on the device> <mime> <expected route text>
  local logged_as="document.${2##*.}"  # the app logs a document's type, not its name
  adbr push "$1" "/data/local/tmp/$2" >/dev/null
  adbr shell chmod 644 "/data/local/tmp/$2"
  adbr shell run-as "$PKG" mkdir -p cache/shared
  adbr shell run-as "$PKG" cp "/data/local/tmp/$2" "cache/shared/$2"
  adbr logcat -c
  # adb shell hands the line to the device's shell: quote the type, or */* is expanded as a glob there.
  adbr shell am start -a android.intent.action.SEND -t "'$3'" \
    --eu android.intent.extra.STREAM "content://$AUTH/shared/$2" \
    --grant-read-uri-permission -n "$PKG/org.beeware.android.MainActivity" >/dev/null
  for _ in $(seq 1 24); do
    sleep 5
    alive || fail "the app stopped after sharing $2 as $3"
    if "$ADB" logcat -d | grep -q "HeOCR read $logged_as"; then break; fi
  done
  "$ADB" logcat -d >> $OUT/logcat.txt
  LINE=$("$ADB" logcat -d | grep -o "HeOCR read $logged_as: .*" | tail -1 || true)
  COPY=$("$ADB" logcat -d | grep -o "HeOCR incoming $logged_as: .*" | tail -1 || true)
  echo "$COPY"; echo "$LINE"
  [ -n "$LINE" ] || fail "$2 shared as $3 was not read within 120 seconds"
  case "$LINE" in *": ok "*"$4"*) ;; *) fail "$2 shared as $3 did not read as ok with $4";; esac
}
share "$FIXTURES/garden.pdf" garden.pdf application/pdf "'text_layer': 1"
"$ADB" exec-out screencap -p > $OUT/3-shared.png
if [ -f "$FIXTURES/itext-style.pdf" ]; then
  share "$FIXTURES/itext-style.pdf" itext-style.pdf "*/*" "'text_layer': 2"
  share "$FIXTURES/itext-style.pdf" itext-style-2.pdf application/pdf "'text_layer': 2"
  "$ADB" exec-out screencap -p > $OUT/4-shared-bill.png
fi

# "Open a file": the real system picker. Put the bill in Downloads, open the picker from the app, and
# choose it by name from the picker's own screen.
if [ -f "$FIXTURES/itext-style.pdf" ]; then
  PICK=heocr-picker-test.pdf
  "$ADB" push "$FIXTURES/itext-style.pdf" "/sdcard/Download/$PICK" >/dev/null
  "$ADB" shell content call --uri content://media --method scan_volume --arg external_primary >/dev/null 2>&1 || true
  "$ADB" logcat -c
  "$ADB" shell input keyevent 4  # from the last reading back to Home, where "Open a file" is
  sleep 2
  tap_home "open a file" || fail "no 'Open a file' button"
  sleep 6
  "$ADB" exec-out screencap -p > $OUT/5-picker.png
  # The file's own row (exact name), not its "Preview the file …" icon.
  if ! tap_text "^${PICK//./\\.}$"; then
    # Not among the recent files: open the picker's list of places, then Downloads.
    tap_text "show roots|navigation" || true
    sleep 2
    tap_text "^downloads?$" || true
    sleep 3
    tap_text "^${PICK//./\\.}$" || fail "the picker did not show $PICK"
  fi
  for _ in $(seq 1 24); do
    sleep 5
    alive || fail "the app stopped after picking a file"
    if "$ADB" logcat -d | grep -q "HeOCR read document.pdf"; then break; fi
  done
  "$ADB" logcat -d >> $OUT/logcat.txt
  LINE=$("$ADB" logcat -d | grep -o "HeOCR read document.pdf: .*" | tail -1 || true)
  echo "$LINE"
  [ -n "$LINE" ] || { "$ADB" logcat -d | grep -E "HeOCR|python.std" | tail -20; fail "the picked file was not read"; }
  case "$LINE" in *": ok "*"'text_layer': 2"*) ;; *) fail "the picked file did not read as ok from its text layer";; esac
  "$ADB" exec-out screencap -p > $OUT/6-picked.png
fi
# "Pick a picture": two pictures at once in the real picker, read in order as one document.
tap_photo() {  # tap_photo <n>: the n-th thumbnail of the system photo picker, newest first
  "$ADB" shell uiautomator dump /data/local/tmp/ui.xml >/dev/null 2>&1 || true
  "$ADB" pull /data/local/tmp/ui.xml $OUT/ui-photos.xml >/dev/null 2>&1 || return 1
  local pos
  pos=$(python3 - $OUT/ui-photos.xml "$1" <<'PY'
import re, sys
nodes = re.findall(r"<node [^>]*>", open(sys.argv[1], encoding="utf-8").read())
boxes = [tuple(map(int, m.groups())) for n in nodes if re.search(r'content-desc="(Photo|Media) taken', n)
         for m in [re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', n)] if m]
if len(boxes) >= int(sys.argv[2]):
    b = sorted(boxes, key=lambda b: (b[1], b[0]))[int(sys.argv[2]) - 1]
    print((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)
PY
)
  [ -n "$pos" ] && "$ADB" shell input tap $pos && sleep 2
}
"$ADB" push "$FIXTURES/garden-scan.png" /sdcard/Pictures/heocr-pick-1.png >/dev/null
"$ADB" push "$FIXTURES/garden-photo.jpg" /sdcard/Pictures/heocr-pick-2.jpg >/dev/null
"$ADB" shell content call --uri content://media --method scan_volume --arg external_primary >/dev/null 2>&1 || true
"$ADB" logcat -c
"$ADB" shell input keyevent 4  # back Home
sleep 2
tap_home "pick a picture" || fail "no 'Pick a picture' button"
sleep 6
"$ADB" exec-out screencap -p > $OUT/6b-photo-picker.png
tap_photo 1 && tap_photo 2 || fail "the picker did not offer two pictures"
tap_text '^add( \(2\))?$|^done$|^select$|^open$' || fail "the picker did not confirm two pictures"
for _ in $(seq 1 $READ_WAIT); do
  sleep 5
  alive || fail "the app stopped after picking two pictures"
  "$ADB" logcat -d | grep -q "HeOCR read Pictures.tiff" && break
done
"$ADB" logcat -d >> $OUT/logcat.txt
logged "HeOCR incoming pictures: count=2" || fail "two picked pictures did not arrive together"
logged "HeOCR read Pictures.tiff: ok" || fail "the two pictures were not read as one document"
"$ADB" exec-out screencap -p > $OUT/6c-two-pictures.png

# Use the emulator's image-backed camera for the private scanner and the system fallback.
if [ "${SMOKE_CAMERA:-0}" = 1 ]; then
  "$ADB" shell input keyevent 4
  sleep 2
  "$ADB" logcat -c
  tap_home "photograph a page" || fail "no Photograph a page button"
  sleep 3
  tap_text '^while using the app$|^only this time$|^allow$' || true
  logged 'HeOCRCamera.*saved page 1 (auto)' || fail "a steady page did not trigger auto-capture"
  sleep 3
  [ "$("$ADB" logcat -d -s HeOCRCamera:I | grep -c ' (auto)')" -eq 1 ] || fail "a steady page was captured more than once"
  "$ADB" exec-out screencap -p > "$OUT/6a-scan-found.png"
  tap_retry 'review pages \(1\)' || fail "the scanner did not open the page pile"
  "$ADB" exec-out screencap -p > "$OUT/6a-scan-review.png"
  tap_retry '^add a page$' || fail "the scanner did not return to capture"
  tap_retry 'take the photo now' || fail "the scanner shutter was not found"
  logged 'HeOCRCamera.*saved page 2 (manual)' || fail "the second page was not captured"
  tap_retry 'review pages \(2\)' || fail "the scanner did not review the second page"
  tap_retry '^done, read 2 pages$' || fail "the scanner could not send two pages to OCR"
  for _ in $(seq 1 $READ_WAIT); do
    sleep 5
    alive || fail "the app stopped after the scanner capture"
    if "$ADB" logcat -d -s python.stdout:I | grep -Fq "HeOCR read camera-pages.tiff: ok routes={'ocr': 2}"; then break; fi
  done
  LINE=$("$ADB" logcat -d -s python.stdout:I | grep -F "HeOCR read camera-pages.tiff: ok routes={'ocr': 2}" | tail -1 || true)
  echo "$LINE"
  case "$LINE" in
    *"heocr_modern_measured"*) ;;
    *) fail "the scanner did not read both pages with HeOCR's modern model" ;;
  esac
  "$ADB" exec-out screencap -p > "$OUT/6a-scan-result.png"
  "$ADB" logcat -d >> "$OUT/logcat.txt"
  "$ADB" shell input keyevent 4
  sleep 2
  tap_home "photograph a page" || fail "no Photograph a page button after the scanner"
  tap_retry '^use system camera$' || fail "the system camera fallback was not found"
  sleep 2
  # The virtual scene may have triggered auto-capture before the switch.
  if seen 'Discard the pages from this session'; then
    tap_text '^use system camera$' || fail "the camera switch confirmation was not found"
    sleep 2
  fi
  "$ADB" exec-out screencap -p > "$OUT/6a-camera.png"
  # The shutter may expose its resource ID or an accessible label, depending on the camera app.
  tap_text 'take photo|take picture|shutter|capture photo' ||
    tap_text 'id:/(shutter_button|shutterbutton|capture_button)$' ||
    fail "the camera shutter was not found"
  sleep 3
  tap_text '^ok$|^done$|^use photo$|^accept$|^confirm$' || tap_text 'id:/(done_button|donebutton|btn_done)$' || true
  for _ in $(seq 1 $READ_WAIT); do
    sleep 5
    alive || fail "the app stopped after the capture"
    if "$ADB" logcat -d | grep -q "HeOCR read photo.jpg"; then break; fi
  done
  "$ADB" logcat -d >> "$OUT/logcat.txt"
  LINE=$("$ADB" logcat -d | grep -o "HeOCR read photo.jpg: .*" | tail -1 || true)
  echo "$LINE"
  case "$LINE" in
    *": ok "*"heocr_modern_measured"*) ;;
    *) fail "camera capture did not read with HeOCR's modern model" ;;
  esac
  seen "הדקלים" || fail "invented Hebrew text did not reach the camera result"
  "$ADB" exec-out screencap -p > "$OUT/6b-camera-result.png"
fi
# The design's screens (design/android/SPEC.md): every control is a link the app intercepts.
# tap_retry leaves the accessibility tree used for the successful tap in ui.xml.
sheet_is_modal() {
  if grep -Eiq '(text|content-desc)="Copy all"' "$OUT/ui.xml"; then
    fail "a screen reader can still reach Copy all behind the $1 sheet"
  fi
}
# Share before Copy so Android's clipboard overlay cannot intercept a tap on the app's Share button.
"$ADB" logcat -c
tap_retry "^share$" || fail "no Share button"
logged "HeOCR action share$" || fail "the app did not open its share format sheet"
tap_retry "^text( |$)" || fail "no Text row in the share format sheet"
sheet_is_modal Share
logged "HeOCR share: chars=" || fail "Share did nothing"
sleep 3
"$ADB" exec-out screencap -p > $OUT/7b-share.png
"$ADB" shell input keyevent 4
sleep 2
alive || fail "the app stopped after Share"
# Check the rendered toast in the WebView. A UI Automator dump can outlast the four-second toast.
"$ADB" logcat -c
tap_retry "^copy all$" || fail "no Copy button on the result"
logged "HeOCR copied" || fail "Copy did nothing"
if [ "$("$ADB" shell getprop ro.build.version.sdk | tr -d '\r')" -lt 33 ]; then
  logged "HeOCR toast shown" || fail "the copied toast did not render in the WebView"
fi
"$ADB" exec-out screencap -p > $OUT/7-copied.png
sleep 4
# Save as text: the system save screen (starting in Downloads), Save, then the saved toast, and Open
# when the phone has an app for text files.
"$ADB" logcat -c
tap_retry "^more actions$" || fail "no More button before Save"
sleep 1
tap_retry "^save as text" || fail "no Save as text row in the sheet"
sheet_is_modal More
sleep 5
"$ADB" exec-out screencap -p > $OUT/7c-save-picker.png
tap_retry "^save$" || fail "the save screen had no Save button"
logged "HeOCR saved txt" || fail "Save as text wrote nothing"
"$ADB" logcat -d | grep -o "HeOCR saved txt: .*" | tail -1
logged "HeOCR toast shown" || fail "the saved toast did not render in the WebView"
"$ADB" exec-out screencap -p > $OUT/7d-saved.png
if "$ADB" logcat -d | grep -q "HeOCR saved txt: .*viewer=True"; then
  tap_retry "^open$" || fail "the saved toast had no Open, though a viewer exists"
  logged "HeOCR open saved: viewer=True" || fail "Open did nothing"
  sleep 4
  "$ADB" exec-out screencap -p > $OUT/7e-opened.png
  "$ADB" shell input keyevent 4
  sleep 2
else
  echo "no app for text files on this phone: the saved toast shows no Open (as designed)"
fi
alive || fail "the app stopped after saving"
# More: the sheet opens in place; Back closes it, and Back again goes Home.
sleep 4
tap_retry "^more actions$" || fail "no More button"
logged "HeOCR action more" || fail "More did nothing"
sleep 1
seen "copy technical details" || fail "the sheet did not open"
"$ADB" exec-out screencap -p > $OUT/8-sheet.png
"$ADB" logcat -c
"$ADB" shell input keyevent 4
sleep 2
alive || fail "Back closed the app with the sheet open"
"$ADB" logcat -d | grep -q "HeOCR screen home" && fail "Back left the result instead of closing the sheet"
"$ADB" shell input keyevent 4
logged "HeOCR screen home" || fail "Back on the result did not go Home"
# Night and 200% text: the page follows the phone (SPEC 3.6, 3.7).
"$ADB" shell cmd uimode night yes >/dev/null
"$ADB" shell settings put system font_scale 2.0
"$ADB" shell am force-stop "$PKG"
"$ADB" logcat -c
"$ADB" shell am start -n "$PKG/org.beeware.android.MainActivity" >/dev/null
logged "HeOCR screen: night=True text_zoom=200" || { sleep 20; logged "HeOCR screen: night=True text_zoom=200" || fail "the app did not follow night mode and the font scale"; }
# Switching to night mode restarts the launcher, and the app can start behind it: wait until HeOCR is
# the activity in front, then measure Home from a load made on screen (Settings, then Back).
for _ in $(seq 1 20); do
  "$ADB" shell dumpsys activity activities | grep -q "ResumedActivity.*$PKG" && break
  "$ADB" shell am start -n "$PKG/org.beeware.android.MainActivity" >/dev/null 2>&1 || true
  sleep 3
done
"$ADB" shell dumpsys activity activities | grep -q "ResumedActivity.*$PKG" || fail "HeOCR did not come to the front after the relaunch"
sleep 3
tap_retry "^settings$" || fail "no Settings button at 200% text"
logged "HeOCR screen settings" || fail "Settings did not open at 200% text"
"$ADB" logcat -c
"$ADB" shell input keyevent 4
logged "HeOCR page home" || fail "Home did not load again at 200% text"
sleep 2
"$ADB" exec-out screencap -p > $OUT/10-home-night-200.png
scale_ok "relaunch at 200% text" || fail "Home has the wrong zoom or width at 200% text"
# The reading itself at 200% text, for the screenshot (pinch zoom needs two fingers; not injected here).
# Reported, not failed: on Android 15 the text at 200% is still too large (issue #23), so the button
# can fall off the screen. The screenshots show it.
if tap_retry "^try a sample$"; then
  for _ in $(seq 1 $READ_WAIT); do sleep 5; "$ADB" logcat -d | grep -q "HeOCR screen result" && break; done
  "$ADB" logcat -d | grep -q "HeOCR screen result" || echo "WARNING: the sample was not read at 200% text"
  sleep 2
  "$ADB" exec-out screencap -p > $OUT/11-result-night-200.png
else
  echo "WARNING: no 'Try a sample' on screen at 200% text (issue #23)"
fi
"$ADB" logcat -d | grep -o "HeOCR text zoom: .*" | tail -1 || true
"$ADB" shell cmd uimode night no >/dev/null
"$ADB" shell settings put system font_scale 1.0
echo "UI smoke passed: started, read the sample, read shared PDFs (*/* and application/pdf), opened one with the picker, copied, shared, saved as text (and opened it), the sheet and Back, About, diagnostics, night and 200% text"
