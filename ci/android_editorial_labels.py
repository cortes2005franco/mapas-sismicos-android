"""Editorial worldwide labels. Points are always original GeoNames coordinates."""
from pathlib import Path
from functools import lru_cache
import math
import sqlite3
import unicodedata

# Exact editorial selection requested by the user. Chile is a whitelist,
# not a list of suggestions. No automatic Chilean towns may enter the map.
# Latitude bounds only disambiguate names; never create map coordinates.
CHILE={
"Arica y Parinacota":((-19,-17),("Arica",)),
"Tarapacá":((-21.8,-18.9),("Iquique",)),
"Antofagasta":((-26,-21.5),("Antofagasta","Calama","Taltal")),
"Atacama":((-29.5,-25.5),("Copiapó","Vallenar")),
"Coquimbo":((-32.5,-29),("La Serena","Ovalle","Illapel")),
"Valparaíso":((-34,-31.5),("Valparaíso",)),
"Metropolitana":((-34,-32.8),("Santiago",)),
"O’Higgins":((-35,-33.5),("Rancagua",)),
"Maule":((-36.6,-34.5),("Talca","Curicó")),
"Ñuble":((-37,-35.9),("Chillán",)),
"Biobío":((-38.7,-36.2),("Concepción","Los Ángeles")),
"Araucanía":((-39.5,-37.5),("Temuco",)),
"Los Ríos":((-40.5,-39),("Valdivia",)),
"Los Lagos":((-44,-40),("Osorno","Puerto Montt","Ancud","Chaitén")),
"Aysén":((-49,-44),("Coyhaique","Puerto Aysén","Cochrane","Tortel")),
"Magallanes":((-56,-48.5),("Puerto Edén","Puerto Natales","Punta Arenas","Puerto Williams")),
}
MANUAL=frozenset(n for _,names in CHILE.values() for n in names)
MANUAL_CAPITALS=frozenset(("Arica","Iquique","Antofagasta","Copiapó","La Serena",
 "Valparaíso","Santiago","Rancagua","Talca","Chillán","Concepción","Temuco",
 "Valdivia","Puerto Montt","Coyhaique","Punta Arenas"))
assert len(MANUAL_CAPITALS)==16 and MANUAL_CAPITALS<=MANUAL
ALIASES={"Coyhaique":("Coihaique",),"Puerto Aysén":("Puerto Aisén","Puerto Aisen","Aysén","Aisén"),
 "Puerto Natales":("Natales",),"Tortel":("Caleta Tortel","Pueblo de Caleta Tortel"),
 "Puerto Edén":("Villa Puerto Edén",),"Santiago":("Santiago de Chile",),
 "Pisagua":("Puerto Pisagua",),"Chaitén":("Chaiten",)}
SPECIAL_IDS={"Pisagua":"3875795","Tortel":"3869485","Puerto Edén":"3892075",
             "Villa Las Estrellas":"9072762"}
# Verified GeoNames-linked settlement coordinates, not fabricated points.
# Source: geonames.org/9072762; mapcarta.com/es/Villa_Las_Estrellas.
# Country AQ is geographical, not a claim of sovereignty.
VILLA=("9072762","Villa Las Estrellas",-62.20001,-58.96109,150,"AQ","","PPL")
CAPITAL={"PPLC","PPLA"}
SCHEMA="editorial_v3_regional_priority"
def norm(value):
    return "".join(c for c in unicodedata.normalize("NFKD",value.casefold())
                   if not unicodedata.combining(c)).strip()

def parse_rows(lines):
    for line in lines:
        a=line.rstrip("\n").split("\t")
        if len(a)<19 or (a[6]!="P" and a[0] not in SPECIAL_IDS.values()):
            continue
        try:
            lat,lon,pop=float(a[4]),float(a[5]),int(a[14] or 0)
        except ValueError:
            continue
        if not (-90<=lat<=90 and -180<=lon<=180):
            continue
        yield (a[0],a[1],lat,lon,pop,a[8],a[10],a[7],a[2],a[3])

