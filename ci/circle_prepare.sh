#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

# Extraer proyecto Android
test -s mapas_sismicos_android_ci_v36.zip
unzip -oq mapas_sismicos_android_ci_v36.zip -d .
find mapas_sismicos_android_ci_v36 -name buildozer.spec -print
test -f mapas_sismicos_android_ci_v36/buildozer.spec

# Garantizar la fuente
if [ ! -f /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf ]; then
  sudo apt-get update -qq
  sudo env DEBIAN_FRONTEND=noninteractive apt-get install -y fonts-dejavu-core
fi
test -s /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf

# Adaptar instalación
python3 ci/android_assets.py --patch

# Corregir envío
set -euo pipefail
python3 - <<'PY'
from pathlib import Path
target = Path("mapas_sismicos_android_ci_v36/main.py")
code = target.read_text(encoding="utf-8")
bad_import = "from jnius import autoclass, jarray"
good_import = "from jnius import autoclass"
bad_write = "stream.write(jarray('b')([x if x<128 else x-256 for x in chunk]))"
good_write = "stream.write(bytearray(chunk), 0, len(chunk), pass_by_reference=False)"
assert code.count(bad_import) == 1, "No se encontró exactamente una importación jarray"
assert code.count(bad_write) == 1, "No se encontró exactamente una escritura jarray"
code = code.replace(bad_import, good_import).replace(bad_write, good_write)
target.write_text(code, encoding="utf-8")
print("MediaStore: sustitución PyJNIus comprobada (bytearray -> byte[]).")
PY
python3 -m py_compile mapas_sismicos_android_ci_v36/main.py

# Corregir ContentValues
set -euo pipefail
python3 - <<'PY'
from pathlib import Path
import re
path = Path("mapas_sismicos_android_ci_v36/main.py")
source = path.read_text(encoding="utf-8")
# En API 34 la constante puede llegar como None; usar la clave estable de MediaStore.
# PyJNIus convierte Integer.valueOf a int Python y no resuelve la sobrecarga.
# Usar put(String, String); ContentValues.getAsInteger interpreta '0'/'1'.
pattern = r'(?m)^(\s*)([A-Za-z_]\w*)\.put\(\s*([^\n,]*\bIS_PENDING)\s*,\s*([01])\s*\)'
matches = list(re.finditer(pattern, source))
assert len(matches) in (1, 2), f"Se esperaban 1-2 llamadas IS_PENDING; halladas {len(matches)}"
def replace(match):
    indent, receiver, key, value = match.groups()
    return f'{indent}{receiver}.put("is_pending", "{value}")'
changed = re.sub(pattern, replace, source)
assert changed != source
path.write_text(changed, encoding="utf-8")
print("Llamadas ContentValues.put IS_PENDING corregidas:", len(matches))
PY
python3 -m py_compile mapas_sismicos_android_ci_v36/main.py

# Usar claves MediaStore
set -euo pipefail
python3 - <<'PY'
from pathlib import Path
path = Path("mapas_sismicos_android_ci_v36/main.py")
source = path.read_text(encoding="utf-8")
# En PyJNIus algunos campos heredados de MediaColumns pueden leerse como None.
# Usar los valores públicos documentados por Android evita claves null en ContentValues.
replacements = {
    "Media.DISPLAY_NAME": '"_display_name"',
    "Media.MIME_TYPE": '"mime_type"',
    "Media.RELATIVE_PATH": '"relative_path"',
}
found = {key: source.count(key) for key in replacements}
assert sum(found.values()) >= 1, f"Sin referencias a claves heredadas de MediaStore: {found}"
for old, new in replacements.items():
    source = source.replace(old, new)
path.write_text(source, encoding="utf-8")
print("MediaStore: claves explícitas aplicadas:", found)
PY
python3 -m py_compile mapas_sismicos_android_ci_v36/main.py
