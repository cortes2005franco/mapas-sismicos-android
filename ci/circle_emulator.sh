#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
API="$1"
[[ "$API" == 29 || "$API" == 34 ]]

unzip -oq mapas_sismicos_android_ci_v36.zip -d .
# Atlas geográfico real puede necesitar unos minutos para extraerse.
sed -i 's/seq 1 90/seq 1 360/' mapas_sismicos_android_ci_v36/ci/android_emulator_smoke.sh
# Real activity launch timing from adb. Also record the Python UI marker.
sed -i 's/adb shell am start -n/adb shell am start -W -n/' mapas_sismicos_android_ci_v36/ci/android_emulator_smoke.sh
cat >> mapas_sismicos_android_ci_v36/ci/android_emulator_smoke.sh <<'SH'
adb shell am force-stop "$PKG"
adb logcat -c
adb shell am start -W -n "$PKG/org.kivy.android.PythonActivity" | tee ci_resultados/arranque_android.txt
for i in $(seq 1 30); do
  if adb logcat -d -v brief | grep 'MAPAS_UI_LISTA' > ci_resultados/interfaz_lista.txt; then
    cat ci_resultados/interfaz_lista.txt
    break
  fi
  sleep 1
done
test -s ci_resultados/interfaz_lista.txt
SH

(cd circle-output && sha256sum -c SHA256SUMS)
mkdir -p mapas_sismicos_android_ci_v36/bin
cp circle-output/Mapas-Sismicos-Android.apk mapas_sismicos_android_ci_v36/bin/
SDK="$(command -v sdkmanager)"
AVD="$(command -v avdmanager)"
EMULATOR="$(command -v emulator)"
test -x "$SDK" && test -x "$AVD" && test -x "$EMULATOR"
test -r /dev/kvm && test -w /dev/kvm
IMAGE="system-images;android-$API;google_apis;x86_64"
# CircleCI Android images already provide Android SDK and accepted licenses.
"$SDK" "$IMAGE" "platform-tools" "emulator"
printf 'no\n' | "$AVD" create avd --force --name mapas-test --package "$IMAGE"
mkdir -p /tmp/mapas-emulator
"$EMULATOR" -avd mapas-test -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect -accel on -memory 2048 > /tmp/mapas-emulator/boot.log 2>&1 &
PID=$!
trap 'adb emu kill >/dev/null 2>&1 || true; kill "$PID" 2>/dev/null || true' EXIT
timeout 240 adb wait-for-device
booted=0
for i in $(seq 1 120); do
    if [[ "$(adb shell getprop sys.boot_completed | tr -d '\r')" == 1 ]]; then booted=1; break; fi
    if ! kill -0 "$PID" 2>/dev/null; then cat /tmp/mapas-emulator/boot.log; exit 1; fi
    sleep 2
done
test "$booted" = 1
test "$(adb shell getprop ro.build.version.sdk | tr -d '\r')" = "$API"
adb shell settings put global window_animation_scale 0
adb shell settings put global transition_animation_scale 0
adb shell settings put global animator_duration_scale 0
adb shell input keyevent 82 || true
cd mapas_sismicos_android_ci_v36
bash ci/android_emulator_smoke.sh