def original_rows(folder):
    for path in sorted(Path(folder).glob("cities*.txt")):
        with path.open(encoding="utf-8") as f:
            yield from parse_rows(f)

def country_rows(code):
    """Build-time only: full Chile gazetteer, including small settlements."""
    import io
    from zipfile import ZipFile
    from urllib.request import Request,urlopen
    from time import sleep
    url=f"https://download.geonames.org/export/dump/{code}.zip"
    for attempt in range(3):
        try:
            with urlopen(Request(url,headers={"User-Agent":"MapasSismicosAndroid/0.4 (GeoNames open data)"}),timeout=90) as res:
                raw=res.read()
            with ZipFile(io.BytesIO(raw)) as z, z.open(code+".txt") as f:
                return list(parse_rows(io.TextIOWrapper(f,encoding="utf-8")))
        except (OSError,ValueError) as exc:
            if attempt==2: raise
            sleep(2**attempt)

def choose_manual(rows):
    """One genuine place per requested name; use explicit IDs for small ports."""
    byid={r[0]:r for r in rows}
    selected={}
    for region,(limits,names) in CHILE.items():
        for label in names:
            keys={norm(v) for v in (label,*ALIASES.get(label,()))}
            candidates=[r for r in rows if r[5]=="CL" and limits[0]<=r[2]<=limits[1]
                        and -80<=r[3]<=-65 and r[7] not in {"PPLX","PPLQ","PPLH","PPLW","PPLS"}]
            exact=[r for r in candidates if norm(r[1]) in keys or norm(r[8]) in keys]
            matches=exact or [r for r in candidates if keys.intersection(map(norm,r[9].split(",")))]
            special=byid.get(SPECIAL_IDS.get(label))
            if special is not None:
                assert special[5]=="CL" and limits[0]<=special[2]<=limits[1],(label,special)
                row=special
            elif matches:
                row=max(matches,key=lambda r:(r[7] in CAPITAL,r[4],r[7]=="PPLA2"))
            else:
                raise ValueError(f"No se encontró la localidad solicitada {label} en {region}; no inventar coordenadas")
            selected[label]=row
    assert set(selected)==MANUAL
    assert len({r[0] for r in selected.values()})==len(selected)
    return selected

def build_editorial(con,folder):
    rows=list(original_rows(folder))
    if len(rows)<30000:
        raise ValueError("GeoNames original incompleto")
    chosen={}
    def add(row,rank,label=None):
        chosen[row[0]]=(row[0],label or row[1],*row[2:8],rank)
    # Outside Chile only first-order administrative capitals. Select one seat
    # per administrative division; national capitals are used when they are the
    # sole known capital for that division, not as extra secondary cities.
    groups={}
    for r in rows:
        if r[5] not in {"CL","AQ"} and r[7] in CAPITAL and r[5]:
            key=(r[5],r[6]) if r[6] else (r[5],"national")
            if r[7]=="PPLA" and not r[6]: continue
            groups.setdefault(key,[]).append(r)
    for group in groups.values():
        row=max(group,key=lambda r:(r[7]=="PPLA",r[4],r[0]))
        if row[5]=="PE" and norm(row[1])=="tacna":
            add(row,4,"Tacna")
        else:
            add(row,2 if row[7]=="PPLA" else 3)
    # GeoNames cities1000 may omit Pisagua, Tortel or Puerto Edén. Read the
    # full CL file at build time; the phone only receives this compact index.
    chile=country_rows("CL")
    all_cl={r[0]:r for r in rows if r[5]=="CL"}
    all_cl.update({r[0]:r for r in chile})
    for label,row in choose_manual(list(all_cl.values())).items():
        add(row,5 if label in MANUAL_CAPITALS else 4,label)
    # Villa Las Estrellas is a requested Antarctic locality, not an admin seat.
    # Use a matching GeoNames record if present, otherwise the verified source.
    villa=next((r for r in rows if r[0]==VILLA[0]),VILLA)
    add(villa,4,"Villa Las Estrellas")
    assert any(x[1]=="Tacna" and x[5]=="PE" for x in chosen.values())
    assert {x[1] for x in chosen.values() if x[5]=="CL"}==MANUAL
    assert {x[1] for x in chosen.values() if x[5]=="AQ"}=={"Villa Las Estrellas"}
    con.execute("""CREATE TABLE editorial(
        geonameid TEXT PRIMARY KEY,name TEXT NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,
        pop INTEGER NOT NULL,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER NOT NULL)""")
    con.executemany("INSERT INTO editorial VALUES (?,?,?,?,?,?,?,?,?)",chosen.values())
    con.execute("CREATE INDEX editorial_lat_rank ON editorial(lat,rank)")
    con.execute("INSERT INTO meta VALUES ('editorial_schema',?)",(SCHEMA,))
    print("Catálogo editorial:",len(chosen),"capitales mundiales y selección manual:",len(MANUAL),"Chile + Tacna + Villa Las Estrellas",flush=True)

