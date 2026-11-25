"""True-color, entirely offline global map styles for Android.

Geography: NASA Blue Marble Next Generation (January 2004), full-world
equirectangular 21600x10800 pixels; Natural Earth for physical sea relief
and coastline mask; GeoNames / the existing engine supply all labels.
No on-device internet requests or coordinate changes occur here.
"""
from __future__ import annotations

import json
import math
from array import array
from pathlib import Path
from functools import lru_cache

from PIL import Image, ImageChops, ImageEnhance, ImageDraw, ImageFilter

COLS = 12
ROWS = 6
TILE = 1800
WORLD_WIDTH = COLS * TILE
WORLD_HEIGHT = ROWS * TILE
SOURCE_NAME = "NASA Blue Marble Next Generation January 2004"
STYLE_CODES = ("natural_i", "colorido", "sentinel_2016", "sentinel_maps")


def _scale(channel, multiplier, offset=0):
    return channel.point([
        max(0, min(255, round(value * multiplier + offset)))
        for value in range(256)
    ])


def _tile_path(folder, row, col):
    prefix = "ne_relief" if Path(folder).name=="relief_fast" else "bmng_200401"
    return Path(folder) / f"{prefix}_r{row:02d}_c{col:02d}.jpg"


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


@lru_cache(maxsize=4)
def _manifest(folder):
    """Read unchanged manifest once per app session, not for every PNG."""
    return json.loads((Path(folder) / "manifest.json").read_text(encoding="utf-8"))


def _tiled_world_background(folder, lat, lon, size, span_km, *, validate=True):
    """Use source-window georeferencing identical to raster_map.py.

    Tiles are an efficient physical storage format of one equirectangular
    satellite world. Every tile is cropped using absolute source pixels,
    and at the antimeridian source longitudes wrap while labels stay put.
    """
    folder = Path(folder)
    manifest = _manifest(str(folder))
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
                    # JPEG DCT-level draft reduces decoded pixel count by up
                    # to 64x on distant views. Preserve original longitude
                    # and latitude source coordinates when cropping.
                    source_w, source_h = src.size
                    dest_w, dest_h = px1 - px0, py1 - py0
                    if min(ix1-ix0, iy1-iy0) > 2 * max(dest_w, dest_h):
                        src.draft("RGB", (max(1, dest_w * 2),
                                          max(1, dest_h * 2)))
                    decoded_w, decoded_h = src.size
                    sx = decoded_w / source_w
                    sy = decoded_h / source_h
                    box = (
                        max(0, int((ix0-col*tile)*sx)),
                        max(0, int((iy0-row*tile)*sy)),
                        min(decoded_w, math.ceil((ix1-col*tile)*sx)),
                        min(decoded_h, math.ceil((iy1-row*tile)*sy)),
                    )
                    if box[2]<=box[0] or box[3]<=box[1]:
                        raise ValueError("Recorte geográfico inválido")
                    part = src.crop(box).convert("RGB")
                    # High-quality bicubic resampling for the real satellite
                    # image. Keep the physical relief bilinear for speed.
                    method=(Image.Resampling.BICUBIC if folder.name=="satellite_world"
                            else Image.Resampling.BILINEAR)
                    part = part.resize((dest_w, dest_h),method)
                out.paste(part, (px0, py0))
    return out


