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
SCHEMA="editorial_v6_caribbean_capitals"
# Explicit editorial exceptions to the first-order-capital policy.
# Values are original GeoNames names/aliases, not invented coordinates.
EXTRA_CITIES={
    "DO":{"Santo Domingo":("Santo Domingo",)},
    "PR":{"San Juan":("San Juan",)},
    "US":{"Los Ángeles":("Los Angeles",),"Las Vegas":("Las Vegas",)},
    "PE":{"Ica":("Ica",),"Huancayo":("Huancayo",)},
    "RU":{"Petropávlovsk-Kamchatski":("Petropavlovsk-Kamchatsky","Petropavlovsk-Kamchatskiy","Petropavlovsk-Kamchatskij"),
          "Magadán":("Magadan",),"Anádyr":("Anadyr",),
          "Yakutsk":("Yakutsk",),"Jabárovsk":("Khabarovsk",),
          "Vladivostok":("Vladivostok",),"Yuzhno-Sajalinsk":("Yuzhno-Sakhalinsk",)}
}
def required_city(row):
    name,_,_,_,country,*_=row
    return ((country=="CL" and name in MANUAL)
            or name in EXTRA_CITIES.get(country,{})
            or row[6]=="PPLC"
            or (country,name) in {("PE","Tacna"),("AQ","Villa Las Estrellas")})

def essential_label(row,lat,lon):
    # National capitals, explicit editorial cities and the most important
    # selected regional capitals receive collision protection globally.
    distance=math.hypot(row[1]-lat,((row[2]-lon+180)%360-180)*max(.08,math.cos(math.radians(lat))))
    return required_city(row) or (row[6]=="PPLA" and (row[3]>=500000 or distance<=2))

def choose_extras(rows):
    result={}
    for country,places in EXTRA_CITIES.items():
        pool=[r for r in rows if r[5]==country]
        for label,aliases in places.items():
            keys={norm(x) for x in (label,*aliases)}
            matches=[r for r in pool if norm(r[1]) in keys or norm(r[8]) in keys]
            if not matches:
                matches=[r for r in pool if keys.intersection(map(norm,r[9].split(",")))]
            if not matches:
                raise ValueError("Falta localidad editorial GeoNames: "+country+" "+label)
            result[(country,label)]=max(matches,key=lambda r:(r[4],r[7] in CAPITAL))
    return result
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

def english_alternates(ids,lines):
    """English names tied to exact GeoNames IDs; reject old/colloquial names."""
    best={}
    for line in lines:
        fields=line.rstrip("\r\n").split("\t")
        if len(fields)<8 or fields[1] not in ids or fields[2]!="en":
            continue
        name=fields[3].strip()
        if not name or fields[6]=="1" or fields[7]=="1":
            continue
        key=(fields[4]=="1",fields[5]!="1")
        old=best.get(fields[1])
        if old is None or key>old[0]:
            best[fields[1]]=(key,name)
    return {gid:name for gid,(_,name) in best.items()}

def download_english_alternates(ids):
    """Build-time only; stream the official alternateNamesV2 archive."""
    import tempfile,io,shutil
    from zipfile import ZipFile
    from urllib.request import Request,urlopen
    from time import sleep
    url="https://download.geonames.org/export/dump/alternateNamesV2.zip"
    for attempt in range(3):
        try:
            with tempfile.TemporaryFile() as archive:
                with urlopen(Request(url,headers={"User-Agent":"MapasSismicosAndroid/0.4"}),timeout=180) as source:
                    shutil.copyfileobj(source,archive,1024*1024)
                archive.seek(0)
                with ZipFile(archive) as z, z.open("alternateNamesV2.txt") as raw:
                    return english_alternates(ids,io.TextIOWrapper(raw,encoding="utf-8"))
        except (OSError,ValueError) as exc:
            if attempt==2: raise
            sleep(2**attempt)

ENGLISH_EDITORIAL={
    ("US","Los Ángeles"):"Los Angeles",
    ("RU","Petropávlovsk-Kamchatski"):"Petropavlovsk-Kamchatsky",
    ("RU","Magadán"):"Magadan",("RU","Anádyr"):"Anadyr",
    ("RU","Jabárovsk"):"Khabarovsk",("RU","Yuzhno-Sajalinsk"):"Yuzhno-Sakhalinsk",
}
def english_city(row,label,alternates):
    if row[5] in {"CL","AQ"}:
        return label
    return ENGLISH_EDITORIAL.get((row[5],label)) or alternates.get(row[0]) or (
        row[1] if len(row)<9 or all(ord(c)<768 or "LATIN" in unicodedata.name(c,"") for c in row[1])
        else row[8] or row[1])

