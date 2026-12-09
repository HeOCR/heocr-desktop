#!/usr/bin/env bash
# Run while reading an invented fixture on a disposable root-enabled emulator.
# Group rows by sample. Sum PSS across the app and its OCR children. Summing RSS
# can count the same pages in the app and a newly forked child before exec.
set -euo pipefail

device=${1:?Provide the serial of a root-enabled headless emulator}
[[ $device =~ ^emulator-[0-9]+$ ]] || { printf '%s\n' 'An emulator serial is required.' >&2; exit 2; }

adb -s "$device" shell -T sh -s <<'ANDROID'
set -eu
app=io.github.heocr.heocr_mobile
[ "$(id -u)" = 0 ] || { echo 'An emulator with root ADB is required.' >&2; exit 2; }
uid=$(stat -c %u "/data/user/0/$app")
echo 'sample,pid,ppid,name,rss_kib,pss_kib'
while true; do
    sample=$(date +%s.%N)
    ps -A -o PID,PPID,UID,NAME,RSS | awk -v uid="$uid" '$3 == uid && $5 > 0' |
    while read -r pid parent owner name rss; do
        pss=$(awk '/^Pss:/{print $2;exit}' "/proc/$pid/smaps_rollup" 2>/dev/null) || pss=
        # A child can exit between ps and smaps_rollup. Leave PSS empty for that row.
        printf '%s,%s,%s,%s,%s,%s\n' "$sample" "$pid" "$parent" "$name" "$rss" "$pss"
    done
    sleep .025
done
ANDROID
