"""Editorial worldwide labels. Points are always original GeoNames coordinates."""
from pathlib import Path
from functools import lru_cache
import math
import sqlite3
import unicodedata

# All 16 Chilean regions. First entry is the administrative capital.
CHILE={
"15":("Arica","Putre"),
"01":("Iquique","Alto Hospicio","Pozo Almonte"),
"02":("Antofagasta","Calama","Tocopilla","Taltal","Mejillones"),
"03":("Copiapó","Caldera","Diego de Almagro","Vallenar"),
"04":("La Serena","Coquimbo","Los Vilos","Illapel","Ovalle"),
"05":("Valparaíso","Los Andes","San Felipe","Quillota","San Antonio","Viña del Mar"),
"13":("Santiago","Puente Alto","Melipilla","Talagante","San Bernardo"),
"06":("Rancagua","San Fernando","Pichilemu","Rengo","Santa Cruz"),
"07":("Talca","Curicó","Linares","Cauquenes","Constitución"),
"16":("Chillán","San Carlos","Bulnes","Quirihue"),
"08":("Concepción","Los Ángeles","Lebu","Coronel","Arauco"),
"09":("Temuco","Angol","Villarrica","Pucón"),
"14":("Valdivia","La Unión","Río Bueno","Panguipulli"),
"10":("Puerto Montt","Osorno","Castro","Ancud","Quellón"),
"11":("Coyhaique","Puerto Aysén","Chile Chico","Cochrane"),
"12":("Punta Arenas","Puerto Natales","Porvenir","Puerto Williams"),
}
ALIASES={"Coyhaique":("Coihaique",),"Puerto Aysén":("Puerto Aisén","Puerto Aisen"),
         "Puerto Natales":("Natales",),"Diego de Almagro":("Pueblo Hundido",)}
CAPITAL={"PPLC","PPLA"}
SCHEMA="editorial_v1"
def norm(value):
    return "".join(c for c in unicodedata.normalize("NFKD",value.casefold())
                   if not unicodedata.combining(c)).strip()

def original_rows(folder):
    # Direct official GeoNames TSV keeps administrative seats below ordinary
    # population thresholds, including alternate spellings of Chilean cities.
    for path in sorted(Path(folder).glob("cities*.txt")):
        with path.open(encoding="utf-8") as f:
            for line in f:
                a=line.rstrip("\n").split("\t")
                if len(a)<19 or a[6]!="P":
                    continue
                try:
                    lat,lon,pop=float(a[4]),float(a[5]),int(a[14] or 0)
                except ValueError:
                    continue
                if not (-90<=lat<=90 and -180<=lon<=180):
                    continue
                yield (a[0],a[1],lat,lon,pop,a[8],a[10],a[7],a[2],a[3])

def build_editorial(con,folder):
    # Store selected rows separately, leaving the full original city index intact.
    rows=list(original_rows(folder))
    if len(rows)<30000:
        raise ValueError("GeoNames original incompleto")
    chosen={}
    def add(row,rank,label=None):
        key=row[0]
        item=(key,label or row[1],*row[2:8],rank)
        if key not in chosen or chosen[key][-1]<rank or (label and chosen[key][-1]==rank):
            chosen[key]=item
    groups={}
    cl=[r for r in rows if r[5]=="CL"]
    for r in rows:
        if r[7] in CAPITAL:
            add(r,3 if r[7]=="PPLC" else 2)
        if r[5]!="CL" and r[6] and r[7] not in CAPITAL and r[7] not in {"PPLX","PPLQ","PPLH","PPLW","PPLS"}:
            groups.setdefault((r[5],r[6]),[]).append(r)
    for group in groups.values():
        # A small, stable selection per state/region, independent of zoom:
        # provincial seats and major populations rather than random villages.
        group.sort(key=lambda r:(r[4],r[7]=="PPLA2",r[0]),reverse=True)
        for r in group[:3]:
            add(r,1)
        seats=[r for r in group if r[7]=="PPLA2"]
        if seats:
            add(seats[0],1)
    missing=[]
    for region,names in CHILE.items():
        for n,label in enumerate(names):
            keys={norm(v) for v in (label,*ALIASES.get(label,()))}
            direct=[r for r in cl if norm(r[1]) in keys or norm(r[8]) in keys]
            matches=direct
            if not any(r[6]==region for r in direct):
                matches=direct+[r for r in cl if keys.intersection(map(norm,r[9].split(",")))]
            if not matches:
                missing.append((region,label,n))
                continue
            row=max(matches,key=lambda r:(r[6]==region,r[7] in CAPITAL,r[4]))
            add(row,3 if row[7]=="PPLC" else (2 if n==0 else 1),label)
    required={"Copiapó","Caldera","Diego de Almagro","Vallenar","Valparaíso","Los Andes",
              "La Serena","Coquimbo","Los Vilos","Illapel","Ovalle"}
    assert not [(r,n) for r,n,k in missing if k==0 or n in required],missing
    if missing:
        print("GeoNames no contiene estas localidades opcionales:",missing,flush=True)
    con.execute("""CREATE TABLE editorial(
        geonameid TEXT PRIMARY KEY,name TEXT NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,
        pop INTEGER NOT NULL,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER NOT NULL)""")
    con.executemany("INSERT INTO editorial VALUES (?,?,?,?,?,?,?,?,?)",chosen.values())
    con.execute("CREATE INDEX editorial_lat_rank ON editorial(lat,rank)")
    con.execute("INSERT INTO meta VALUES ('editorial_schema',?)",(SCHEMA,))
    print("Catálogo editorial:",len(chosen),"ciudades auténticas; Chile:",sum(r[5]=="CL" for r in chosen.values()),flush=True)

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
    minimum=1 if span_km<=2800 else 2
    with sqlite3.connect("file:"+str(_db(root))+"?mode=ro",uri=True) as con:
        rows=con.execute("""SELECT name,lat,lon,pop,country,admin1,feature,rank FROM editorial
                            WHERE lat BETWEEN ? AND ? AND rank>=?
                            ORDER BY rank DESC,pop DESC,name""",
                         (max(-90,lat-ls/2),min(90,lat+ls/2),minimum)).fetchall()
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