@lru_cache(maxsize=4)
def _city_english_names(path,stamp):
    with sqlite3.connect("file:"+path+"?mode=ro",uri=True) as con:
        try:
            return {(country,name,lat,lon):english for country,name,lat,lon,english in
                    con.execute("SELECT e.country,e.name,e.lat,e.lon,n.english FROM editorial e JOIN editorial_english n USING(geonameid)")}
        except sqlite3.Error:
            return {}

def city_english_names(root):
    path=_db(root)
    if not path.is_file():
        return {}
    return _city_english_names(str(path),path.stat().st_mtime_ns)

def build_editorial(con,folder):
    rows=list(original_rows(folder))
    if len(rows)<30000:
        raise ValueError("GeoNames original incompleto")
    chosen={}
    source_rows={}
    def add(row,rank,label=None):
        chosen[row[0]]=(row[0],label or row[1],*row[2:8],rank)
        source_rows[row[0]]=row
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
    # Include requested non-capital cities, preserving their genuine feature
    # class and coordinates. National and regional capital records remain.
    for (_,label),row in choose_extras(rows).items():
        add(row,6,label)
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
    english=download_english_alternates(set(chosen))
    con.execute("CREATE TABLE editorial_english(geonameid TEXT PRIMARY KEY,english TEXT NOT NULL)")
    con.executemany("INSERT INTO editorial_english VALUES (?,?)",
                    ((gid,english_city(source_rows[gid],row[1],english)) for gid,row in chosen.items()))
    print("GeoNames English alternate names:",len(english),"selected records:",len(chosen),flush=True)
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

# Continental views retain the national capitals, a small number of major
# regional seats, and the editorial Chilean cities closest to the epicenter.
# This is a display policy only; all original geocoded records stay in SQLite.
# Overview maps of the Caribbean need a hierarchy of geography, not an
# exhaustive gazetteer. Small sovereign states remain real countries in the
# atlas; omitting a label is only a cartographic choice, never a change of
# sovereignty or boundaries. Close views and exact epicenter labels remain.
CARIBBEAN_DETAIL_MAX_KM=1200
CARIBBEAN_MINOR_CODES=frozenset({
    "AIA","ATG","ABW","BHS","BRB","BLM","BES","CYM","CUW","DMA","GLP",
    "GRD","GUF","KNA","LCA","MAF","MSR","MTQ","PRI","SXM","TCA","USV",
    "VIR","VGB","VCT","SNA","SER","BRI"
})
CARIBBEAN_MINOR_NAMES=frozenset({
    "islas virgenes de los estados unidos","islas virgenes estadounidenses",
    "islas virgenes de estados unidos","islas virgenes britanicas",
    "islas turcas y caicos","islas caiman","isla serranilla","serranilla",
    "bajo nuevo","bahamas","santa lucia","barbados","dominica",
    "antigua y barbuda","anguila","montserrat","granada",
    "san cristobal y nieves","san vicente y las granadinas",
    "aruba","curazao","puerto rico","bonaire","saba","san eustaquio",
    "san martin","sint maarten","san bartolome","guadalupe","martinica",
    "guayana francesa","francia"
})
CARIBBEAN_MINOR_CITY_CODES=frozenset({
    "AI","AG","AW","BS","BB","BL","BQ","KY","CW","DM","GP","GD","GF",
    "KN","LC","MF","MS","MQ","PR","SX","TC","VI","VG","VC"
})
def in_caribbean_label_zone(lat,lon):
    return 0<=lat<=30 and -90<=((lon+180)%360-180)<=-50

# Sovereign island countries must retain their country names, even in
# overview maps. Keep the earlier compact type and optional dependency
# / secondary city filtering to prevent Caribbean clutter.
CARIBBEAN_SOVEREIGN_CODES=frozenset({"ATG","BHS","BRB","DMA","GRD","KNA","LCA","VCT"})

