"""Acquire and tile NASA's REAL worldwide Blue Marble true-color data for APKs.

Source: NASA Earth Observatory, Blue Marble Next Generation, January and July 2004.
Local summer reference mosaic, NOT a current snow map.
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
SOURCE_NAME = "NASA BMNG 2004 January south + July north, seasonal mosaic v2"
SOURCES = [
    "https://portal.nccs.nasa.gov/datashare/g6dev/BMNG/world.200401.3x21600x10800.jpg",
    "https://assets.science.nasa.gov/content/dam/science/esd/eo/images/bmng/bmng-topography/january/world.topo.200401.3x21600x10800.jpg",
]


def _fetch_original(target, month):
    errors = []
    for original in SOURCES:
        url = original.replace("200401", month).replace("/january/", "/july/" if month=="200407" else "/january/")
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


def seasonal_tile(january, july, row):
    """Same coordinates in both sources; smooth +/- 10 degree transition."""
    if january.size != july.size:
        raise ValueError("NASA source dimensions differ")
    w,h=january.size
    if row < 2:
        return july.convert("RGB")
    if row > 3:
        return january.convert("RGB")
    weights=bytes(round(255*max(0,min(1,(90-30*row-30*(y+.5)/h+10)/20)))
                  for y in range(h))
    mask=Image.frombytes("L",(1,h),weights).resize((w,h),Image.Resampling.NEAREST)
    return Image.composite(july.convert("RGB"),january.convert("RGB"),mask)


def bundle_nasa_world(folder):
    folder=Path(folder)
    folder.mkdir(parents=True,exist_ok=True)
    south=folder.parent/".nasa_january.jpg.part"
    north=folder.parent/".nasa_july.jpg.part"
    try:
        south_url,south_sha=_fetch_original(south,"200401")
        north_url,north_sha=_fetch_original(north,"200407")
        old_limit=Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS=WIDTH*HEIGHT
        try:
            with Image.open(south) as jan, Image.open(north) as jul:
                for im in (jan,jul):
                    if im.format!="JPEG" or im.size!=(WIDTH,HEIGHT):
                        raise ValueError("NASA: proyección o resolución mundial inesperada.")
                    im.load()
                for row in range(ROWS):
                    for col in range(COLS):
                        box=(col*TILE,row*TILE,(col+1)*TILE,(row+1)*TILE)
                        # Retain legacy filenames for the tiled reader.
                        path=folder/f"bmng_200401_r{row:02d}_c{col:02d}.jpg"
                        seasonal_tile(jan.crop(box),jul.crop(box),row).save(
                            path,"JPEG",quality=91,subsampling=0,optimize=True)
                        if path.stat().st_size<1000:
                            raise RuntimeError("Tesela NASA truncada: "+path.name)
        finally:
            Image.MAX_IMAGE_PIXELS=old_limit
        meta={"source_name":SOURCE_NAME,"source_url":south_url,
              "source_sha256":hashlib.sha256((south_sha+north_sha).encode()).hexdigest(),
              "south_source_sha256":south_sha,"north_source_sha256":north_sha,
              "south_source_url":south_url,"north_source_url":north_url,
              "width":WIDTH,"height":HEIGHT,"tile_size":TILE,"columns":COLS,"rows":ROWS,
              "projection":"EPSG:4326/equirectangular",
              "seasonal_policy":"January south, July north; blend -10..10 degrees",
              "credit":"NASA Earth Observatory - Blue Marble Next Generation"}
        (folder/"manifest.json").write_text(json.dumps(meta,indent=2),encoding="utf-8")
        tiles=list(folder.glob("bmng_200401_r??_c??.jpg"))
        assert len(tiles)==COLS*ROWS
        print("NASA mundial estacional: 72 teselas georreferenciadas",flush=True)
    finally:
        south.unlink(missing_ok=True)
        north.unlink(missing_ok=True)
