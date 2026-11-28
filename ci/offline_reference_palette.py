"""True-color, entirely offline global map styles for Android.

Geography: NASA Blue Marble Next Generation (local summer mosaic, 2004), full-world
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
SOURCE_NAME = "NASA BMNG 2004 January south + July north, seasonal mosaic v2"
STYLE_CODES = ("natural_i", "colorido", "sentinel_2016", "sentinel_maps")


def _scale(channel, multiplier, offset=0):
    return channel.point([
        max(0, min(255, round(value * multiplier + offset)))
        for value in range(256)
    ])


def _curve(anchors):
    """Monotonic, piecewise linear transfer preserving source detail."""
    values=[]
    for i in range(256):
        for (a,u),(b,v) in zip(anchors,anchors[1:]):
            if a<=i<=b:
                values.append(round(u+(v-u)*(i-a)/(b-a)))
                break
    assert len(values)==256
    return values


# Measured Pacific in the new reference: p10/median/p90 RGB
# (0,32,52)/(0,42,65)/(5,57,82). The previous actual app output
# was (0,34,77)/(0,38,82)/(2,42,86). Calibrate the real relief
# luminance, with a linked teal-blue ramp (no blue-only cast).
_SEA_GREEN=_curve([(0,0),(100,10),(150,22),(165,32),(171,42),
                  (177,57),(196,92),(223,150),(255,200)])
_SEA_RED=_curve([(0,0),(42,0),(57,5),(92,12),(150,35),(200,75),(255,135)])
_SEA_BLUE=_curve([(0,9),(22,42),(32,52),(42,65),(57,82),
                 (92,115),(150,180),(200,230),(255,255)])
_SEA_R=[_SEA_RED[g] for g in _SEA_GREEN]
_SEA_B=[_SEA_BLUE[g] for g in _SEA_GREEN]
_ROCK_R=_curve([(0,0),(130,150),(160,204),(190,233),(220,248),(240,252),(255,255)])
_ROCK_G=_curve([(0,0),(90,105),(120,160),(150,196),(180,220),(220,245),(255,255)])
_ROCK_B=_curve([(0,0),(60,60),(80,100),(120,151),(160,191),(200,225),(255,255)])


def _tile_path(folder, row, col):
    prefix = {"relief_fast":"ne_relief","editorial_v1":"ed"}.get(Path(folder).name,"bmng_200401")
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


def _manifest(folder):
    """Read manifest after upgrades as well as fresh installations."""
    return json.loads((Path(folder) / "manifest.json").read_text(encoding="utf-8"))


def _tiled_world_background(folder, lat, lon, size, span_km, *, validate=True,
                            land_mask=None, ocean_mask=False):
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
    out = Image.new("L" if ocean_mask else "RGB", (w, h),
                    255 if ocean_mask else (28, 52, 84))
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
                # No satellite JPEG decode at all for tiles that contribute
                # only to ocean. The full-resolution geographic mask controls
                # the decision; partially visible/coastal tiles are unchanged.
                if land_mask is not None and land_mask.crop((px0,py0,px1,py1)).getbbox() is None:
                    continue
                path = (folder / f"coast_r{row:02d}_c{col:02d}.png"
                        if ocean_mask else _tile_path(folder, row, col))
                if not path.is_file():
                    raise FileNotFoundError("Falta tesela mundial auténtica: " + path.name)
                with Image.open(path) as src:
                    # JPEG DCT-level draft reduces decoded pixel count by up
                    # to 64x on distant views. Preserve original longitude
                    # and latitude source coordinates when cropping.
                    source_w, source_h = src.size
                    dest_w, dest_h = px1 - px0, py1 - py0
                    if not ocean_mask and min(ix1-ix0, iy1-iy0) > 2 * max(dest_w, dest_h):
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
                    part = src.crop(box).convert("L" if ocean_mask else "RGB")
                    # High-quality bicubic resampling for the real satellite
                    # image. Keep the physical relief bilinear for speed.
                    method=(Image.Resampling.BICUBIC if folder.name in ("satellite_world","editorial_v1")
                            else Image.Resampling.BILINEAR)
                    if ocean_mask:
                        method=Image.Resampling.NEAREST
                    part = part.resize((dest_w, dest_h),method)
                out.paste(part, (px0, py0))
    if not ocean_mask:
        # Beyond valid latitudes, extend only the edge row color, not features.
        if dy0>0:
            out.paste(out.crop((0,dy0,w,dy0+1)).resize((w,dy0)),(0,0))
        if dy1<h:
            out.paste(out.crop((0,dy1-1,w,dy1)).resize((w,h-dy1)),(0,dy1))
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
        _scale(red,.90,14),_scale(green,1.25,25),_scale(blue,.28,0)))
    rock=Image.merge("RGB",(
        _scale(red,.88,46).point(_ROCK_R),
        _scale(green,.78,39).point(_ROCK_G),
        _scale(blue,.68,30).point(_ROCK_B)))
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
    # Use the genuine Natural Earth bathymetric green luminance for all
    # three channels: the calibrated ramp preserves ridges without a
    # mismatched blue cast or invented bathymetry.
    level=physical.getchannel("G")
    ocean=Image.merge("RGB",(level.point(_SEA_R),level.point(_SEA_GREEN),
                              level.point(_SEA_B)))
    if min(ocean.size)>=32:
        ocean=ImageEnhance.Sharpness(ocean).enhance(1.65)
    return ocean


def _coast_edges(mask, block=256):
    """Exact 3x3 morphological edge, computed only on nonuniform tiles.

    One-pixel halo reproduces the original full-image filters at block
    boundaries; solid sea/land tiles require no rank-filter work.
    """
    w,h=mask.size
    if w*h<4_000_000:
        return ImageChops.difference(mask.filter(ImageFilter.MaxFilter(3)),
                                     mask.filter(ImageFilter.MinFilter(3)))
    result=Image.new("L",mask.size,0)
    for y in range(0,h,block):
        for x in range(0,w,block):
            x1,y1=min(w,x+block),min(h,y+block)
            padded=(max(0,x-1),max(0,y-1),min(w,x1+1),min(h,y1+1))
            part=mask.crop(padded)
            lo,hi=part.getextrema()
            if lo==hi:
                continue
            edge=ImageChops.difference(part.filter(ImageFilter.MaxFilter(3)),
                                       part.filter(ImageFilter.MinFilter(3)))
            result.paste(edge.crop((x-padded[0],y-padded[1],
                                    x1-padded[0],y1-padded[1])),(x,y))
    return result


def recolor_physical_map(base, water_mask, style, *, sea_source=None, view=None,
                         confirm_lakes=False):
    """Reproduce the reference's BLUE/VEGETATION/ROCK palette WORLDWIDE.

    Calibrated against the new reference and the actual Android screenshot:
    Pacific median RGB(0,42,65), forest median RGB(56,91,4),
    warmer brighter ochre and sand. Preserve real spatial data.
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
    # Limit expensive pixel transforms to the actual land bounding window.
    # All math is on the same output pixel grid. A full-size snow correction
    # is kept for the Andes, whose georeferencing depends on that grid.
    physical=(sea_source if sea_source is not None else base)
    if physical.mode!="RGB":
        physical=physical.convert("RGB")
    land_box=ImageChops.invert(water_mask).getbbox()
    land_source=base.crop(land_box)
    land_part=_render_land(land_source,style)
    land=Image.new("RGB",base.size)
    land.paste(land_part,land_box[:2])
    if view is not None:
        land=_tone_down_historical_andes_snow(land,base,*view)

    wr,wg,wb=physical.crop(land_box).split()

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
    if confirm_lakes:
        # The two genuine rasters are resampled from different resolutions.
        # A blue physical-relief pixel alone is not evidence of an inland
        # lake: it may straddle a coast or be a mismatch in land coloring.
        # Require independent water-like color in the NASA land source.
        # The geographic sea mask remains authoritative for ocean pixels.
        nr,ng,nb=land_source.split()
        confirmed=ImageChops.multiply(
            ImageChops.subtract(nb,ng).point(
                [min(255,max(0,v-5)*20) for v in range(256)]),
            ImageChops.subtract(ng,nr).point(
                [min(255,max(0,v-5)*20) for v in range(256)]))
        lake_mask=ImageChops.multiply(lake_mask,confirmed)
    land.paste(Image.composite(lake,land.crop(land_box),lake_mask),land_box[:2])
    if high_mask==0:
        return land
    # One-pixel padding preserves the exact sharpness neighborhood where
    # the bounding box cuts through the raster.
    x0,y0,x1,y1=water_mask.getbbox()
    padded=(max(0,x0-1),max(0,y0-1),min(base.width,x1+1),min(base.height,y1+1))
    sea_part=_ocean_colors(physical.crop(padded))
    sea_part=sea_part.crop((x0-padded[0],y0-padded[1],x1-padded[0],y1-padded[1]))
    result=land
    result.paste(sea_part,(x0,y0),water_mask.crop((x0,y0,x1,y1)))

    # Narrow pale-gold shoreline like the reference: the coastline is
    # derived from the genuine geographic sea mask, not hand-drawn vectors.
    if min(result.size)>=64:
        mask=water_mask.convert("L")
        coast=_coast_edges(mask)
        coast=coast.point([min(170,round(i*.66)) for i in range(256)])
        shoreline=Image.new("RGB",result.size,(222,233,139))
        result=Image.composite(shoreline,result,coast)
    return result


