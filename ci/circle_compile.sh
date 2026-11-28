#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
export GITHUB_WORKSPACE="$PWD"

set -euo pipefail
python3 ci/android_assets.py --bundle
test -s mapas_sismicos_android_ci_v36/cartografia_base.zip
echo "Atlas mundial completo incluido antes de ejecutar Buildozer"

set -euo pipefail
# Esta rama incluye el arreglo upstream de wheels Android (PR #3366).
git clone --depth 1 --branch develop https://github.com/kivy/python-for-android.git p4a-develop
python3 - <<'PY'
from pathlib import Path
source = Path("p4a-develop/pythonforandroid/build.py").read_text(encoding="utf-8")
assert "pip, platforms, indices, env = state" in source
assert "'--only-binary=:all:'" in source
assert "*platforms, *indices, _env=env" in source
spec = Path("mapas_sismicos_android_ci_v36/buildozer.spec")
original = spec.read_text(encoding="utf-8")
expected = "requirements = python3,kivy,pillow,pyshp,shapely,pyjnius"
assert expected in original, "Cambió el archivo base buildozer.spec"
original = original.replace(expected, expected + ",charset-normalizer==2.1.1")
# Mantener android.minapi y android.ndk_api alineados para empaquetar.
import re
min_match = re.search(r"(?m)^\s*android\.minapi\s*=\s*(\d+)\s*$", original)
ndk_match = re.search(r"(?m)^\s*android\.ndk_api\s*=\s*(\d+)\s*$", original)
assert min_match and ndk_match, "Faltan opciones de API en buildozer.spec"
assert min_match.group(1) == "29" and ndk_match.group(1) == "24", (
    f"API inesperada: min={min_match.group(1)}, ndk={ndk_match.group(1)}"
)
original = re.sub(r"(?m)^(\s*android\.ndk_api\s*=\s*)24(\s*)$", r"\g<1>29\g<2>", original, count=1)
print("NDK API ajustada de 24 a 29 para coincidir con Android mínimo 29.")

original = re.sub(r"(?m)^[ \t]*android\.ndk(?:_path)?[ \t]*=.*$", "", original)
original += "\nandroid.ndk = 28c\nandroid.ndk_path = /home/user/.buildozer/android/platform/android-ndk-r28c\n"
original += "p4a.source_dir = /home/user/hostcwd/p4a-develop\n"
spec.write_text(original, encoding="utf-8")
print("python-for-android develop: instalación por plataforma Android comprobada.")
print("Se utilizará p4a.source_dir y se conservarán los archivos originales de la app.")
PY
git -C p4a-develop log -1 --format='%h %cd %s' --date=short

set -euo pipefail
mkdir -p "$HOME/.buildozer" "$GITHUB_WORKSPACE/.ci-cmake"
# El GEOS de python-for-android usa cmake_minimum_required anterior a CMake 4.
# El parámetro debe pasarse a cmake como -D (una variable de entorno NO funciona).
cat > "$GITHUB_WORKSPACE/.ci-cmake/cmake" <<'CM_WRAPPER'
#!/bin/sh
exec /usr/bin/cmake -DCMAKE_POLICY_VERSION_MINIMUM=3.5 "$@"
CM_WRAPPER
chmod +x "$GITHUB_WORKSPACE/.ci-cmake/cmake"
printf "charset-normalizer==2.1.1\npip==25.3\n" > "$GITHUB_WORKSPACE/mapas_sismicos_android_ci_v36/ci-pip-constraints.txt"
# Detailed output to expose native downloads and compilation progress.
sed -i 's/^log_level = [0-9]*$/log_level = 2/' mapas_sismicos_android_ci_v36/buildozer.spec
grep -q '^log_level = 2
# El runner Ubuntu incluye SDK Android, .NET y toolchains ajenos a esta
# compilación: Buildozer instala su propio SDK/NDK dentro de Docker.
# La ejecución #44977596307 agotó el disco (15 GB libres al iniciar).
# Preserve the CircleCI VM tools; no GitHub-runner cleanup is required.
df -h .
# Fallar pronto si sigue sin espacio para ambas arquitecturas.
free_kb=$(df -Pk . | awk 'NR==2 {print $4}')
if [ "$free_kb" -lt 23000000 ]; then
  echo "::error::Espacio insuficiente para Buildozer (se requieren 23 GB libres antes de compilar)."
  exit 1
fi
echo 'Recursos del runner antes de Buildozer:'
df -h .
free -h
trap 'echo "Recursos del runner después de Buildozer:"; df -h .; free -h' EXIT
docker pull ghcr.io/kivy/buildozer:latest
docker run --rm \
  --volume "$GITHUB_WORKSPACE/.ci-cmake:/home/user/.local/bin:ro" \
  --entrypoint /bin/sh \
  ghcr.io/kivy/buildozer:latest \
  -c 'test "$(command -v cmake)" = /home/user/.local/bin/cmake && cmake --version'