# Explicit editorial exclusions, independent of zoom, language, mode
# and epicenter. Only labels are suppressed; all original geometry remains.
HIDDEN_AREA_CODES=frozenset({"VGB","AIA","MSR","ATG","VCT","LCA","BRB","CUW","BJN"})
HIDDEN_AREA_NAMES=frozenset({
    "islas virgenes britanicas","british virgin islands","virgin islands british",
    "anguila","anguilla","montserrat","antigua y barbuda","antigua and barbuda",
    "san vicente y las granadinas","saint vincent and the grenadines","st vincent and the grenadines",
    "santa lucia","saint lucia","st lucia","barbados","curazao","curacao",
    "bajo nuevo","bajo nuevo bank","bajo nuevo bank (petrel is.)","petrel islands",
    "base naval de la bahia de guantanamo","base naval de guantanamo",
    "guantanamo bay naval base","guantanamo naval base","us naval base guantanamo bay",
    "islas ultramarinas de estados unidos","islas ultramarinas de los estados unidos",
    "united states minor outlying islands","us minor outlying islands",
    "united states outlying islands","us outlying islands"
})
HIDDEN_CITY_CODES=frozenset({"VG","AI","MS","AG","VC","LC","BB","CW"})
def hidden_area(name,code):
    key=norm(name).replace(".","").replace(",","")
    return (code in HIDDEN_AREA_CODES or code=="UMI" or key in HIDDEN_AREA_NAMES
            or key.startswith("bajo nuevo")
            or ("guantanamo" in key and ("naval" in key or "base" in key))
            or ("outlying islands" in key and ("united states" in key or key.startswith("us ")))
            or ("islas ultramarinas" in key and "estados unidos" in key))

# National capitals only in the seven Central American countries.
CENTRAL_CAPITALS={
    "BZ":"belmopan","GT":"guatemala city","HN":"tegucigalpa",
    "SV":"san salvador","NI":"managua","CR":"san jose","PA":"panama city"
}
CENTRAL_COUNTRY_CODES={"BZ":"BLZ","GT":"GTM","HN":"HND","SV":"SLV","NI":"NIC","CR":"CRI","PA":"PAN"}
CENTRAL_NAMES=frozenset({"belice","belize","guatemala","honduras","el salvador","nicaragua","costa rica","panama"})

def central_capital(row):
    # PPLC is the authoritative GeoNames national-capital classification.
    # Keep the actual database row and coordinates, never a hand-positioned dot.
    return row[4] in CENTRAL_CAPITALS and row[6]=="PPLC"

def island_capital(row):
    return (row[4],norm(row[0])) in {("DO","santo domingo"),("PR","san juan")}

def show_country_area(name,code,anchors,span_km):
    if hidden_area(name,code):
        return False
    if code in CARIBBEAN_SOVEREIGN_CODES or code=="PRI" or norm(name)=="puerto rico":
        return True
    if span_km<=CARIBBEAN_DETAIL_MAX_KM or not anchors:
        return True
    if not all(in_caribbean_label_zone(y,x) for y,x in anchors):
        return True
    return code not in CARIBBEAN_MINOR_CODES and norm(name) not in CARIBBEAN_MINOR_NAMES

def show_editorial_city(row,span_km):
    name,lat,lon,_,code,*_=row
    if code in HIDDEN_CITY_CODES:
        return False
    if code in CENTRAL_CAPITALS:
        return central_capital(row)
    if hidden_area(name,""):
        return False
    # Apply the requested island rules at every zoom and in both languages.
    if code=="DO":
        return norm(name)=="santo domingo"
    if code=="PR":
        return norm(name)=="san juan"
    if code in {"HT","JM"}:
        return False
    if span_km<=CARIBBEAN_DETAIL_MAX_KM:
        return True
    if not in_caribbean_label_zone(lat,lon):
        return True
    return code not in CARIBBEAN_MINOR_CITY_CODES and code!="FR"

def display_rows(rows,lat,lon,span_km):
    def priority(r):
        d=math.hypot(r[1]-lat,((r[2]-lon+180)%360-180)*max(.08,math.cos(math.radians(lat))))
        # National capitals and Taltal (explicit editorial request) retain
        # priority. Near epicenters, nearby requested places outrank extras.
        return (required_city(r),
                r[0]=="Taltal" and r[4]=="CL",
                r[6]=="PPLC" or r[0]=="Santiago",
                r[4]=="CL" and r[0] in MANUAL_CAPITALS,
                r[4]=="CL" and d<4,
                r[4]=="CL" and r[0] in MANUAL,
                r[0] in {"Tacna","Villa Las Estrellas"},
                r[3],-d,r[0])
    ranked=sorted((r for r in rows if show_editorial_city(r,span_km)),key=priority,reverse=True)
    limit=52 if span_km<=1600 else 42 if span_km<=2800 else 30 if span_km<=3500 else 24 if span_km<=6000 else 20
    # Mandatory cities are not discarded by the ordinary country or
    # viewport quota. Keep the old budget for optional labels only.
    selected=[r for r in ranked if required_city(r)]
    per_country={}
    for row in selected:
        per_country[row[4]]=per_country.get(row[4],0)+1
    for row in ranked:
        if required_city(row):
            continue
        if len(selected)>=limit:
            break
        country=row[4]
        cap=(18 if span_km<=3500 else 13 if span_km<=6000 else 10) if country=="CL" else (14 if span_km<=1600 else 9 if span_km<=2800 else 5 if span_km<=6000 else 4)
        if per_country.get(country,0)>=cap:
            continue
        selected.append(row)
        per_country[country]=per_country.get(country,0)+1
        if len(selected)>=limit:
            break
    return selected