def draw_labels(draw,root,w,h,lat,lon,span_km):
    """Capital-first layout. Move text only; the exact point is never moved.

    In extremely dense maps try smaller labels and leader lines; keep capitals
    even if there is no collision-free placement. Secondary places may overlap
    only after all candidate positions have been tried.
    """
    ls,os=spans(lat,w,h,span_km)
    rows=visible_rows(root,lat,lon,w,h,span_km)
    # Reserve the original epicenter center and attribution strip.
    radius=w*.058
    occupied=[(w/2-radius,h/2-radius,w/2+radius,h/2+radius),(0,h-w*.014,w,h)]
    cell=max(24,round(w/24))
    grid={}
    def cells(b):
        return [(x,y) for x in range(math.floor(b[0]/cell),math.floor(b[2]/cell)+1)
                      for y in range(math.floor(b[1]/cell),math.floor(b[3]/cell)+1)]
    def reserve(b):
        for k in cells(b):
            grid.setdefault(k,[]).append(b)
    for box in occupied:
        reserve(box)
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
        size=max(12,round(w*(.016 if rank==3 else .014 if rank==2 else .0115)))
        stroke=max(1,round(w/850))
        selected=None
        fallback=None
        for fsize in (size,max(11,round(size*.84)),max(10,round(size*.70))):
            font=_font(fsize)
            tb=draw.textbbox((0,0),name,font=font,stroke_width=stroke)
            tw,th=tb[2]-tb[0],tb[3]-tb[1]
            for gap in (max(6,round(w*.005)),round(w*.016),round(w*.035),round(w*.07)):
                placements=((x+gap,y-th/2),(x-gap-tw,y-th/2),(x-tw/2,y-gap-th),
                            (x-tw/2,y+gap),(x+gap,y-gap-th),(x-gap-tw,y+gap),
                            (x+gap,y+gap),(x-gap-tw,y-gap-th))
                for tx,ty in placements:
                    tx=max(3,min(w-tw-3,tx))
                    ty=max(3,min(h-th-3,ty))
                    b=(tx-2,ty-2,tx+tw+2,ty+th+2)
                    if fallback is None:
                        fallback=(tx,ty,b,font,tb)
                    if not overlaps(b):
                        selected=(tx,ty,b,font,tb)
                        break
                if selected: break
            if selected: break
        if selected is None:
            # Capitals must not disappear. Chile's specifically curated cities
            # also remain visible. Elsewhere dense secondary cities yield.
            if rank<2 and country!="CL":
                continue
            selected=fallback
        if selected is None:
            continue
        tx,ty,b,font,tb=selected
        reserve(b)
        r=max(2,round(w*(.0027 if rank>=2 else .0018)))
        if abs(tx-x)>w*.016 or abs(ty-y)>w*.016:
            draw.line((x,y,max(b[0],min(x,b[2])),max(b[1],min(y,b[3]))),
                      fill=(245,229,182,210),width=max(1,stroke))
        draw.ellipse((x-r,y-r,x+r,y+r),fill=(255,224,157,255) if rank>=2 else (255,255,255,255),
                     outline=(18,25,28,255),width=max(1,stroke))
        draw.text((tx-tb[0],ty-tb[1]),name,font=font,
                  fill=(255,239,192,255) if rank>=2 else (255,255,255,255),
                  stroke_width=stroke,stroke_fill=(12,19,24,255))
        rendered.append(name)
    # Continental country names retain their actual Natural Earth label
    # positions. Capitals have priority; skip only optional country names
    # that would cover a city. No invented centroid or country coordinate.
    if span_km>2800:
        for name,clat,clon in country_names(root):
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
            if b[0]<2 or b[1]<2 or b[2]>w-2 or b[3]>h-2 or overlaps(b):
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
