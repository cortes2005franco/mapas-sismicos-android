#!/usr/bin/env bash
set -euo pipefail
root="$HOME/.buildozer/android/platform"
dest="$root/android-ndk-r28c"
mkdir -p "$root"
archive="$HOME/.cache/mapas-ndk/android-ndk-r28c-linux.zip"
mkdir -p "$(dirname "$archive")"
url="https://dl.google.com/android/repository/android-ndk-r28c-linux.zip"
checksum=a7b54a5de87fecd125a17d54f73c446199e72a64
size=722261334
verify() {
    [[ -f "$archive" ]] && [[ "$(stat -c%s "$archive")" == "$size" ]] &&
    printf '%s  %s\n' "$checksum" "$archive" | sha1sum -c -
}
if ! verify; then
    rm -f "$archive"
    for attempt in 1 2 3; do
        echo "NDK download attempt $attempt of 3 (official Google source)"
        curl --fail --location --show-error --connect-timeout 30 \
             --speed-time 90 --speed-limit 16384 --max-time 480 \
             --progress-bar --continue-at - --output "$archive" "$url" &
        transfer=$!
        while kill -0 "$transfer" 2>/dev/null; do
            bytes=0
            if [[ -f "$archive" ]]; then bytes=$(stat -c%s "$archive"); fi
            echo "NDK received: $bytes / $size bytes"
            sleep 15
        done
        if wait "$transfer"; then
            if verify; then break; fi
            echo "Downloaded NDK failed integrity verification; restarting."
            rm -f "$archive"
        else
            echo "NDK transfer interrupted; will retry."
            if [[ -f "$archive" && "$(stat -c%s "$archive")" -ge "$size" ]]; then
                rm -f "$archive"
            fi
        fi
        sleep 3
    done
    verify || { echo "ERROR: official NDK download did not complete or verify."; exit 1; }
fi
stage="$(mktemp -d "$root/.ndk-stage.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
echo "Extracting verified Android NDK..."
unzip -q "$archive" -d "$stage"
test -x "$stage/android-ndk-r28c/toolchains/llvm/prebuilt/linux-x86_64/bin/clang"
grep -q '28.2.13676358' "$stage/android-ndk-r28c/source.properties"
rm -rf "$dest"
mv "$stage/android-ndk-r28c" "$dest"
echo "Android NDK r28c installed: $(du -sh "$dest" | cut -f1)"