# Country typography follows visible territorial size, not sovereignty.
# Small island states and dependencies must not compete with continental
# countries. The Caribbean names below get the compact style in wide views
# even when their visible polygon fraction fluctuates with the viewport.
SMALL_ISLAND_LABELS=frozenset({
    "islas virgenes de los estados unidos","islas virgenes estadounidenses",
    "santa lucia","barbados","dominica","antigua y barbuda","anguila",
    "montserrat","granada","san cristobal y nieves","san vicente y las granadinas",
    "aruba","curazao","islas virgenes britanicas","islas turcas y caicos"
})
def area_font_ratio(name,area,view_area,span_km,anchors=()):
    """Proportional typography without suppressing a country or moving a city."""
    fraction=area/max(view_area,1e-12)
    key=norm(name)
    # Puerto Rico must retain standard country typography at wide scales.
    if key in CENTRAL_NAMES or key in {"puerto rico","republica dominicana","dominican republic"}:
        return .017
    # France in the Caribbean is a small overseas territory; metropolitan
    # France must retain normal country typography.
    caribbean_france=key=="francia" and any(9<=y<=20 and -65<=((x+180)%360-180)<=-59 for y,x in anchors)
    compact=(key in SMALL_ISLAND_LABELS or caribbean_france) and span_km>=1600
    if compact or fraction<.0008:
        return .0085
    if fraction<.0025:
        return .0105
    if fraction<.007:
        return .013
    return .017