def editorial_ready(data_dir):
    folder=Path(data_dir)/"editorial_v1"
    try:
        info=_manifest(str(folder))
        return (info.get("source_name")=="NASA BMNG seasonal mosaic v2 + Natural Earth I, editorial v2"
                and (info["width"],info["height"],info["tile_size"])==(WORLD_WIDTH,WORLD_HEIGHT,TILE)
                and all(_tile_path(folder,r,c).stat().st_size>1000
                        for r in range(ROWS) for c in range(COLS)))
    except (OSError,ValueError,KeyError,TypeError):
        return False


def _editorial_pixels(nasa,physical,mask):
    # A distinct Instagram palette: bright sunlit sand, richer vegetation,
    # dark petrol-blue seas with turquoise relief. Only genuine source pixels
    # and geographic water masks participate. No generative texture.
    base=recolor_physical_map(nasa,mask,"sentinel_2016",sea_source=physical,
                              confirm_lakes=True)
    land=ImageEnhance.Color(base).enhance(1.16)
    land=ImageEnhance.Contrast(land).enhance(1.08)
    land=ImageEnhance.Sharpness(land).enhance(1.35)
    level=physical.getchannel("G")
    r=_curve([(0,0),(125,3),(165,4),(180,12),(205,26),(255,83)])
    g=_curve([(0,10),(125,29),(165,48),(180,78),(205,131),(255,205)])
    b=_curve([(0,20),(125,46),(165,77),(180,112),(205,158),(255,234)])
    sea=Image.merge("RGB",(level.point(r),level.point(g),level.point(b)))
    sea=ImageEnhance.Sharpness(sea).enhance(1.16)
    result=Image.composite(sea,land,mask)
    edge=_coast_edges(mask).point([min(145,round(v*.57)) for v in range(256)])
    return Image.composite(Image.new("RGB",result.size,(248,222,159)),result,edge)


