"""Instant offline world locator: every continent on one true 360° map.

Uses REAL precomputed NASA / Natural Earth imagery and Natural Earth borders
from the APK. No download, expensive country intersections, or GeoNames scan.
Labels: country, continent, ocean only (never city/locality labels).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import json
import math

from PIL import Image, ImageDraw, ImageFont

WORLD_SPAN=40000
BASE_SIZE=(2160,1080)
STYLES=("natural_i","natural_ii","sentinel_2016","sentinel_maps")

CONTINENTS=(
    ("AMÉRICA DEL NORTE", -105,46),
    ("AMÉRICA DEL SUR", -62,-17),
    ("EUROPA", 19,54),
    ("ASIA", 92,42),
    ("ÁFRICA", 20,4),
    ("OCEANÍA", 139,-31),
    ("ANTÁRTIDA", 3,-78),
)
OCEANS=(
    ("OCÉANO PACÍFICO",-151,-6),
    ("PACÍFICO",166,7),
    ("OCÉANO ATLÁNTICO",-31,1),
    ("OCÉANO ÍNDICO",81,-15),
    ("OCÉANO ÁRTICO",-10,77),
    ("OCÉANO AUSTRAL",-75,-63),
)

def world_ready(data_dir):
    folder=Path(data_dir)/"world"
    manifest=folder/"world_metadata.json"
    if not manifest.is_file():
        return False
    try:
        with manifest.open(encoding="utf-8") as f:
            v=json.load(f)
        if (v.get("version") != 1 or v.get("width") != BASE_SIZE[0] or
            v.get("height") != BASE_SIZE[1] or
            len(v.get("countries",[])) < 140):
            return False
        names={c.get("name","") for c in v["countries"]}
        if "CHILE" not in names or not any("AUSTRALIA" in n for n in names):
            return False
        return all((folder/("world_"+s+".jpg")).stat().st_size>100000 for s in STYLES) and (
            folder/"world_borders.png").stat().st_size>1000
    except (ValueError, OSError, TypeError, KeyError):
        return False

def world_xy(lat,lon,rect):
    """Exact EPSG:4326 projection in [left,top,width,height]. No clipping."""
    if not (math.isfinite(float(lat)) and math.isfinite(float(lon))
            and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("Latitud o longitud fuera del mundo.")
    left,top,w,h=rect
    return (left+(lon+180)/360*w, top+(90-lat)/180*h)

@lru_cache(maxsize=4)
def _metadata(folder):
    with (Path(folder)/"world_metadata.json").open(encoding="utf-8") as f:
        return json.load(f)

@lru_cache(maxsize=3)
def _photo(folder,style):
    path=Path(folder)/("world_"+style+".jpg")
    with Image.open(path) as im:
        return im.convert("RGB").copy()

@lru_cache(maxsize=1)
def _borders(folder):
    with Image.open(Path(folder)/"world_borders.png") as im:
        return im.convert("RGBA").copy()

@lru_cache(maxsize=48)
def _font(directory,px,bold=True):
    path=Path(directory)/"assets"/("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf")
    if not path.is_file():
        raise FileNotFoundError("Falta tipografía cartográfica DejaVu: "+str(path))
    return ImageFont.truetype(str(path),int(px))

def _safe_label(draw,text,lon,lat,rect,font,occupied, *,
                color="white",stroke=2,force=False):
    x,y=world_xy(lat,lon,rect)
    bbox=draw.textbbox((0,0),text,font=font,stroke_width=stroke)
    tw=bbox[2]-bbox[0]; th=bbox[3]-bbox[1]
    px,py=x-tw/2,y-th/2
    x0,y0,w,h=rect
    box=(px-3,py-3,px+tw+3,py+th+3)
    if (box[0] < x0+3 or box[2] > x0+w-3
        or box[1] < y0+3 or box[3] > y0+h-3):
        return False
    if not force and any(not (box[2]<a[0] or box[0]>a[2] or
                              box[3]<a[1] or box[1]>a[3])
                         for a in occupied):
        return False
    occupied.append(box)
    draw.text((px,py),text,font=font,fill=color,stroke_width=stroke,
              stroke_fill=(5,18,30))
    return True

def render(data_dir,lat,lon,resolution,style,output,notify=None):
    if tuple(resolution) not in ((1080,1350),(2160,2700),(3240,4050)):
        raise ValueError("La resolución debe ser PNG vertical 4:5.")
    if style not in STYLES:
        raise ValueError("Estilo cartográfico no reconocido.")
    if not world_ready(data_dir):
        raise FileNotFoundError("Falta el atlas mundial offline completo en la APK.")
    w,h=resolution
    folder=str(Path(data_dir)/"world")
    directory=str(Path(__file__).resolve().parent)
    panel_height=round(w/2)
    top=(h-panel_height)//2
    rect=(0,top,w,panel_height)
    im=Image.new("RGB",(w,h),(13,34,55))
    dr=ImageDraw.Draw(im)
    # A faithful 360-by-180 map cannot fill a 4:5 frame without distortion.
    # The extra vertical room is an intentional contextual panel.
    title=_font(directory,max(23,round(w*.031)))
    subtitle=_font(directory,max(14,round(w*.018)),False)
    headline="VISTA MUNDIAL · TODOS LOS CONTINENTES"
    bb=dr.textbbox((0,0),headline,font=title)
    dr.text(((w-(bb[2]-bb[0]))/2,round(top*.33)),headline,
            fill="white",font=title,stroke_width=1,stroke_fill="#142739")
    line="360° DE LONGITUD · 180° DE LATITUD · SIN RECORTAR EL PLANETA"
    bb=dr.textbbox((0,0),line,font=subtitle)
    dr.text(((w-(bb[2]-bb[0]))/2,round(top*.55)),line,
            fill=(181,207,227),font=subtitle)

    # The base is a genuine prebuilt 360-degree map with real country borders.
    background=_photo(folder,style).resize((w,panel_height),Image.Resampling.BILINEAR)
    im.paste(background,(0,top))
    border=_borders(folder).resize((w,panel_height),Image.Resampling.BILINEAR)
    im.paste(border,(0,top),border)
    dr=ImageDraw.Draw(im)
    x,y=world_xy(lat,lon,rect)
    radius=max(9,round(w*.012))
    stroke=max(2,round(w*.0026))
    dr.ellipse((x-radius*1.8,y-radius*1.8,x+radius*1.8,y+radius*1.8),
               outline=(255,50,44),width=stroke)
    dr.ellipse((x-radius,y-radius,x+radius,y+radius),
               outline=(255,65,50),width=stroke)
    dr.ellipse((x-5,y-5,x+5,y+5),fill=(255,45,35),outline="white",width=2)

    occupied=[]
    country_font=_font(directory,max(10,round(w*.012)))
    major_font=_font(directory,max(11,round(w*.014)))
    cont_font=_font(directory,max(12,round(w*.014)))
    ocean_font=_font(directory,max(10,round(w*.012)),False)
    metadata=_metadata(folder)

    # Always prioritize CHILE and AUSTRALIA, as explicitly requested.
    for needle in ("CHILE","AUSTRALIA"):
        match=next((c for c in metadata["countries"] if needle in c["name"]),None)
        if not match:
            raise ValueError("Falta país necesario en atlas: "+needle)
        _safe_label(dr,match["name"],match["lon"],match["lat"],rect,
                    major_font,occupied,stroke=2,force=True)
    for name,clon,clat in CONTINENTS:
        _safe_label(dr,name,clon,clat,rect,cont_font,occupied,
                    color=(255,238,173),stroke=2,force=True)
    for name,clon,clat in OCEANS:
        _safe_label(dr,name,clon,clat,rect,ocean_font,occupied,
                    color=(205,232,245),stroke=1)
    for item in metadata["countries"]:
        if "CHILE" in item["name"] or "AUSTRALIA" in item["name"]:
            continue
        # The 4:5 view intentionally has no towns or capital labels.
        if item["area"] < .14:
            continue
        _safe_label(dr,item["name"],item["lon"],item["lat"],rect,
                    country_font,occupied,stroke=1)

    bottom_label=f"EPICENTRO  ·  {lat:+.5f}°  /  {lon:+.5f}°"
    bb=dr.textbbox((0,0),bottom_label,font=title)
    dr.text(((w-(bb[2]-bb[0]))/2,top+panel_height+max(40,round((h-top-panel_height)*.30))),
            bottom_label,font=title,fill="white")
    foot="Países: Natural Earth · Fondo: NASA / Natural Earth · Offline"
    bb=dr.textbbox((0,0),foot,font=subtitle)
    dr.text(((w-(bb[2]-bb[0]))/2,top+panel_height+max(80,round((h-top-panel_height)*.55))),
            foot,font=subtitle,fill=(184,208,227))

    output=Path(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    im.save(output,format="PNG",compress_level=1)
    if notify:
        notify("Vista mundial completa generada con todos los continentes.")
    return output