def _db(root):
    return Path(root)/"cities"/"geonames_fast.sqlite3"

def ready(root):
    return _ready(str(_db(root)))

@lru_cache(maxsize=8)
def _is_valid(path,stamp):
    try:
        with sqlite3.connect("file:"+path+"?mode=ro",uri=True) as con:
            return con.execute("SELECT value FROM meta WHERE key='editorial_schema'").fetchone()==(SCHEMA,)
    except sqlite3.Error:
        return False

def _ready(path):
    try:
        return _is_valid(path,Path(path).stat().st_mtime_ns)
    except OSError:
        return False

def spans(lat,w,h,span_km):
    ls=span_km/111.195
    return ls,min(359.8,ls*w/h/max(.08,math.cos(math.radians(lat))))

def visible_rows(root,lat,lon,w,h,span_km):
    ls,os=spans(lat,w,h,span_km)
    # Identical candidate policy at every scale; only the viewport changes.
    with sqlite3.connect("file:"+str(_db(root))+"?mode=ro",uri=True) as con:
        rows=con.execute("""SELECT name,lat,lon,pop,country,admin1,feature,rank FROM editorial
                            WHERE lat BETWEEN ? AND ?
                            ORDER BY rank DESC,pop DESC,name""",
                         (max(-90,lat-ls/2),min(90,lat+ls/2))).fetchall()
    # Antimeridian-safe and exactly the same projection as the original raster.
    seen=set()
    output=[]
    for row in rows:
        dl=(row[2]-lon+180)%360-180
        if abs(dl)>os/2:
            continue
        key=(row[4],row[5],norm(row[0]))
        if key in seen:
            continue
        seen.add(key)
        output.append(row)
    return output