def prepare_editorial(root,data_dir):
    """Build once in GitHub, at the original NASA 21600x10800 grid."""
    from android_fast_coast import ocean_mask_fast
    from hashlib import sha256
    root,data_dir=Path(root),Path(data_dir)
    folder=root/"editorial_v1"
    folder.mkdir(exist_ok=True)
    source=root/"satellite_world"
    relief=data_dir/"relief_fast"
    for row in range(ROWS):
        for col in range(COLS):
            with Image.open(_tile_path(source,row,col)) as raw:
                nasa=raw.convert("RGB")
            with Image.open(_tile_path(relief,row,col)) as raw:
                physical=raw.convert("RGB").resize((TILE,TILE),Image.Resampling.BICUBIC)
            assert nasa.size==(TILE,TILE)
            lat=75-row*30
            lon=-165+col*30
            mask=ocean_mask_fast(data_dir,lat,lon,(TILE,TILE),30*111.195,
                                 lon_span_override=30)
            # Historical local-summer mosaic; not current snow conditions.
            result=_editorial_pixels(nasa,physical,mask)
            result.save(_tile_path(folder,row,col),"JPEG",quality=95,subsampling=0)
            # Reuse the identical geographic mask already computed for the
            # palette. Lossless, tiny PNGs avoid expensive GIS on the phone.
            mask.point([0 if v<=127 else 255 for v in range(256)]).convert("1").save(
                folder/f"coast_r{row:02d}_c{col:02d}.png","PNG",compress_level=3)
    info={"source_name":"NASA BMNG seasonal mosaic v2 + Natural Earth I, editorial v2",
          "width":WORLD_WIDTH,"height":WORLD_HEIGHT,"tile_size":TILE,
          "nasa_manifest_sha256":sha256((source/"manifest.json").read_bytes()).hexdigest(),
          "relief_manifest_sha256":sha256((relief/"manifest.json").read_bytes()).hexdigest(),
          "projection":"World equirectangular -180..180,90..-90"}
    (folder/"manifest.json").write_text(json.dumps(info),encoding="utf-8")
    assert editorial_ready(root)
    print("Atlas editorial precalculado: 72 teselas auténticas",flush=True)
    return folder


