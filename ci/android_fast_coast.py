"""Fast exact coastline renderer: Natural Earth geometry, no Shapely overlay.

Unchanged geographic projection and same grayscale convention as
coastline_mask.ocean_mask (255 = ocean; 0 = solid land, including lakes).
pyshp's bbox parameter rejects unrelated shapes before loading their vertices.
Fallback to the original GIS implementation for non-standard cases.
"""
from pathlib import Path
import math
import shapefile
from PIL import Image, ImageDraw, ImageFilter


def ocean_mask_fast(data_dir, lat, lon, size, span_km, *, lon_span_override=None):
    w,h=map(int,size)
    if w<=0 or h<=0 or not 0<span_km<=4500:
        raise ValueError("Extensión de costas no admitida")
    if not (-90<=lat<=90 and -180<=lon<=180):
        raise ValueError("Coordenadas inválidas")
    folder=Path(data_dir)/"land"
    files=sorted(folder.glob("*.shp"))
    if not files:
        raise FileNotFoundError("No existe el atlas costero Natural Earth")
    lat_span=span_km/111.195
    lon_span=min(359.8,lat_span*w/h/max(.08,math.cos(math.radians(lat))))
    if lon_span_override is not None:
        lon_span=float(lon_span_override)
        if not 0<lon_span<=360:
            raise ValueError("Extensión longitudinal inválida")
    west=lon-lon_span/2
    north=lat+lat_span/2
    south=max(-90,lat-lat_span/2)
    north_clip=min(90,north)
    ocean=Image.new("L",(w,h),255)
    if north_clip<=south:
        return ocean
    painter=ImageDraw.Draw(ocean)
    def project(pt,shift):
        return (round((pt[0]+shift-west)/lon_span*w),
                round((north-pt[1])/lat_span*h))
    with shapefile.Reader(str(files[0]),encoding="utf-8") as reader:
        for shift in (-360,0,360):
            bbox=(west-shift,south,west+lon_span-shift,north_clip)
            for shape in reader.iterShapes(bbox=bbox):
                if shape.shapeType not in (5,15,25,31) or not shape.points:
                    continue
                parts=list(shape.parts)+[len(shape.points)]
                for start,end in zip(parts,parts[1:]):
                    if end-start<3:
                        continue
                    points=shape.points[start:end]
                    # PIL clips the polygon to the output canvas in C.
                    # No inferred cities, coastlines or shifted geography.
                    painter.polygon([project(p,shift) for p in points],fill=0)
    return ocean.filter(ImageFilter.GaussianBlur(.75))