@lru_cache(maxsize=24)
def _font(size):
    from PIL import ImageFont
    paths=[Path(__file__).resolve().parent/"assets"/"DejaVuSans-Bold.ttf",
           Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")]
    for path in paths:
        if path.is_file():
            return ImageFont.truetype(str(path),size)
    return ImageFont.load_default()

def draw_labels(draw,root,w,h,lat,lon,span_km,*,sea_mask=None,epicenter_scale=1.0):
    """Whitelist-first, strictly collision-free layout at every scale.

    Keep the exact geographic marker and try small, local text offsets.
    Never force overlapping text into an overcrowded view.
    """
    ls,os=spans(lat,w,h,span_km)
    rows=visible_rows(root,lat,lon,w,h,span_km)
    # The actual map already has its red epicenter. Protect the solid center
    # but permit precise city labels above it, over the thin outer rings.
    # City coordinates and marker anchors are NEVER changed.
    radius=w*.019*epicenter_scale
    occupied=[(w/2-radius,h/2-radius,w/2+radius,h/2+radius),(0,h-w*.014,w,h)]
    if sea_mask is None and (Path(root)/"editorial_v1"/"coast_r00_c00.png").is_file():
        from offline_reference_palette import editorial_ocean_mask
        sea_mask=editorial_ocean_mask(root,lat,lon,(w,h),span_km)
    if sea_mask is not None:
        assert sea_mask.mode=="L" and sea_mask.size==(w,h)
    def land_fraction(b):
        if sea_mask is None:
            return 1.0
        x0,y0,x1,y1=b
        bounds=(math.floor(x0),math.floor(y0),math.ceil(x1),math.ceil(y1))
        crop=sea_mask.crop(bounds)
        lo,hi=crop.getextrema()
        if hi<=127: return 1.0
        if lo>127: return 0.0
        hist=crop.histogram()
        return sum(hist[:128])/(crop.width*crop.height)
    def on_land(b):
        return land_fraction(b)==1.0
    cell=max(24,round(w/30))
    grid={}
    def cells(b):
        return [(x,y) for x in range(math.floor(b[0]/cell),math.floor(b[2]/cell)+1)
                      for y in range(math.floor(b[1]/cell),math.floor(b[3]/cell)+1)]
    def reserve(b):
        for k in cells(b):
            grid.setdefault(k,[]).append(b)
    for box in occupied:
        reserve(box)
    from android_territory import focus_label
    focus_country,focus_region,focus_box=focus_label(draw,root,w,h,lat,lon,epicenter_scale,_font)
    if focus_box is not None:
        reserve(focus_box)
    def intersects(a,b):
        return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]
    def overlaps(b):
        return any(intersects(b,a) for k in cells(b) for a in grid.get(k,()))
    def location(row):
        return ((.5+((row[2]-lon+180)%360-180)/os)*w,
                (.5-(row[1]-lat)/ls)*h)
    points=[(row,*location(row)) for row in rows]
    # Every marker retains its data coordinate; reserve their immediate space.
    for _,x,y in points:
        reserve((x-3,y-3,x+3,y+3))
    rendered=[]
    for row,x,y in points:
        name,_,_,pop,country,admin,feature,rank=row
        # Chile's selected capitals and extras have priority over every
        # ordinary international label. The city point remains invariant.
        required=(country=="CL" and name in MANUAL) or name in {"Tacna","Villa Las Estrellas"}
        size=max(13,round(w*(.012 if rank>=5 else .0105 if rank>=4 else .010)))
        stroke=max(1,round(w/1150))
        selected=None
        best=None
        sizes=tuple(dict.fromkeys((size,max(12,round(size*.86)),max(11,round(size*.74)))))
        if required:
            sizes=tuple(dict.fromkeys((*sizes,max(10,round(w*.0065)))))
        for fsize in sizes:
            font=_font(fsize)
            tb=draw.textbbox((0,0),name,font=font,stroke_width=stroke)
            tw,th=tb[2]-tb[0],tb[3]-tb[1]
            gaps=[max(6,round(w*.003)),round(w*.006),round(w*.011)]
            if required or (abs(x-w/2)<radius+w*.014 and abs(y-h/2)<radius+w*.014):
                gaps.extend(round(w*f) for f in (.019,.027,.036,.05))
            # First try directly above and slightly to either side of the
            # real anchor; never clamp an arbitrary distant city to an edge.
            # Only requested cities can use wider inland offsets or, if
            # above is impossible at a coast/frame edge, a below-anchor label.
            offsets=[0,.25,-.25,.45,-.45]
            if required:
                offsets.extend((.65,-.65,.9,-.9,1.2,-1.2))
            for above in ((True,False) if required else (True,)):
                for gap in gaps:
                    for offset in offsets:
                        tx=x-tw/2+tw*offset
                        ty=y-gap-th if above else y+gap
                        if required:
                            tx=max(4,min(w-tw-4,tx))
                        b=(tx-2,ty-2,tx+tw+2,ty+th+2)
                        if b[0]<2 or b[1]<2 or b[2]>w-2 or b[3]>h-2 or overlaps(b):
                            continue
                        fraction=land_fraction(b)
                        candidate=(tx,ty,b,font,tb)
                        if fraction==1.0:
                            selected=candidate
                            break
                        # On very small islands/peninsulas a complete text
                        # rectangle cannot fit on land. Keep the label attached
                        # to its true point; prefer maximal land coverage, never
                        # a detached label entirely on water.
                        if required and fraction>0:
                            dx=max(b[0]-x,0,x-b[2])
                            dy=max(b[1]-y,0,y-b[3])
                            score=(fraction,above,-math.hypot(dx,dy),fsize)
                            if best is None or score>best[0]:
                                best=(score,candidate)
                    if selected: break
                if selected: break
            if selected: break
        if selected is None and best is not None:
            selected=best[1]
        if selected is None:
            continue
        tx,ty,b,font,tb=selected
        reserve(b)
        r=max(2,round(w*(.0021 if rank>=4 else .0016)))
        # A short leader always ends at the exact city point. The red
        # epicenter retains priority over markers within its solid center.
        in_epicenter=math.hypot(x-w/2,y-h/2)<=radius
        if not in_epicenter:
            ex,ey=max(b[0],min(x,b[2])),max(b[1],min(y,b[3]))
            if math.hypot(ex-x,ey-y)>w*.006:
                draw.line((x,y,ex,ey),fill=(242,235,212,185),width=1)
            draw.ellipse((x-r,y-r,x+r,y+r),fill=(255,236,187,255) if rank>=4 else (255,255,255,255),
                         outline=(18,25,28,255),width=max(1,stroke))
        draw.text((tx-tb[0],ty-tb[1]),name,font=font,
                  fill=(255,242,207,255) if rank>=4 else (255,255,255,255),
                  stroke_width=stroke,stroke_fill=(12,19,24,255))
        rendered.append(name)
    # Continental country names retain their actual Natural Earth label
    # positions. Capitals have priority; skip only optional country names
    # that would cover a city. No invented centroid or country coordinate.
    if span_km>2800:
        for name,clat,clon in country_names(root):
            if focus_country and norm(name)==norm(focus_country):
                continue
            dl=(clon-lon+180)%360-180
            if abs(dl)>os/2 or abs(clat-lat)>ls/2:
                continue
            x=(.5+dl/os)*w
            y=(.5-(clat-lat)/ls)*h
            font=_font(max(12,round(w*.016)))
            tb=draw.textbbox((0,0),name,font=font,stroke_width=2)
            tw,th=tb[2]-tb[0],tb[3]-tb[1]
            tx,ty=x-tw/2,y-th/2
            b=(tx-2,ty-2,tx+tw+2,ty+th+2)
            if b[0]<2 or b[1]<2 or b[2]>w-2 or b[3]>h-2 or overlaps(b) or not on_land(b):
                continue
            draw.text((tx-tb[0],ty-tb[1]),name,font=font,fill=(235,222,191,255),
                      stroke_width=2,stroke_fill=(16,24,28,255))
            reserve(b)
    return rendered


@lru_cache(maxsize=3)
def country_names(root):
    folder=Path(root)/"country_areas"
    files=sorted(folder.glob("*.shp"))
    if not files:
        return ()
    import shapefile
    result=[]
    with shapefile.Reader(str(files[0]),encoding="utf-8") as reader:
        for record in reader.iterRecords():
            fields=record.as_dict()
            try:
                x,y=float(fields["LABEL_X"]),float(fields["LABEL_Y"])
            except (KeyError,TypeError,ValueError):
                continue
            name=fields.get("NAME_ES") or fields.get("NAME") or fields.get("ADMIN")
            if name and -180<=x<=180 and -90<=y<=90:
                result.append((str(name).upper(),y,x))
    return tuple(result)
