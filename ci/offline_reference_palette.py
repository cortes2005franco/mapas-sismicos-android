"""True-color, entirely offline global map styles for Android.

Geography: NASA Blue Marble Next Generation (June 2004), full-world
equirectangular 21600x10800 pixels; Natural Earth for physical sea relief
and coastline mask; GeoNames / the existing engine supply all labels.
No on-device internet requests or coordinate changes occur here.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageEnhance

COLS = 12
ROWS = 6
TILE = 1800
WORLD_WIDTH = COLS * TILE
WORLD_HEIGHT = ROWS * TILE
SOURCE_NAME = "NASA Blue Marble Next Generation June 2004"
STYLE_CODES = ("sentinel_2016", "sentinel_maps")


def _scale(channel, multiplier, offset=0):
    return channel.point([
        max(0, min(255, round(value * multiplier + offset)))
        for value in range(256)
    ])


def _tile_path(folder, row, col):
    return Path(folder) / f"bmng_200406_r{row:02d}_c{col:02d}.jpg"


def atlas_ready(data_dir):
    """All 72 real satellite land-color tiles must be installed, not mocks."""
    folder = Path(data_dir) / "satellite_world"
    meta = folder / "manifest.json"
    if not meta.is_file():
        return False
    try:
        values = json.loads(meta.read_text(encoding="utf-8"))
        if (values.get("source_name") != SOURCE_NAME or
            values.get("width") != WORLD_WIDTH or
            values.get("height") != WORLD_HEIGHT or
            values.get("tile_size") != TILE or
            len(values.get("source_sha256", "")) != 64):
            return False
        return all(
            _tile_path(folder, row, col).is_file()
            and _tile_path(folder, row, col).stat().st_size > 1000
            for row in range(ROWS) for col in range(COLS)
        )
    except (ValueError, TypeError, OSError, KeyError):
        return False


def _tiled_world_background(folder, lat, lon, size, span_km, *, validate=True):
    """Use source-window georeferencing identical to raster_map.py.

    Tiles are an efficient physical storage format of one equirectangular
    satellite world. Every tile is cropped using absolute source pixels,
    and at the antimeridian source longitudes wrap while labels stay put.
    """
    folder = Path(folder)
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    sw = int(manifest["width"])
    sh = int(manifest["height"])
    tile = int(manifest["tile_size"])
    if validate and (sw, sh, tile) != (WORLD_WIDTH, WORLD_HEIGHT, TILE):
        raise ValueError("El atlas mundial no tiene la resolución oficial verificada.")
    if sw != COLS * tile or sh != ROWS * tile or tile < 2:
        raise ValueError("Dimensiones del atlas mundial incompatibles con las teselas.")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and span_km > 0):
        raise ValueError("Coordenadas o extensión geográfica incorrectas.")

    w, h = size
    lat_span = span_km / 111.195
    lon_span = min(359.8, lat_span * w / h /
                   max(.08, math.cos(math.radians(lat))))
    north_raw = lat + lat_span / 2
    south_raw = lat - lat_span / 2
    north = min(90, north_raw)
    south = max(-90, south_raw)
    top = max(0, int((90 - north) / 180 * sh))
    bottom = min(sh, int(math.ceil((90 - south) / 180 * sh)))
    if bottom <= top:
        raise ValueError("Vista fuera del mundo.")
    dy0 = max(0, round((north_raw - north) / lat_span * h))
    dy1 = min(h, round((north_raw - south) / lat_span * h))
    if dy1 <= dy0:
        raise ValueError("Vista fuera de latitudes válidas.")

    # Polar overscan has the same no-data color as the physical map.
    out = Image.new("RGB", (w, h), (28, 52, 84))
    west = lon - lon_span / 2
    east = lon + lon_span / 2
    cuts = [west] + [180 + 360 * k for k in range(-2, 3)
                     if west < 180 + 360 * k < east] + [east]
    for a, b in zip(cuts, cuts[1:]):
        shift = 360 * math.floor(((a + b) / 2 + 180) / 360)
        x0 = max(0, int((a - shift + 180) / 360 * sw))
        x1 = min(sw, int(math.ceil((b - shift + 180) / 360 * sw)))
        dx0 = max(0, round((a - west) / lon_span * w))
        dx1 = min(w, round((b - west) / lon_span * w))
        if x1 <= x0 or dx1 <= dx0:
            continue
        for row in range(top // tile, (bottom - 1) // tile + 1):
            iy0 = max(top, row * tile)
            iy1 = min(bottom, (row + 1) * tile)
            py0 = dy0 + round((iy0 - top) / (bottom - top) * (dy1 - dy0))
            py1 = dy0 + round((iy1 - top) / (bottom - top) * (dy1 - dy0))
            if py1 <= py0:
                continue
            for col in range(x0 // tile, (x1 - 1) // tile + 1):
                ix0 = max(x0, col * tile)
                ix1 = min(x1, (col + 1) * tile)
                px0 = dx0 + round((ix0 - x0) / (x1 - x0) * (dx1 - dx0))
                px1 = dx0 + round((ix1 - x0) / (x1 - x0) * (dx1 - dx0))
                if px1 <= px0:
                    continue
                path = _tile_path(folder, row, col)
                if not path.is_file():
                    raise FileNotFoundError("Falta tesela mundial auténtica: " + path.name)
                with Image.open(path) as src:
                    # Only a single ~1800px tile is decoded at a time.
                    part = src.crop((ix0 - col * tile, iy0 - row * tile,
                                     ix1 - col * tile, iy1 - row * tile))
                    part = part.convert("RGB").resize(
                        (px1 - px0, py1 - py0), Image.Resampling.BICUBIC)
                out.paste(part, (px0, py0))
    return out


def recolor_physical_map(base, water_mask, style, *, sea_source=None):
    """Only recolor original pixels; never redraw terrain or labels."""
    if style not in STYLE_CODES:
        raise ValueError("Estilo de color desconocido")
    base = base.convert("RGB")
    image = ImageEnhance.Color(base).enhance(
        1.18 if style == "sentinel_2016" else 1.08)
    image = ImageEnhance.Contrast(image).enhance(
        1.08 if style == "sentinel_2016" else 1.035)
    red, green, blue = image.split()
    green_mask = ImageChops.multiply(
        ImageChops.subtract(green, red).point(
            [min(255, i * 10) for i in range(256)]),
        ImageChops.subtract(green, blue).point(
            [min(255, i * 12) for i in range(256)]))
    dry_mask = ImageChops.multiply(
        ImageChops.subtract(red, green).point(
            [min(255, i * 12) for i in range(256)]),
        ImageChops.subtract(green, blue).point(
            [min(255, i * 12) for i in range(256)]))
    if style == "sentinel_2016":
        forest = Image.merge("RGB", (
            _scale(red, .78, 2), _scale(green, 1.06, 5),
            _scale(blue, .69, 2)))
        sand = Image.merge("RGB", (
            _scale(red, 1.04, 3), _scale(green, .89, 3),
            _scale(blue, .80, 4)))
    else:
        forest = Image.merge("RGB", (
            _scale(red, .91, 5), _scale(green, 1.05, 7),
            _scale(blue, .78, 5)))
        sand = Image.merge("RGB", (
            _scale(red, 1.02, 3), _scale(green, .94, 4),
            _scale(blue, .85, 4)))
    land = Image.composite(forest, image, green_mask)
    land = Image.composite(sand, land, dry_mask)

    # Keep glacier and snow pixels neutral; never turn pure white to tan.
    neutral = ImageChops.darker(ImageChops.darker(red, green), blue)
    snow_mask = neutral.point([min(255, max(0, i - 215) * 10)
                               for i in range(256)])
    land = Image.composite(base, land, snow_mask)

    # Natural Earth supplies bathymetry, not the artificial blue of a mask.
    water = (sea_source if sea_source is not None else base).convert("RGB")
    wr, wg, wb = water.split()
    if style == "sentinel_2016":
        ocean = Image.merge("RGB", (
            _scale(wr, .35, 1), _scale(wg, .70, 7),
            _scale(wb, 1.08, 7)))
    else:
        ocean = Image.merge("RGB", (
            _scale(wr, .46, 3), _scale(wg, .84, 8),
            _scale(wb, 1.13, 11)))
    return Image.composite(ocean, land, water_mask.convert("L"))


def offline_reference_background(data_dir, lat, lon, size, span_km, style):
    if style not in STYLE_CODES:
        raise ValueError("El estilo solicitado no es un estilo offline.")
    from raster_map import raster_background
    from coastline_mask import ocean_mask
    physical = raster_background(data_dir, lat, lon, size, span_km,
                                 style="natural_i").convert("RGB")
    sea_mask = ocean_mask(data_dir, lat, lon, size, span_km)
    if atlas_ready(data_dir):
        # The actual global NASA dataset is included in the APK and installed
        # to the app's persistent storage on first launch.
        natural_color = _tiled_world_background(
            Path(data_dir) / "satellite_world", lat, lon, size, span_km)
    else:
        # Legacy installations/tests retain a real Natural Earth fallback.
        natural_color = physical
    return recolor_physical_map(natural_color, sea_mask, style,
                                sea_source=physical)
