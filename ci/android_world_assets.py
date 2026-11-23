"""Prepare REAL offline world view assets once, while GitHub packages the atlas.

Maps are downscaled solely from the bundled NASA Blue Marble and Natural Earth
rasters; country outlines and geographical label anchors come from Natural Earth
admin-0 110m polygons. No placeholder maps or internet at Android runtime.
"""
from __future__ import annotations
from pathlib import Path
import json
import math
from PIL import Image, ImageDraw, ImageEnhance
import shapefile
from shapely.geometry import shape
from offline_reference_palette import recolor_physical_map

W,H=2160,1080
SHAPE_VERSION=1
STYLES=("natural_i","natural_ii","sentinel_2016","sentinel_maps")

def xy(lon,lat):
    return ((lon+180)/360*W, (90-lat)/180*H)

def _global_from_tiles(folder,prefix,side):
    folder=Path(folder)
    image=Image.new("RGB",(W,H))
    for row in range(6):
        for col in range(12):
            path=folder/f"{prefix}_r{row:02d}_c{col:02d}.jpg"
            if not path.is_file():
                raise FileNotFoundError("Tesela mundial real ausente: "+str(path))
            with Image.open(path) as source:
                # Decode small JPEG via DCT shrink before resizing.
                source.draft("RGB",(side,side))
                fragment=source.convert("RGB").resize((W//12,H//6),
                                                        Image.Resampling.BILINEAR)
            image.paste(fragment,(col*(W//12),row*(H//6)))
    return image

def _polygons(record):
    if record.geom_type=="Polygon":
        yield record
    elif record.geom_type=="MultiPolygon":
        yield from record.geoms

def _country_data(folder):
    paths=sorted(Path(folder).glob("*.shp"))
    if len(paths)!=1:
        raise RuntimeError("Atlas Natural Earth sin única capa de países.")
    countries=[]
    land_mask=Image.new("L",(W,H),255)
    painter=ImageDraw.Draw(land_mask)
    borders=Image.new("RGBA",(W,H),(0,0,0,0))
    outlines=ImageDraw.Draw(borders)
    with shapefile.Reader(str(paths[0]),encoding="utf-8") as reader:
        for item in reader.iterShapeRecords():
            props=item.record.as_dict()
            english=props.get("NAME") or props.get("ADMIN") or props.get("NAME_EN")
            spanish=props.get("NAME_ES")
            name=str(spanish if spanish not in ("-99","None","",None) else english or "").strip()
            if not name:
                continue
            geom=shape(item.shape.__geo_interface__)
            if not geom.is_valid:
                geom=geom.buffer(0)
            if geom.is_empty:
                continue
            pieces=list(_polygons(geom))
            if not pieces:
                continue
            biggest=max(pieces,key=lambda g:g.area)
            anchor=biggest.representative_point()
            area=sum(abs(p.area) for p in pieces)
            if area<0.01:
                continue
            # Preserve labels at representative points that lie inside
            # the actual country, not at a made-up screen position.
            countries.append({"name":name.upper(),"lat":round(anchor.y,5),
                              "lon":round(anchor.x,5),"area":round(area,5)})
            for poly in pieces:
                pts=[xy(x,y) for x,y in poly.exterior.coords]
                if len(pts)>=3:
                    painter.polygon(pts,fill=0)
                    outlines.line(pts,fill=(232,241,244,155),width=2,joint="curve")
                for hole in poly.interiors:
                    inner=[xy(x,y) for x,y in hole.coords]
                    if len(inner)>=3:
                        painter.polygon(inner,fill=255)
                        outlines.line(inner,fill=(230,242,252,125),width=1)
    if len(countries)<140:
        raise RuntimeError("No están todos los países reales Natural Earth: "+str(len(countries)))
    countries.sort(key=lambda c:c["area"],reverse=True)
    return countries,land_mask,borders

def build_world_assets(data_dir,app_root):
    data_dir=Path(data_dir)
    app_root=Path(app_root)
    target=app_root/"world"
    target.mkdir(parents=True,exist_ok=True)
    physical=_global_from_tiles(data_dir/"relief_fast","ne_relief",1350)
    natural=_global_from_tiles(app_root/"satellite_world","bmng_200406",1800)
    countries,water,borders=_country_data(data_dir/"country_areas")
    bases={
        "natural_i":physical,
        "natural_ii":ImageEnhance.Contrast(ImageEnhance.Color(physical).enhance(1.08)).enhance(1.09),
        "sentinel_2016":recolor_physical_map(natural,water,"sentinel_2016",
                                             sea_source=physical),
        "sentinel_maps":recolor_physical_map(natural,water,"sentinel_maps",
                                             sea_source=physical)
    }
    for style,image in bases.items():
        output=target/("world_"+style+".jpg")
        image.convert("RGB").save(output,format="JPEG",quality=91,
                                   subsampling=0,optimize=True)
        if output.stat().st_size<100_000:
            raise RuntimeError("Mapa mundial incompleto: "+style)
    borders.save(target/"world_borders.png",format="PNG",optimize=True)
    metadata={
        "version":SHAPE_VERSION,
        "projection":"EPSG:4326 equirectangular -180..180, 90..-90",
        "source":"NASA Blue Marble Next Generation + Natural Earth 110m and 10m",
        "countries":countries,
        "width":W,"height":H
    }
    (target/"world_metadata.json").write_text(json.dumps(metadata,ensure_ascii=False),
                                                encoding="utf-8")
    if not any(c["name"] in ("CHILE",) for c in countries):
        raise RuntimeError("Natural Earth: faltó CHILE en vista mundial.")
    if not any("AUSTRALIA" in c["name"] for c in countries):
        raise RuntimeError("Natural Earth: faltó AUSTRALIA en vista mundial.")
    print(f"VISTA MUNDIAL REAL: {len(countries)} países, cuatro estilos, 360 grados.")
    return target