docker run --rm \
  --volume "$GITHUB_WORKSPACE:/home/user/hostcwd" \
  --volume "$HOME/.buildozer:/home/user/.buildozer" \
  --volume "$GITHUB_WORKSPACE/.ci-cmake:/home/user/.local/bin" \
  --env PIP_CONSTRAINT=/home/user/hostcwd/mapas_sismicos_android_ci_v36/ci-pip-constraints.txt \
  --workdir /home/user/hostcwd/mapas_sismicos_android_ci_v36 \
  ghcr.io/kivy/buildozer:latest android debug

set -euo pipefail
apk="$(find mapas_sismicos_android_ci_v36/bin -name '*.apk' -type f -print -quit)"
test -s "$apk"
python3 - "$apk" <<'PY'
import sys,zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    atlas=z.getinfo('assets/cartografia_base.zip')
    assert atlas.file_size>100_000_000
    private=[i for i in z.infolist() if i.filename.startswith('assets/') and 'private' in i.filename]
    assert private and all(i.file_size<100_000_000 for i in private),[(i.filename,i.file_size) for i in private]
    print('Atlas APK separado:',atlas.file_size,'bytes; arranque Python:',[(i.filename,i.file_size) for i in private])
PY

mkdir -p circle-output
apk="$(find mapas_sismicos_android_ci_v36/bin -maxdepth 1 -type f -name '*.apk' -print -quit)"
test -s "$apk"
cp "$apk" circle-output/Mapas-Sismicos-Android.apk
(cd circle-output && sha256sum Mapas-Sismicos-Android.apk > SHA256SUMS)
 mapas_sismicos_android_ci_v36/buildozer.spec
test -x "$HOME/.buildozer/android/platform/android-ndk-r28c/toolchains/llvm/prebuilt/linux-x86_64/bin/clang"
# El runner Ubuntu incluye SDK Android, .NET y toolchains ajenos a esta
# compilación: Buildozer instala su propio SDK/NDK dentro de Docker.
# La ejecución #44977596307 agotó el disco (15 GB libres al iniciar).
# Preserve the CircleCI VM tools; no GitHub-runner cleanup is required.
df -h .
# Fallar pronto si sigue sin espacio para ambas arquitecturas.
free_kb=$(df -Pk . | awk 'NR==2 {print $4}')
if [ "$free_kb" -lt 23000000 ]; then
  echo "::error::Espacio insuficiente para Buildozer (se requieren 23 GB libres antes de compilar)."
  exit 1
fi
echo 'Recursos del runner antes de Buildozer:'
df -h .
free -h
trap 'echo "Recursos del runner después de Buildozer:"; df -h .; free -h' EXIT
docker pull ghcr.io/kivy/buildozer:latest
docker run --rm \
  --volume "$GITHUB_WORKSPACE/.ci-cmake:/home/user/.local/bin:ro" \
  --entrypoint /bin/sh \
  ghcr.io/kivy/buildozer:latest \
  -c 'test "$(command -v cmake)" = /home/user/.local/bin/cmake && cmake --version'
timeout --signal=TERM --kill-after=60s 100m docker run --rm \
  --volume "$GITHUB_WORKSPACE:/home/user/hostcwd" \
  --volume "$HOME/.buildozer:/home/user/.buildozer" \
  --volume "$GITHUB_WORKSPACE/.ci-cmake:/home/user/.local/bin" \
  --env PIP_CONSTRAINT=/home/user/hostcwd/mapas_sismicos_android_ci_v36/ci-pip-constraints.txt \
  --workdir /home/user/hostcwd/mapas_sismicos_android_ci_v36 \
  ghcr.io/kivy/buildozer:latest android debug

set -euo pipefail
apk="$(find mapas_sismicos_android_ci_v36/bin -name '*.apk' -type f -print -quit)"
test -s "$apk"
python3 - "$apk" <<'PY'
import sys,zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    atlas=z.getinfo('assets/cartografia_base.zip')
    assert atlas.file_size>100_000_000
    private=[i for i in z.infolist() if i.filename.startswith('assets/') and 'private' in i.filename]
    assert private and all(i.file_size<100_000_000 for i in private),[(i.filename,i.file_size) for i in private]
    print('Atlas APK separado:',atlas.file_size,'bytes; arranque Python:',[(i.filename,i.file_size) for i in private])
PY

mkdir -p circle-output
apk="$(find mapas_sismicos_android_ci_v36/bin -maxdepth 1 -type f -name '*.apk' -print -quit)"
test -s "$apk"
cp "$apk" circle-output/Mapas-Sismicos-Android.apk
(cd circle-output && sha256sum Mapas-Sismicos-Android.apk > SHA256SUMS)