def editorial_coast_ready(root):
    folder=Path(root)/"editorial_v1"
    return all((folder/f"coast_r{row:02d}_c{col:02d}.png").is_file()
               for row in range(ROWS) for col in range(COLS))


@lru_cache(maxsize=1)
def editorial_ocean_mask(root,lat,lon,size,span_km):
    return _tiled_world_background(Path(root)/"editorial_v1",lat,lon,size,span_km,
                                   ocean_mask=True)


def offline_reference_background(data_dir, lat, lon, size, span_km, style):
    # Bounded reusable background cache; never cache overlays/epicenter labels.
    return _render_reference_cached(
        str(Path(data_dir)), float(lat), float(lon),
        tuple(size), float(span_km), style).copy()


@lru_cache(maxsize=1)
def _render_reference_cached(data_dir, lat, lon, size, span_km, style):
    if style not in STYLE_CODES:
        raise ValueError("El estilo solicitado no es un estilo offline.")
    from raster_map import raster_background
    from coastline_mask import ocean_mask
    from time import perf_counter
    started=perf_counter()
    if style=="sentinel_2016" and editorial_ready(data_dir):
        result=_tiled_world_background(Path(data_dir)/"editorial_v1",lat,lon,size,span_km)
        print(f'MAPAS_FONDO atlas_editorial={perf_counter()-started:.3f}s',flush=True)
        return result
    physical = raster_background(data_dir, lat, lon, size, span_km,
                                 style="natural_i").convert("RGB")
    relief_done=perf_counter()
    sea_mask = ocean_mask(data_dir, lat, lon, size, span_km)
    coast_done=perf_counter()
    if sea_mask.getextrema()==(255,255):
        result=_ocean_colors(physical)
        print(f'MAPAS_FONDO relieve={relief_done-started:.3f}s costa={coast_done-relief_done:.3f}s satelite=0s paleta={perf_counter()-coast_done:.3f}s',flush=True)
        return result
    if atlas_ready(data_dir):
        # Avoid decoding satellite-only pixels behind completely open ocean.
        natural_color = _tiled_world_background(
            Path(data_dir) / "satellite_world", lat, lon, size, span_km,
            land_mask=ImageChops.invert(sea_mask))
    else:
        # Legacy installations/tests retain a real Natural Earth fallback.
        natural_color = physical
    satellite_done=perf_counter()
    result=recolor_physical_map(natural_color, sea_mask, style,
                                sea_source=physical,view=(lat,lon,size,span_km))
    print(f'MAPAS_FONDO relieve={relief_done-started:.3f}s costa={coast_done-relief_done:.3f}s satelite={satellite_done-coast_done:.3f}s paleta={perf_counter()-satellite_done:.3f}s',flush=True)
    return result
