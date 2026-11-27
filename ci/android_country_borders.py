"""Global international boundaries from REAL Natural Earth 1:10m admin-0 lines.

No hard-coded country geometry or image-coordinate approximations. The same
equirectangular projection as engine.generate is used for every view; crossing
the antimeridian is handled by shifting the search window, not data points.
"""
from pathlib import Path
from functools import lru_cache
import math
import shapefile
from PIL import Image, ImageDraw


@lru_cache(maxsize=3)
def _shape_path(directory):
    files=sorted(Path(directory).glob("*.shp"))
    return str(files[0]) if files else None


def overlay_borders(data_dir, lat, lon, size, span_km):
    w,h=map(int,size)
    overlay=Image.new("RGBA",(w,h),(0,0,0,0))
    folder=Path(data_dir)/"countries"
    filename=_shape_path(str(folder))

    if not (w>0 and h>0 and -90<=lat<=90 and -180<=lon<=180 and span_km>0):
        raise ValueError("Vista geográfica inválida")
    lat_span=span_km/111.195
    lon_span=min(359.8,lat_span*w/h/max(.08,math.cos(math.radians(lat))))
    west=lon-lon_span/2
    north=lat+lat_span/2
    south=max(-90,lat-lat_span/2)
    north_clip=min(90,north)
    if north_clip<=south:
        return overlay
    # Thin pale-gold borders like the user's reference, independently
    # of nationality, at all resolutions and zoom levels.
    width=max(1,round(w/1080*1.5))
    draw=ImageDraw.Draw(overlay)
    from android_region_borders import draw_regions
    draw_regions(draw,data_dir,lat,lon,(w,h),span_km)
    if filename is None:
        return overlay
    with shapefile.Reader(filename,encoding="utf-8") as reader:
        for shift in (-360,0,360):
            search=(west-shift,south,west+lon_span-shift,north_clip)
            for shp in reader.iterShapes(bbox=search):
                if not shp.points:
                    continue
                if shp.shapeType not in (3,13,23,5,15,25):
                    continue
                boundaries=list(shp.parts)+[len(shp.points)]
                for start,end in zip(boundaries,boundaries[1:]):
                    if end-start<2:
                        continue
                    chain=shp.points[start:end]
                    # Each section is a real Natural Earth border. Split
                    # discontinuities at the dateline instead of inventing
                    # a line spanning the entire map.
                    segment=[]
                    prev_lon=None
                    for x,y in chain:
                        if prev_lon is not None and abs(x-prev_lon)>160:
                            if len(segment)>=2:
                                draw.line(segment,fill=(238,243,154,210),width=width,joint="curve")
                            segment=[]
                        prev_lon=x
                        screen=((x+shift-west)*w/lon_span,(north-y)*h/lat_span)
                        segment.append(screen)
                    if len(segment)>=2:
                        draw.line(segment,fill=(238,243,154,210),width=width,joint="curve")
    return overlay
