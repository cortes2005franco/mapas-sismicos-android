"""Fast offline Natural Earth raster atlas (derived from genuine public-domain data).

Ships as 72 JPEG windows on the same equirectangular grid as original world
relief, avoiding repeated 16200 x 8100-image decodes on Android.
"""
from __future__ import annotations
from pathlib import Path
from hashlib import sha256
from PIL import Image
import json

WIDTH = 16200
HEIGHT = 8100
TILE = 1350
ROWS = 6
COLS = 12

def relief_ready(data_dir):
    folder = Path(data_dir) / "relief_fast"
    meta = folder / "manifest.json"
    if not meta.is_file():
        return False
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        if (info.get("width"), info.get("height"), info.get("tile_size")) != (WIDTH,HEIGHT,TILE):
            return False
        if info.get("source") != "Natural Earth I 10m raster":
            return False
        if len(info.get("source_sha256", "")) != 64:
            return False
        return all(
            (folder / f"ne_relief_r{row:02d}_c{col:02d}.jpg").stat().st_size > 1024
            for row in range(ROWS) for col in range(COLS)
        )
    except (OSError, ValueError, KeyError, TypeError):
        return False

def render_relief(data_dir, lat, lon, size, span_km):
    if not relief_ready(data_dir):
        raise FileNotFoundError("Relieve Natural Earth dividido en teselas no instalado.")
    from offline_reference_palette import _tiled_world_background
    return _tiled_world_background(
        Path(data_dir) / "relief_fast", lat, lon, size, span_km, validate=False)

def prepare_relief(data_dir):
    """One-time build on GitHub Actions, NEVER on phone; fail if source is invalid."""
    root = Path(data_dir)
    sources = sorted((root/"relief").glob("*"))
    sources = [p for p in sources if p.is_file() and p.suffix.lower() in {".jpg",".jpeg",".tif",".tiff"}]
    if not sources:
        raise FileNotFoundError("Falta el relieve mundial Natural Earth original.")
    source = max(sources, key=lambda p:p.stat().st_size)
    target = root / "relief_fast"
    target.mkdir(exist_ok=True)
    digest = sha256()
    with source.open("rb") as file:
        while True:
            data = file.read(2*1024*1024)
            if not data: break
            digest.update(data)

    previous_limit = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = WIDTH * HEIGHT
    try:
        with Image.open(source) as global_relief:
            if global_relief.size != (WIDTH, HEIGHT):
                raise ValueError(f"Relieve mundial inesperado: {global_relief.size}")
            global_relief.load()
            for row in range(ROWS):
                for col in range(COLS):
                    tile = global_relief.crop((col*TILE,row*TILE,(col+1)*TILE,(row+1)*TILE))
                    destination = target/f"ne_relief_r{row:02d}_c{col:02d}.jpg"
                    tile.convert("RGB").save(destination, "JPEG", quality=93,
                                             subsampling=0, optimize=True)
    finally:
        Image.MAX_IMAGE_PIXELS = previous_limit
    meta={
        "source":"Natural Earth I 10m raster",
        "source_sha256":digest.hexdigest(),
        "width":WIDTH,"height":HEIGHT,"tile_size":TILE,
        "projection":"World equirectangular -180..180,90..-90",
    }
    (target/"manifest.json").write_text(json.dumps(meta,ensure_ascii=False),encoding="utf-8")
    if not relief_ready(root):
        raise RuntimeError("Teselas del relieve real incompletas.")
    print("Natural Earth: 72 teselas para lectura rápida; la posición geográfica no cambia.")
    return target