def draw_labels(draw,root,w,h,lat,lon,span_km,*,sea_mask=None,epicenter_scale=1.0,countries_only=False,language="es"):
    """Stable city anchors, country-first hierarchy and bounded density.

    City dots always use true coordinates. Essential names try their normal
    alignment first, then smaller text and a short connected offset only if
    necessary. Optional names never move and may be omitted.
    """
    from android_territory import focus_label,area_label_candidates,country_label_guard,area_english_name,territory,country_center_near,compact_country_label
    if language not in ("es","en"):
        raise ValueError("Idioma del mapa no admitido")
    english_names=city_english_names(root) if language=="en" and not countries_only else {}
    ls,os=spans(lat,w,h,span_km)
    rows=[] if countries_only else display_rows(visible_rows(root,lat,lon,w,h,span_km),lat,lon,span_km)
    # Keep the exact epicenter center unobscured. A nearby city dot can
    # appear over the red disk at its own true location, notably Taltal.
    core=max(4,w*.019*epicenter_scale)
    exact_center=max(3,w*.0035)
    outer=max(30,int(w*.055))*epicenter_scale
    center=(w/2,h/2)
    occupied=[(0,h-w*.014,w,h)]
    if not countries_only and sea_mask is None and (Path(root)/"editorial_v1"/"coast_r00_c00.png").is_file():
        from offline_reference_palette import editorial_ocean_mask
        sea_mask=editorial_ocean_mask(root,lat,lon,(w,h),span_km)
    if sea_mask is not None:
        assert sea_mask.mode=="L" and sea_mask.size==(w,h)
    all_water=sea_mask is not None and sea_mask.getextrema()==(255,255)
    def land_at(x,y):
        return sea_mask is None or sea_mask.getpixel((max(0,min(w-1,round(x))),max(0,min(h-1,round(y)))))<128
    def intersects(a,b):
        return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]
    def fits(b):
        return b[0]>=3 and b[1]>=3 and b[2]<=w-3 and b[3]<=h-3 and not any(intersects(b,q) for q in occupied)
    def circle_hits(b,r):
        dx=max(b[0]-center[0],0,center[0]-b[2])
        dy=max(b[1]-center[1],0,center[1]-b[3])
        return math.hypot(dx,dy)<r
    # Render essential cities BEFORE area names: the country/region block
    # must adapt to real city positions, not erase them.
    rendered=[]
    country_font_sizes={}
    # Primary labels reserve their original rectangles first. Their final
    # font is painted after the country pass so no city can outrank its country.
    pending_city_text=[]
    country_pass_done=False
    guard=country_label_guard(root,w,h,lat,lon,span_km)

    def city_size_limit(row,x,y,size):
        code=CENTRAL_COUNTRY_CODES.get(row[4])
        if row[4]=="DO": code="DOM"
        if row[4]=="PR": code="PRI"
        if not code and any(v<=size for v in country_font_sizes.values()):
            code=guard.code_at(x,y)
        country_size=country_font_sizes.get(code)
        return min(size,max(4,country_size-max(1,round(w*.0014)))) if country_size else size

    def paint_city_text(row,x,y,at_center,placed,name,fill,stroke):
        font,tb,tx,ty,b,leader=placed
        size=city_size_limit(row,x,y,font.size)
        if size<font.size:
            oldw,oldh=tb[2]-tb[0],tb[3]-tb[1]
            font=_font(size)
            tb=draw.textbbox((0,0),name,font=font,stroke_width=stroke)
            tw,th=tb[2]-tb[0],tb[3]-tb[1]
            tx,ty=tx+(oldw-tw)/2,ty+(oldh-th)/2
            b=(tx-2,ty-2,tx+tw+2,ty+th+2)
        if leader and not at_center:
            end=(max(b[0],min(x,b[2])),max(b[1],min(y,b[3])))
            dx,dy=end[0]-x,end[1]-y
            denom=dx*dx+dy*dy
            u=max(0,min(1,((center[0]-x)*dx+(center[1]-y)*dy)/max(denom,1e-9)))
            if math.hypot(x+u*dx-center[0],y+u*dy-center[1])>exact_center:
                draw.line((x,y,*end),fill=(255,242,207,255),width=max(1,stroke))
        draw.text((tx-tb[0],ty-tb[1]),name,font=font,fill=fill,
                  stroke_width=stroke,stroke_fill=(12,19,24,255))

    def collect(candidates):
        result=[]
        for row in candidates:
            x=(.5+((row[2]-lon+180)%360-180)/os)*w
            y=(.5-(row[1]-lat)/ls)*h
            r=max(2,round(w*(.0022 if row[-1]>=4 else .0018)))
            dot=(x-r-1,y-r-1,x+r+1,y+r+1)
            if not (r+1<=x<=w-r-1 and r+1<=y<=h-r-1) or (all_water and not island_capital(row)):
                continue
            priority=essential_label(row,lat,lon)
            if not land_at(x,y) and sea_mask is not None and not priority:
                patch=sea_mask.crop((max(0,int(x)-4),max(0,int(y)-4),min(w,int(x)+5),min(h,int(y)+5)))
                if patch.getextrema()[0]>=128:
                    continue
            at_center=circle_hits(dot,exact_center)
            if at_center and not priority:
                continue
            if not fits(dot) and not priority:
                continue
            result.append((row,x,y,r,dot,at_center))
            occupied.append(dot)
        return result

    def render_points(points,priority):
        for row,x,y,r,dot,at_center in points:
            original,clat,clon,pop,country,admin,feature,rank=row
            name=original if island_capital(row) else english_names.get((country,original,clat,clon),original)
            fill=(255,242,207,255) if rank>=4 else (255,255,255,255)
            stroke=max(1,round(w/1150))
            normal=max(12,round(w*(.011 if rank>=4 or feature=="PPLC" else .010)))
            sizes=(normal,max(11,round(w*.0095)),max(10,round(w*.008))) if priority else (normal,)
            if island_capital(row) or central_capital(row):
                sizes=(*sizes,max(9,round(w*.0065)))
            if country_pass_done:
                sizes=tuple(city_size_limit(row,x,y,size) for size in sizes)
            gap=max(4,round(w*.003))
            placed=None
            # First try exactly the same centered-above placement for all
            # sizes. This position does not depend on the icon diameter.
            for size in dict.fromkeys(sizes):
                font=_font(size)
                tb=draw.textbbox((0,0),name,font=font,stroke_width=stroke)
                tw,th=tb[2]-tb[0],tb[3]-tb[1]
                tx,ty=x-tw/2,y-r-gap-th
                b=(tx-2,ty-2,tx+tw+2,ty+th+2)
                if fits(b) and not circle_hits(b,exact_center if priority else core):
                    placed=(font,tb,tx,ty,b,False)
                    break
            # Only essential names may use a short leader as a last resort.
            # The city dot never moves and the exact epicenter stays clear.
            if placed is None and priority:
                for size in dict.fromkeys(sizes[1:]+sizes[:1]):
                    font=_font(size)
                    tb=draw.textbbox((0,0),name,font=font,stroke_width=stroke)
                    tw,th=tb[2]-tb[0],tb[3]-tb[1]
                    extras=(0,round(w*.008),round(w*.018),round(w*.032),round(w*.05))
                    if island_capital(row) or central_capital(row):
                        extras=(*extras,round(w*.065),round(w*.085))
                    for extra in extras:
                        distance=r+gap+extra
                        options=((x+distance,y-th/2),(x-distance-tw,y-th/2),
                                 (x-tw/2,y+distance),(x-tw/2,y-distance-th),
                                 (x+distance,y-distance-th),(x-distance-tw,y-distance-th),
                                 (x+distance,y+distance),(x-distance-tw,y+distance))
                        for tx,ty in options:
                            b=(tx-2,ty-2,tx+tw+2,ty+th+2)
                            if fits(b) and not circle_hits(b,exact_center):
                                placed=(font,tb,tx,ty,b,True)
                                break
                        if placed: break
                    if placed: break
            if placed is not None or priority:
                # If a city's exact point coincides with the epicenter, the
                # epicenter itself serves as the point; never paint over it.
                if not at_center:
                    draw.ellipse((x-r,y-r,x+r,y+r),fill=fill,
                                 outline=(12,19,24,255),width=max(1,stroke))
            if placed:
                if country_pass_done:
                    paint_city_text(row,x,y,at_center,placed,name,fill,stroke)
                else:
                    pending_city_text.append((row,x,y,at_center,placed,name,fill,stroke))
                occupied.append(placed[4])
                rendered.append(name)

    primary=[r for r in rows if essential_label(r,lat,lon)]
    secondary=[r for r in rows if not essential_label(r,lat,lon)]
    # Reserve the two named capitals before other cities, countries or
    # maritime labels, rather than merely keeping them in the city query.
    def deferred_capital(r):
        return central_capital(r) or (r[4]=="DO" and island_capital(r))
    deferred=collect([r for r in primary if deferred_capital(r)])
    # Only reserve their dots until the country names have been laid out.
    priority_islands=[r for r in primary if island_capital(r) and not deferred_capital(r)]
    render_points(collect(priority_islands),True)
    render_points(collect([r for r in primary if not island_capital(r) and not deferred_capital(r)]),True)
    # All text layers share the exact same reservations. Marine names
    # choose a free position in their own polygon before country names.
    if not countries_only and (Path(root)/"marine").exists():
        from marine_labels import render_marine_labels
        marine_options={"reserved":occupied,"epicenter_scale":epicenter_scale}
        if language=="en":
            marine_options["language"]="en"
        render_marine_labels(draw,root,lat,lon,(w,h),span_km,**marine_options)
    actual_country,actual_region,actual_code=territory(root,lat,lon)
    # Dominican Republic uses its own northeast coastal layout below, even
    # when the epicenter is in the sea or on the island.
    if actual_code in {"DOM","PRI"} or (actual_code=="CRI" and span_km>=6000) or hidden_area(actual_country,actual_code):
        focus_country,focus_region,focus_box=actual_country,actual_region,None
    else:
        focus_country,focus_region,focus_box=focus_label(draw,root,w,h,lat,lon,epicenter_scale,_font,
                                                         avoid=occupied,span_km=span_km,guard=guard,language=language,
                                                         on_size=lambda size:country_font_sizes.__setitem__(actual_code,size))
    if focus_box is not None:
        occupied.append(focus_box)
    protected=[]
    def place_area(name,anchors,regional=False,ratio=None,code=None):
        # The anchor of every country/region label is inside its actual
        # visible polygon. Alternative anchors are allowed ONLY for areas,
        # never for city names or city dots.
        ratio=(.0125 if regional else .017) if ratio is None else ratio
        initial=max(10,round(w*ratio))
        minimum=min(initial,max(9,round(w*(.007 if ratio<=.0105 else .008 if regional else .009))))
        for size in dict.fromkeys((initial,round(initial*.83),round(initial*.68),minimum)):
            font=_font(size)
            stroke=max(1,round(w/1150))
            tb=draw.textbbox((0,0),name,font=font,stroke_width=stroke)
            tw,th=tb[2]-tb[0],tb[3]-tb[1]
            for clat,clon in anchors:
                x=(.5+(clon-lon)/os)*w
                y=(.5-(clat-lat)/ls)*h
                tx,ty=x-tw/2,y-th/2
                b=(tx-3,ty-3,tx+tw+3,ty+th+3)
                if not fits(b) or circle_hits(b,core) or any(intersects(b,p) for p in protected):
                    continue
                if code is not None and not guard(code,b):
                    continue
                draw.text((tx-tb[0],ty-tb[1]),name,font=font,
                          fill=(241,228,193,255) if regional else (255,246,225,255),
                          stroke_width=stroke,stroke_fill=(12,19,24,255))
                occupied.append(b)
                if not regional and code is not None:
                    country_font_sizes[code]=size
                return True
        return False
    def recover_country(name,code,anchors,ratio,*,northeast=False):
        """Mandatory country fallback: never confuse the country with a
        neighbor, never hide its name merely because a large icon covers
        its territory. Only the exact epicenter point stays inviolable.
        Keep existing city and marine rectangles, try smaller lettering
        and nearby coast positions. No country point or border is moved."""
        initial=max(10,round(w*ratio))
        minimum=max(9,round(w*.0055))
        stroke=max(1,round(w/1150))
        # Limit displacement relative to real country geometry, as for
        # the normal focus label. Clamp text at clipped viewport edges.
        coast_gap=max(10,w*.022)
        pixels=[((.5+(clon-lon)/os)*w,(.5-(clat-lat)/ls)*h)
                for clat,clon in anchors]
        # Distinct candidates only: nearby sample points can be identical
        # at overview scales. Keep a representative and geographic extremes.
        unique={}
        for x,y in pixels:
            unique.setdefault((round(x/3),round(y/3)),(x,y))
        pixels=list(unique.values())
        # The main red disk may underlie the label, exactly as for
        # essential city names. Never obscure its exact center.
        # For the Dominican Republic, place the name northeast of its own
        # visible land, rather than extending west under Haiti/Jamaica.
        if northeast and pixels:
            refx,refy=pixels[0]
            top=min(y for x,y in pixels)
            east=max(x for x,y in pixels)
            for size in dict.fromkeys((initial,round(initial*.83),round(initial*.68),
                                       max(minimum,round(initial*.5)),minimum)):
                font=_font(max(minimum,size))
                tb=draw.textbbox((0,0),name,font=font,stroke_width=stroke)
                tw,th=tb[2]-tb[0],tb[3]-tb[1]
                best=None
                # Northeast search is limited to the nearest real north/
                # east anchors rather than thousands of repeated candidates.
                northeast_pixels=sorted(pixels,key=lambda p:(p[1]-p[0]))[:8]
                for x,y in northeast_pixels:
                    for dx in (0,tw*.2,tw*.4,w*.015):
                        for dy in (th*.6,th,w*.012,w*.022):
                            tx=x+dx-tw/2
                            ty=y-dy-th/2
                            b=(tx-3,ty-3,tx+tw+3,ty+th+3)
                            if tx+tw/2<refx or ty+th/2>=refy:
                                continue
                            if not fits(b) or circle_hits(b,exact_center) or not guard(code,b):
                                continue
                            # Same strict center rule as every other country.
                            mx,my=tx+tw/2,ty+th/2
                            near,dist=country_center_near(guard,code,b,w)
                            if not near:
                                continue
                            own,foreign=guard.proximity(code,b,coast_gap)
                            if own>coast_gap or (own>0 and foreign+1<own):
                                continue
                            score=(circle_hits(b,outer),dist,abs(mx-east)+abs(my-top))
                            if best is None or score<best[0]:
                                best=(score,tx,ty,b)
                if best:
                    _,tx,ty,b=best
                    draw.text((tx-tb[0],ty-tb[1]),name,font=font,
                              fill=(255,246,225,255),stroke_width=stroke,
                              stroke_fill=(12,19,24,255))
                    occupied.append(b)
                    country_font_sizes[code]=font.size
                    return True
        # General fallback uses compact labels and coast-adjacent anchors.
        for size in dict.fromkeys((initial,round(initial*.83),round(initial*.68),
                                  max(minimum,round(initial*.5)),minimum)):
            font=_font(max(minimum,size))
            tb=draw.textbbox((0,0),name,font=font,stroke_width=stroke)
            tw,th=tb[2]-tb[0],tb[3]-tb[1]
            # Try the actual country anchors first, then local offsets.
            # Search both water and land, but reject foreign territory.
            # No long-range ocean search; the center must stay close to
            # actual territory. Search more sizes instead of farther away.
            for step in (0,w*.006,w*.012,w*.018,w*.026):
                best=None
                for x,y in pixels:
                    offsets=((0,0),) if step==0 else (
                        (step*math.cos(k*math.pi/8),step*math.sin(k*math.pi/8))
                        for k in range(16))
                    for dx,dy in offsets:
                        tx=max(6,min(w-tw-6,x+dx-tw/2))
                        ty=max(6,min(h-th-6,y+dy-th/2))
                        b=(tx-3,ty-3,tx+tw+3,ty+th+3)
                        if not fits(b) or circle_hits(b,exact_center):
                            continue
                        if not guard(code,b):
                            continue
                        near,dist=country_center_near(guard,code,b,w)
                        if not near:
                            continue
                        own,foreign=guard.proximity(code,b,coast_gap)
                        if own>coast_gap or (own>0 and foreign+1<own):
                            continue
                        score=(dist>0,circle_hits(b,core),dist,abs(dx)+abs(dy))
                        if best is None or score<best[0]:
                            best=(score,tx,ty,b)
                        if score[:3]==(False,False,0):
                            break
                    if best and best[0][:3]==(False,False,0):
                        break
                if best:
                    _,tx,ty,b=best
                    draw.text((tx-tb[0],ty-tb[1]),name,font=font,
                              fill=(255,246,225,255),stroke_width=stroke,
                              stroke_fill=(12,19,24,255))
                    occupied.append(b)
                    country_font_sizes[code]=font.size
                    return True
        b=compact_country_label(draw,code,name,w,h,guard,_font,pixels,occupied,
                                initial=max(12,round(w*.008)),
                                on_size=lambda size:country_font_sizes.__setitem__(code,size))
        if b:
            occupied.append(b)
            return True
        return False

    # Keep all visible sovereign country names. Preserve the normal layout
    # where it works; retry omissions before the optional region/city pass.
    areas=area_label_candidates(root,lat,lon,ls,os,0)
    central={"GTM","HND","SLV","NIC","CRI","PAN","BLZ"}
    pending=[]
    for area,name,code,anchors in sorted(areas,key=lambda q:(q[2]!=actual_code,q[2] not in {"DOM","PRI"},q[2] not in central,-area_font_ratio(q[1],q[0],ls*os,span_km,q[3]),-q[0],q[2])):
        if hidden_area(name,code):
            continue
        is_focus=bool(focus_country and norm(name)==norm(focus_country))
        if is_focus and focus_box is not None:
            continue
        if not countries_only and not is_focus and not show_country_area(name,code,anchors,span_km):
            continue
        ratio=area_font_ratio(name,area,ls*os,span_km,anchors)
        label=area_english_name(root,0,code,name) if language=="en" else name
        if code=="CRI" and span_km>=6000:
            # Prefer northwest of a mainland epicenter. The candidate
            # anchors are from the largest visible polygon, not Cocos.
            pixels=[((.5+(x-lon)/os)*w,(.5-(y-lat)/ls)*h) for y,x in anchors]
            if any(math.hypot(x-w/2,y-h/2)<=w*.12 for x,y in pixels):
                b=compact_country_label(draw,code,label.upper(),w,h,guard,_font,pixels,occupied,
                                        initial=max(12,round(w*.017)),northwest=True,
                                        on_size=lambda size:country_font_sizes.__setitem__(code,size))
                if not b:
                    b=compact_country_label(draw,code,label.upper(),w,h,guard,_font,pixels,occupied,
                                            initial=max(12,round(w*.017)),
                                            on_size=lambda size:country_font_sizes.__setitem__(code,size))
                if b:
                    occupied.append(b)
                    continue
        if code=="DOM":
            if recover_country(label.upper(),code,anchors,ratio,northeast=True):
                continue
        if is_focus and focus_box is None and code not in {"DOM","PRI"}:
            if recover_country(label.upper(),code,anchors,ratio):
                continue
        if code=="PRI":
            # One bounded coastal search, not two identical searches.
            if recover_country(label.upper(),code,anchors,.017):
                continue
        if not place_area(label.upper(),anchors,ratio=ratio,code=code):
            pending.append((area,label,code,anchors,ratio,is_focus))
    # Smaller / focused countries have the least available space.
    for area,name,code,anchors,ratio,is_focus in sorted(pending,key=lambda q:(not q[5],q[0],q[2])):
        recover_country(name.upper(),code,anchors,ratio)
    if countries_only:
        return rendered
    country_pass_done=True
    for args in pending_city_text:
        paint_city_text(*args)
    render_points(deferred,True)
    # State names in the US; three requested Mexican states; selected
    # Russian Far East divisions. Separate budget, not at the expense of
    # the explicitly requested city dots and names.
    regions=area_label_candidates(root,lat,lon,ls,os,1)
    budget=14 if span_km<=1600 else 12 if span_km<=3500 else 10
    count=0
    for area,name,code,anchors in regions:
        if focus_region and norm(name)==norm(focus_region):
            continue
        if count>=budget and code!="MEX":
            continue
        label=area_english_name(root,1,code,name) if language=="en" else name
        if place_area(label,anchors,True,code=code):
            count+=1
    render_points(collect(secondary),False)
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