def _tone_down_historical_andes_snow(land, base, lat, lon, size, span_km):
    """Visual warm-rock tone for historic snow in the central Chilean Andes.

    NASA BMNG is dated January 2004 (Southern Hemisphere summer). This is an
    artistic style correction, NOT
    an observation of current snow cover. Restrict it geographically so
    Antarctic ice, genuine glaciers and snowy regions elsewhere are unchanged.
    """
    if lat is None or lon is None or span_km is None:
        return land
    width, height = size
    lat_span = span_km / 111.195
    lon_span = min(359.8, lat_span*width/height /
                   max(.08, math.cos(math.radians(lat))))
    north = lat + lat_span/2
    west = lon - lon_span/2
    # Only northern/central Andes in Chile/Argentina: not worldwide.
    west_bound,east_bound=-75.0,-65.0
    south_bound,north_bound=-45.0,-25.0
    if (north < south_bound or north-lat_span > north_bound
        or west > east_bound or west+lon_span < west_bound):
        return land
    x0=max(0,round((west_bound-west)*width/lon_span))
    x1=min(width,round((east_bound-west)*width/lon_span))
    y0=max(0,round((north-north_bound)*height/lat_span))
    y1=min(height,round((north-south_bound)*height/lat_span))
    if x1<=x0 or y1<=y0:
        return land
    area=(x0,y0,x1,y1)
    fragment=base.crop(area).convert("RGB")
    r,g,b=fragment.split()
    low=ImageChops.darker(ImageChops.darker(r,g),b)
    high=ImageChops.lighter(ImageChops.lighter(r,g),b)
    bright=low.point([min(220,max(0,(v-185)*5)) for v in range(256)])
    neutral=ImageChops.subtract(high,low).point([
        max(0,255-max(0,v-22)*13) for v in range(256)])
    mask=ImageChops.multiply(bright,neutral)
    if mask.getbbox() is None:
        return land
    # Use the original high-frequency terrain shading instead of a flat patch.
    rock=Image.merge("RGB",(
        _scale(r,.48,60),_scale(g,.43,54),_scale(b,.40,48)))
    result=land.copy()
    region=Image.composite(rock,result.crop(area),mask)
    result.paste(region,area)
    return result


def _land_colors(base, style):
    """Reference channel transform; no spatial operation or geography changes."""
    red,green,blue=base.split()

    # Green identity comes ONLY from the satellite source: no painted
    # latitude stripes or artificial vegetation over deserts.
    green_mask=ImageChops.multiply(
        ImageChops.subtract(green,red).point(
            [min(255,i*13) for i in range(256)]),
        ImageChops.subtract(green,blue).point(
            [min(255,i*13) for i in range(256)]))
    dry_mask=ImageChops.multiply(
        ImageChops.subtract(red,green).point(
            [min(255,i*12) for i in range(256)]),
        ImageChops.subtract(green,blue).point(
            [min(255,i*12) for i in range(256)]))

    # Saturated but *natural* rainforest, earthy deserts, detailed mountains.
    # Do not flatten any pixel: channel mappings retain the underlying terrain.
    forest=Image.merge("RGB",(
        _scale(red,.76,9),_scale(green,1.10,20),_scale(blue,.38,0)))
    rock=Image.merge("RGB",(
        _scale(red,.88,46),_scale(green,.78,39),_scale(blue,.68,30)))
    neutral=Image.merge("RGB",(
        _scale(red,.96,10),_scale(green,.98,8),_scale(blue,.87,8)))
    if style=="sentinel_maps":
        # Subtle existing Maps-style distinction, within the same palette.
        neutral=Image.merge("RGB",(
            _scale(red,.95,10),_scale(green,.985,8),_scale(blue,.855,7)))
    land=Image.composite(forest,neutral,green_mask)
    land=Image.composite(rock,land,dry_mask)

    low=ImageChops.darker(ImageChops.darker(red,green),blue)
    high=ImageChops.lighter(ImageChops.lighter(red,green),blue)
    neutral_snow=ImageChops.subtract(high,low).point(
        [max(0,255-max(0,i-17)*13) for i in range(256)])
    bright_snow=low.point([min(255,max(0,i-203)*8) for i in range(256)])
    snow_mask=ImageChops.multiply(neutral_snow,bright_snow)
    # White is preserved at poles and where visually appropriate, but the
    # 2004 source's oversnowed central Chile is toned down in real coordinates.
    land=Image.composite(base,land,snow_mask)
    return land


@lru_cache(maxsize=2)
def _land_lut(style):
    """Native Pillow color lookup for full-resolution output, not a smaller map.

    A 65-level cube samples the same RGB transform; interpolation only changes
    color rounding. No source pixel, coordinate, label or geographic mask is
    downsampled. Cache the compact float table, not another full 3K image.
    """
    n=65
    levels=[round(255*i/(n-1)) for i in range(n)]
    samples=Image.new("RGB",(n*n,n))
    samples.putdata([(r,g,b) for b in levels for g in levels for r in levels])
    colored=_land_colors(samples,style)
    table=array("f",(value/255 for value in colored.tobytes()))
    return ImageFilter.Color3DLUT(n,table,_copy_table=False)


