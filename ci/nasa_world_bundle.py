"""Acquire and tile NASA's REAL worldwide Blue Marble true-color data for APKs.

Source: NASA Earth Observatory, Blue Marble Next Generation January 2004.
January is SOUTHERN HEMISPHERE SUMMER imagery, NOT a current snow map.
Tiles preserve the published global equirectangular grid (21600x10800).
The files ship in the APK, not as downloads at application runtime.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from urllib.request import Request, urlopen

from PIL import Image

WIDTH, HEIGHT, TILE = 21600, 10800, 1800
COLS, ROWS = 12, 6
SOURCE_NAME = "NASA Blue Marble Next Generation January 2004"
SOURCES = [
    "https://portal.nccs.nasa.gov/datashare/g6dev/BMNG/world.200401.3x21600x10800.jpg",
    "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-topography/january/world.topo.200401.3x21600x10800.jpg",
]


def _fetch_original(target):
    errors = []
    for url in SOURCES:
        try:
            target.unlink(missing_ok=True)
            request = Request(url, headers={
                "User-Agent": "MapasSismicosOffline/1.0 (NASA Blue Marble data)",
                "Accept": "image/jpeg",
            })
            checksum = hashlib.sha256()
            total = 0
            with urlopen(request, timeout=150) as response, target.open("wb") as dst:
                mimetype = response.headers.get("Content-Type", "")
                if "text/html" in mimetype.lower():
                    raise ValueError("El proveedor devolvió HTML, no una imagen.")
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > 80 * 1024 * 1024:
                        raise ValueError("Descarga mucho mayor que la imagen NASA oficial.")
                    dst.write(chunk)
                    checksum.update(chunk)
            if total < 10 * 1024 * 1024:
                raise ValueError("Descarga incompleta o imagen demasiado pequeña.")
            with target.open("rb") as src:
                if src.read(3) != b"\xff\xd8\xff":
                    raise ValueError("El archivo no es un JPEG válido.")
            print("NASA Blue Marble descargado", total, "bytes", url,
                  "SHA256", checksum.hexdigest(), flush=True)
            return url, checksum.hexdigest()
        except Exception as exc:
            errors.append(f"{url}: {exc}")
            target.unlink(missing_ok=True)
    raise RuntimeError("No se pudo descargar el mapa mundial verdadero de NASA. "
                       "No se permite reemplazarlo por un mapa de prueba. "
                       + " | ".join(errors))


def bundle_nasa_world(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    downloaded = folder.parent / ".nasa_blue_marble_original.jpg.part"
    try:
        url, digest = _fetch_original(downloaded)
        # Pillow's default 89-million-pixel threshold is exceeded by the
        # official 21600x10800 NASA global raster. Only this prevalidated
        # source is allowed to temporarily use the larger image limit.
        old_limit = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = WIDTH * HEIGHT
        try:
            with Image.open(downloaded) as source:
                if source.format != "JPEG" or source.size != (WIDTH, HEIGHT):
                    raise ValueError("NASA: proyección o resolución mundial inesperada.")
                source.load()
                for row in range(ROWS):
                    for col in range(COLS):
                        crop = source.crop((col*TILE, row*TILE,
                                            (col+1)*TILE, (row+1)*TILE))
                        path = folder / f"bmng_200401_r{row:02d}_c{col:02d}.jpg"
                        crop.convert("RGB").save(path, format="JPEG",
                                                 quality=91, subsampling=0,
                                                 optimize=True)
                        if path.stat().st_size < 1000:
                            raise RuntimeError("Tesela NASA truncada: "+path.name)
        finally:
            Image.MAX_IMAGE_PIXELS = old_limit
        meta = {
            "source_name": SOURCE_NAME,
            "source_url": url,
            "source_sha256": digest,
            "width": WIDTH, "height": HEIGHT,
            "tile_size": TILE,
            "columns": COLS, "rows": ROWS,
            "projection": "EPSG:4326/equirectangular, west-to-east, north-to-south",
            "credit": "NASA Earth Observatory - Blue Marble Next Generation",
        }
        (folder/"manifest.json").write_text(json.dumps(meta, indent=2),
                                             encoding="utf-8")
        tiles = list(folder.glob("bmng_200401_r??_c??.jpg"))
        if len(tiles) != COLS*ROWS:
            raise RuntimeError(f"NASA: se esperaban {COLS*ROWS} teselas, hay {len(tiles)}.")
        print("NASA mundial incluido: 72 teselas reales georreferenciadas; ",
              round(sum(p.stat().st_size for p in tiles)/1048576,1),
              "MiB", flush=True)
    finally:
        downloaded.unlink(missing_ok=True)