def _render_land(base, style):
    if base.width*base.height >= 4_000_000:
        return base.filter(_land_lut(style))
    return _land_colors(base,style)


def _ocean_colors(physical):
    physical=physical.convert("RGB") if physical.mode!="RGB" else physical
    wr,wg,wb=physical.split()
    # New world-map reference: deep teal-blue shadows (roughly 0,43,65),
    # with brighter cyan ridges. Preserve actual bathymetric variation.
    ocean=Image.merge("RGB",(
        _scale(wr,.14,-22),_scale(wg,.65,-73),_scale(wb,1.10,-145)))
    if min(ocean.size)>=32:
        ocean=ImageEnhance.Sharpness(ocean).enhance(1.65)
    return ocean


def recolor_physical_map(base, water_mask, style, *, sea_source=None, view=None):
    """Reproduce the reference's BLUE/VEGETATION/ROCK palette WORLDWIDE.

    Updated using the supplied world-map reference (Pacific median about
    RGB(0,43,65), Amazon green about RGB(26,59,2), warm arid highlights).
    These are sampled visual targets, not exact pixel matches to NASA data.
    This palette applies to real NASA/Natural Earth pixels at every longitude;
    it does NOT reconstruct imagery, move contours, or claim current snow data.
    All styles share the same calibrated land/sea RGB response.
    """
    if style not in STYLE_CODES:
        raise ValueError("Estilo de color desconocido")
    base=base.convert("RGB") if base.mode!="RGB" else base
    water_mask=water_mask.convert("L")
    low_mask,high_mask=water_mask.getextrema()
    # Open ocean needs neither land color processing nor coastal filtering.
    # Land-only views still retain physical lake colors.
    if low_mask==255:
        return _ocean_colors(sea_source if sea_source is not None else base)
    land=_render_land(base,style)
    if view is not None:
        land=_tone_down_historical_andes_snow(land,base,*view)

    physical=(sea_source if sea_source is not None else base).convert("RGB")
    wr,wg,wb=physical.split()

    # Preserve blue lakes only when Natural Earth itself marks them blue;
    # the exact ocean/land distinction still comes from geographic polygons.
    if style=="sentinel_maps":
        lake=Image.merge("RGB",(
            _scale(wr,.19,0),_scale(wg,.375,-8),_scale(wb,.58,-6)))
    else:
        lake=Image.merge("RGB",(
            _scale(wr,.18,-1),_scale(wg,.36,-8),_scale(wb,.57,-7)))
    lake_mask=ImageChops.multiply(
        ImageChops.subtract(wb,wg).point(
            [min(255,max(0,v-7)*15) for v in range(256)]),
        ImageChops.subtract(wg,wr).point(
            [min(255,max(0,v-9)*13) for v in range(256)]))
    land=Image.composite(lake,land,lake_mask)
    if high_mask==0:
        return land
    ocean=_ocean_colors(physical)
    result=Image.composite(ocean,land,water_mask)

    # Narrow pale-gold shoreline like the reference: the coastline is
    # derived from the genuine geographic sea mask, not hand-drawn vectors.
    if min(result.size)>=64:
        mask=water_mask.convert("L")
        coast=ImageChops.difference(
            mask.filter(ImageFilter.MaxFilter(3)),
            mask.filter(ImageFilter.MinFilter(3)))
        coast=coast.point([min(170,round(i*.66)) for i in range(256)])
        shoreline=Image.new("RGB",result.size,(222,233,139))
        result=Image.composite(shoreline,result,coast)
    return result


def offline_reference_background(data_dir, lat, lon, size, span_km, style):
    # Bounded reusable background cache; never cache overlays/epicenter labels.
    return _render_reference_cached(
        str(Path(data_dir)), float(lat), float(lon),
        tuple(size), float(span_km), style).copy()


@lru_cache(maxsize=2)
def _render_reference_cached(data_dir, lat, lon, size, span_km, style):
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
                                sea_source=physical,view=(lat,lon,size,span_km))
