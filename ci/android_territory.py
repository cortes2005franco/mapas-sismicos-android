"""Exact offline epicenter jurisdiction from Natural Earth polygons.

Country and admin-1 names are not inferred from the nearest city.
The real polygon is queried in EPSG:4326; no coordinate is relocated.
Natural Earth uses its default de facto boundary representation.
"""
from pathlib import Path
from functools import lru_cache
import sqlite3

FILE="epicenter_territory_v1.sqlite3"
SCHEMA="natural_earth_admin0_admin1_full_polygon_v3_bilingual"
ADMIN_URL="https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_1_states_provinces.zip"
COUNTRY_URL="https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_0_countries.zip"

def _path(root):
    return Path(root)/"admin1"/FILE

def ready(root):
    path=_path(root)
    try:
        with sqlite3.connect("file:"+str(path)+"?mode=ro",uri=True) as con:
            return con.execute("SELECT value FROM meta WHERE key='schema'").fetchone()==(SCHEMA,)
    except sqlite3.Error:
        return False

def _names(fields, level):
    a={str(k).lower():v for k,v in fields.items()}
    def get(*keys):
        for k in keys:
            v=a.get(k)
            if v is not None and str(v).strip() not in ("","-99","None"):
                return str(v).strip()
        return ""
    code=get("adm0_a3","gu_a3","sov_a3")
    if level==0:
        return code,("Rusia" if code=="RUS" else get("name_es","name","admin","name_long"))
    name=get("name_es","name","name_en","gn_name")
    if get("iso_3166_2")=="RU-KAM" or (code=="RUS" and "kamchat" in name.casefold()):
        name="Krai de Kamchatka"
    return code,name

def _english_name(fields,level,code,spanish):
    a={str(k).lower():v for k,v in fields.items()}
    for key in ("name_en","name","name_long","admin","gn_name"):
        v=a.get(key)
        if v is not None and str(v).strip() not in ("","-99","None"):
            english=str(v).strip()
            break
    else:
        english=spanish
    if level==0:
        return {"USA":"United States","RUS":"Russia"}.get(code,english)
    known={"Nuevo México":"New Mexico","Nueva York":"New York",
           "Carolina del Norte":"North Carolina","Carolina del Sur":"South Carolina",
           "Dakota del Norte":"North Dakota","Dakota del Sur":"South Dakota",
           "Virginia Occidental":"West Virginia","Hawái":"Hawaii","Oregón":"Oregon",
           "Krai de Kamchatka":"Kamchatka Krai","Magadán":"Magadan",
           "Chukotka":"Chukotka","República de Sajá":"Sakha Republic",
           "Krai de Jabárovsk":"Khabarovsk Krai","Krai de Primorie":"Primorsky Krai",
           "Sajalín":"Sakhalin","Amur":"Amur"}
    return known.get(_region_display(code,spanish),english)

@lru_cache(maxsize=4)
def _area_english_names(path,stamp):
    with sqlite3.connect("file:"+path+"?mode=ro",uri=True) as con:
        try:
            return {(level,code,name):english for level,code,name,english in
                    con.execute("SELECT level,code,name,english FROM area_english")}
        except sqlite3.Error:
            return {}

def area_english_name(root,level,code,name):
    path=_path(root)
    if not path.is_file():
        return name
    return _area_english_names(str(path),path.stat().st_mtime_ns).get((level,code,name),name)

def _polygons(g):
    if g.geom_type=="Polygon":
        if not g.is_empty and g.area>0:
            yield g
    elif hasattr(g,"geoms"):
        for child in g.geoms:
            yield from _polygons(child)

def _insert(con,reader,level):
    from shapely.geometry import shape
    from shapely import wkb
    count=0
    for sr in reader.iterShapeRecords():
        fields=sr.record.as_dict()
        code,name=_names(fields,level)
        if not name or not code:
            continue
        english=_english_name(fields,level,code,name)
        con.execute("INSERT OR REPLACE INTO area_english VALUES (?,?,?,?)",(level,code,name,english))
        if level==1:
            label=_region_display(code,name)
            if label:
                con.execute("INSERT OR REPLACE INTO area_english VALUES (?,?,?,?)",(level,code,label,english))
        try:
            g=shape(sr.shape.__geo_interface__)
            if not g.is_valid:
                try:
                    from shapely.validation import make_valid
                    g=make_valid(g)
                except ImportError:
                    g=g.buffer(0)
        except (ValueError,TypeError):
            continue
        for poly in _polygons(g):
            x0,y0,x1,y1=poly.bounds
            con.execute("INSERT INTO areas(level,code,name,minx,miny,maxx,maxy,area,wkb) VALUES(?,?,?,?,?,?,?,?,?)",
                        (level,code,name,x0,y0,x1,y1,poly.area,wkb.dumps(poly)))
            count+=1
    return count

def _init(con):
    con.execute("CREATE TABLE areas(level INTEGER,code TEXT,name TEXT,minx REAL,miny REAL,maxx REAL,maxy REAL,area REAL,wkb BLOB)")
    con.execute("CREATE INDEX bounds_lat ON areas(level,miny,maxy)")
    con.execute("CREATE TABLE area_english(level INTEGER,code TEXT,name TEXT,english TEXT NOT NULL,PRIMARY KEY(level,code,name))")
    con.execute("CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT)")
    con.execute("INSERT INTO meta VALUES('schema',?)",(SCHEMA,))

def prepare(root):
    import io
    from urllib.request import Request,urlopen
    from zipfile import ZipFile
    from time import sleep
    import shapefile
    root=Path(root)
    db=_path(root)
    db.parent.mkdir(exist_ok=True)
    db.unlink(missing_ok=True)
    def load_full(con,url,level):
        # The existing small-scale map layers are NOT suitable for exact
        # jurisdiction. Always use the complete Natural Earth 1:10m layers.
        for attempt in range(3):
            try:
                with urlopen(Request(url,headers={"User-Agent":"MapasSismicos/0.4"}),timeout=120) as response:
                    raw=response.read()
                break
            except OSError:
                if attempt==2: raise
                sleep(2**attempt)
        with ZipFile(io.BytesIO(raw)) as z:
            stem=next(n[:-4] for n in z.namelist() if n.endswith(".shp"))
            with shapefile.Reader(shp=io.BytesIO(z.read(stem+".shp")),
                                  shx=io.BytesIO(z.read(stem+".shx")),
                                  dbf=io.BytesIO(z.read(stem+".dbf")),encoding="utf-8") as reader:
                print("Natural Earth capa completa",level,len(reader),flush=True)
                count=_insert(con,reader,level)
                if level==1:
                    # Count source divisions, not merely multipart polygon pieces.
                    assert len(reader)>4000,len(reader)
                return count
    with sqlite3.connect(db) as con:
        _init(con)
        n0=load_full(con,COUNTRY_URL,0)
        n1=load_full(con,ADMIN_URL,1)
        assert n0>200 and n1>4000,(n0,n1)
        assert con.execute("SELECT count(DISTINCT code) FROM areas WHERE level=1").fetchone()[0]>100
    assert ready(root)
    # Build-time gate: real epicenters on multiple continents, ocean and Kamchatka.
    for lat,lon,code in ((53.719,158.079,"RUS"),(-27.36,-70.33,"CHL"),
                         (35.68,139.69,"JPN"),(34.05,-118.24,"USA"),
                         (-33.9,151.2,"AUS")):
        country,region,actual=territory(root,lat,lon)
        assert actual==code and country and region,(lat,lon,country,region,actual)
    assert territory(root,53.719,158.079)[:2]==("Rusia","Krai de Kamchatka")
    assert territory(root,0,-140)==("","","")
    print("Epicentro: polígonos reales",n0,n1,"; Rusia/Kamchatka y regresiones mundiales aprobadas",flush=True)
    return db

def _matches(con,lat,lon,level,code=None):
    from shapely.geometry import Point
    from shapely import wkb
    # For +/-180, query both representations of the same meridian.
    xs=(lon,-lon) if abs(lon)==180 else (lon,)
    for x in xs:
        point=Point(x,lat)
        sql="SELECT code,name,wkb FROM areas WHERE level=? AND minx<=? AND maxx>=? AND miny<=? AND maxy>=?"
        args=[level,x,x,lat,lat]
        if code:
            sql+=" AND code=?"
            args.append(code)
        sql+=" ORDER BY area,code,name"
        for c,n,raw in con.execute(sql,args):
            if wkb.loads(raw).covers(point):
                yield c,n

@lru_cache(maxsize=32)
def _territory(path,stamp,lat,lon):
    with sqlite3.connect("file:"+path+"?mode=ro",uri=True) as con:
        hit=next(_matches(con,lat,lon,0),None)
        if hit is None:
            return "","",""
        code,country=hit
        region=next(_matches(con,lat,lon,1,code),None)
        return country,region[1] if region else "",code

def territory(root,lat,lon):
    if not (-90<=lat<=90 and -180<=lon<=180):
        raise ValueError("Coordenadas fuera de rango")
    path=_path(root)
    if not path.is_file():
        return "","",""
    return _territory(str(path),path.stat().st_mtime_ns,float(lat),float(lon))

def country_label_guard(root,w,h,lat,lon,span_km):
    """Check the entire text rectangle against real admin-0 land polygons.

    Country labels may extend into nearby water but never onto a different
    country's land. Work in the same equirectangular viewport as the engine,
    including antimeridian wrapping. Load geometry only for intersecting
    bounding boxes, and reuse it during this render.
    """
    from android_editorial_labels import spans
    from shapely.geometry import box,Point
    from shapely import wkb
    from contextlib import closing
    ls,os=spans(lat,w,h,span_km)
    path=_path(root)
    if not path.is_file():
        # Isolated renderer fixtures and the legacy no-atlas path.
        def no_atlas(code,bounds):
            return True
        no_atlas.proximity=lambda code,bounds,limit:(0,float("inf"))
        no_atlas.code_at=lambda x,y:None
        return no_atlas
    west,east=lon-os/2,lon+os/2
    south,north=max(-90,lat-ls/2),min(90,lat+ls/2)
    metadata=[]
    with closing(sqlite3.connect("file:"+str(path)+"?mode=ro",uri=True)) as con:
        for shift in (-360,0,360):
            rows=con.execute("SELECT rowid,code,minx,miny,maxx,maxy FROM areas "
                             "WHERE level=0 AND minx<=? AND maxx>=? AND miny<=? AND maxy>=?",
                             (east-shift,west-shift,north,south))
            metadata.extend((rid,code,x0+shift,y0,x1+shift,y1,shift)
                            for rid,code,x0,y0,x1,y1 in rows)
    cache={}
    prepared={}
    projected={}
    # Index projected bounding boxes into coarse cells. All final checks
    # still use the exact original polygons; no geographic simplification.
    from math import floor
    from shapely.prepared import prep
    px=w/os
    py=h/ls
    cell=max(32,w/16)
    buckets={}
    screen=[]
    def cells(left,top,right,bottom):
        for iy in range(max(-2,floor(top/cell)),min(floor(h/cell)+2,floor(bottom/cell))+1):
            for ix in range(max(-2,floor(left/cell)),min(floor(w/cell)+2,floor(right/cell))+1):
                yield ix,iy
    for i,(rid,code,a,b,c,d,shift) in enumerate(metadata):
        left,right=(a-west)*px,(c-west)*px
        top,bottom=(lat+ls/2-d)*py,(lat+ls/2-b)*py
        screen.append((left,top,right,bottom))
        for key in cells(left,top,right,bottom):
            buckets.setdefault(key,[]).append(i)
    def nearby(bounds,margin=0):
        x0,y0,x1,y1=bounds
        ids=set()
        for key in cells(x0-margin,y0-margin,x1+margin,y1+margin):
            ids.update(buckets.get(key,()))
        return ids
    def geometry(rid):
        if rid not in cache:
            with closing(sqlite3.connect("file:"+str(path)+"?mode=ro",uri=True)) as con:
                raw=con.execute("SELECT wkb FROM areas WHERE rowid=?",(rid,)).fetchone()[0]
            cache[rid]=wkb.loads(raw)
        return cache[rid]
    @lru_cache(maxsize=4096)
    def safe(code,bounds):
        x0,y0,x1,y1=bounds
        left=west+x0/w*os
        right=west+x1/w*os
        bottom=lat+(.5-y1/h)*ls
        top=lat+(.5-y0/h)*ls
        if bottom< -90 or top>90:
            return False
        rects={}
        for i in nearby(bounds):
            rid,other,a,b,c,d,shift=metadata[i]
            if other==code or c<=left or a>=right or d<=bottom or b>=top:
                continue
            if shift not in rects:
                rects[shift]=box(left-shift,bottom,right-shift,top)
            # Use exact polygon intersection, not a sample of the center.
            # Reject boundary contact too, to leave a clean border margin.
            if rid not in prepared:
                prepared[rid]=prep(geometry(rid))
            if prepared[rid].intersects(rects[shift]):
                return False
        return True
    @lru_cache(maxsize=4096)
    def proximity(code,bounds,limit):
        """Distance in actual map pixels to the own and nearest foreign
        land. A water label must be close to its own coast, not just in an
        arbitrary empty ocean rectangle."""
        from shapely.affinity import affine_transform
        x0,y0,x1,y1=bounds
        own=foreign=float("inf")
        rect=box(*bounds)
        for i in nearby(bounds,limit):
            rid,other,a,b,c,d,shift=metadata[i]
            # Cheap projected bounding box rejection before reading WKB.
            left,top,right,bottom=screen[i]
            lower=((max(left-x1,x0-right,0))**2+(max(top-y1,y0-bottom,0))**2)**.5
            if lower>min(limit,own if other==code else foreign):
                continue
            key=(rid,shift)
            if key not in projected:
                projected[key]=affine_transform(geometry(rid),
                    [px,0,0,-py,(shift-west)*px,(lat+ls/2)*py])
            distance=projected[key].distance(rect)
            if other==code:
                own=min(own,distance)
            else:
                foreign=min(foreign,distance)
        return own,foreign
    def code_at(x,y):
        lon_here=west+x/w*os
        lat_here=lat+(.5-y/h)*ls
        for i in nearby((x,y,x,y)):
            rid,code,a,b,c,d,shift=metadata[i]
            if a<=lon_here<=c and b<=lat_here<=d:
                if rid not in prepared:
                    prepared[rid]=prep(geometry(rid))
                if prepared[rid].covers(Point(lon_here-shift,lat_here)):
                    return code
        return None
    safe.proximity=proximity
    safe.code_at=code_at
    return safe

def country_center_near(guard,code,bounds,w):
    """Validate the label CENTER, not only an edge near a distant coast."""
    x0,y0,x1,y1=bounds
    x,y=(x0+x1)/2,(y0+y1)/2
    limit=max(10,w*.016)
    own,foreign=guard.proximity(code,(x-.5,y-.5,x+.5,y+.5),limit)
    return own<=limit and (own==0 or own<=foreign+1),own


def compact_country_label(draw,code,line,w,h,guard,font_factory,anchors,avoid,*,initial=16,northwest=False,on_size=None):
    """Last resort for tiny territory / large rings. Center stays local.
    Prefer own land and exact coast; if neighboring coast is closer, use
    a short leader to a genuine own anchor. Never cover foreign land or
    the exact epicenter, and never place a label out in the distant ocean.
    """
    import math
    cx,cy=w/2,h/2
    exact=max(3,w*.0035)
    limit=max(10,w*.016)
    gap=max(2,round(w*.0015))
    # Keep the local search bounded even in highly fragmented archipelagos.
    points=list(dict.fromkeys((round(x),round(y)) for x,y in anchors))[:26]
    offsets=sorted(((dx,dy) for dx in range(-round(limit),round(limit)+1,gap)
                             for dy in range(-round(limit),round(limit)+1,gap)
                             if dx*dx+dy*dy<=limit*limit),key=lambda p:p[0]*p[0]+p[1]*p[1])
    # Candidate centers are independent of font size; reuse the expensive
    # exact geography result across all compact sizes.
    candidates=[]
    seen=set()
    for x,y in points:
        for dx,dy in offsets:
            mx,my=x+dx,y+dy
            if (mx,my) in seen or not (3<=mx<=w-3 and 3<=my<=h-3):
                continue
            seen.add((mx,my))
            if math.hypot(mx-cx,my-cy)<=exact:
                continue
            if northwest and not (mx<cx and my<cy):
                continue
            candidates.append((mx,my,x,y))
    candidates.sort(key=lambda p:(p[0]-p[2])**2+(p[1]-p[3])**2)
    minimum=max(9,round(w*.0042))
    # Try full strict placements first. A leader is used only when an
    # exceptionally tiny polygon cannot have an unambiguous centered name.
    for leader in (False,True):
        # At overview scales a tiny polygon can be entirely inside the
        # exact epicenter exclusion disk. In that exceptional case no
        # leader can safely reach it. Try two additional compact sizes,
        # only after the normal legible sizes have failed, rather than
        # moving the label away or crossing a foreign boundary.
        sizes=(max(minimum,initial),max(minimum,round(initial*.8)),minimum)
        if not leader:
            sizes=(*sizes,max(8,round(w*.0037)),max(7,round(w*.0032)))
        for sz in dict.fromkeys(sizes):
            font=font_factory(sz)
            stroke=1
            tb=draw.textbbox((0,0),line,font=font,stroke_width=stroke)
            tw,th=tb[2]-tb[0],tb[3]-tb[1]
            for mx,my,x,y in candidates:
                tx,ty=mx-tw/2,my-th/2
                b=(tx-2,ty-2,tx+tw+2,ty+th+2)
                if b[0]<3 or b[1]<3 or b[2]>w-3 or b[3]>h-3:
                    continue
                if math.hypot(max(b[0]-cx,0,cx-b[2]),max(b[1]-cy,0,cy-b[3]))<=exact:
                    continue
                if any(b[0]<q[2] and b[2]>q[0] and b[1]<q[3] and b[3]>q[1] for q in avoid):
                    continue
                if not guard(code,b):
                    continue
                near,dist=country_center_near(guard,code,b,w)
                if dist>limit or (not near and not leader):
                    continue
                if not near:
                    # A short, clear leader identifies the actual territory.
                    end=(max(b[0],min(x,b[2])),max(b[1],min(y,b[3])))
                    dx,dy=end[0]-x,end[1]-y
                    d2=dx*dx+dy*dy
                    u=max(0,min(1,((cx-x)*dx+(cy-y)*dy)/max(d2,1e-9)))
                    if math.hypot(x+u*dx-cx,y+u*dy-cy)<=exact:
                        continue
                    rect=(min(x,end[0])-.5,min(y,end[1])-.5,max(x,end[0])+.5,max(y,end[1])+.5)
                    if not guard(code,rect) or any(rect[0]<q[2] and rect[2]>q[0] and rect[1]<q[3] and rect[3]>q[1] for q in avoid):
                        continue
                    draw.line((x,y,*end),fill=(255,246,225,255),width=1)
                draw.text((tx-tb[0],ty-tb[1]),line,font=font,
                          fill=(255,246,225,255),stroke_width=stroke,stroke_fill=(12,19,24,255))
                if on_size is not None:
                    on_size(sz)
                return b
    return None


def focus_label(draw,root,w,h,lat,lon,scale,font_factory,*,avoid=(),span_km=6000,guard=None,language="es",on_size=None):
    """Country-only focus label, close to its own land and the epicenter.

    Use exact country polygons, shared text reservations, and a short
    search around the icon. No arbitrary far-away ocean fallback.
    """
    import math
    country,region,code=territory(root,lat,lon)
    if not country:
        return "", "", None
    if guard is None:
        guard=country_label_guard(root,w,h,lat,lon,span_km)
    radius=max(30,int(w*.055))*scale
    core=max(6,w*.019*scale)
    stroke=max(1,round(w/800))
    gap=max(4,w*.007)
    max_water_gap=max(10,w*.022)
    cx,cy=w/2,h/2
    line=(area_english_name(root,0,code,country) if language=="en" else country).upper()
    def intersects(a,b):
        return a[0]<b[2] and a[2]>b[0] and a[1]<b[3] and a[3]>b[1]
    for factor in (1,.85,.72,.60):
        sz=max(12,round(w*.018*factor))
        while True:
            font=font_factory(sz)
            tb=draw.textbbox((0,0),line,font=font,stroke_width=stroke)
            tw,th=tb[2]-tb[0],tb[3]-tb[1]
            if tw<=w*.85 or sz<=10:
                break
            sz-=1
        best=None
        # Allow text over the translucent OUTER rings if that is the only
        # geographically sensible placement. Never cover the solid center.
        # Bound the search to the immediate vicinity of the marker.
        for distance in (radius+gap,radius+gap+w*.012,
                         max(core+gap,radius*.75),max(core+gap,radius*.5),core+gap):
            for k in range(16):
                angle=math.pi/2+k*math.pi/8
                dx,dy=math.cos(angle),math.sin(angle)
                # Ray from epicenter to the closest edge of the text box.
                tx=cx+dx*distance+(tw/2 if dx>.15 else -tw/2 if dx<-.15 else 0)-tw/2
                ty=cy+dy*distance+(th/2 if dy>.15 else -th/2 if dy<-.15 else 0)-th/2
                bounds=(tx-3,ty-3,tx+tw+3,ty+th+3)
                if bounds[0]<3 or bounds[1]<3 or bounds[2]>w-3 or bounds[3]>h-3:
                    continue
                if any(intersects(bounds,b) for b in avoid):
                    continue
                edge=math.hypot(max(bounds[0]-cx,0,cx-bounds[2]),
                                max(bounds[1]-cy,0,cy-bounds[3]))
                if edge<=core or not guard(code,bounds):
                    continue
                near,center_distance=country_center_near(guard,code,bounds,w)
                if not near:
                    continue
                own,foreign=guard.proximity(code,bounds,max_water_gap)
                if own>max_water_gap or (own>0 and foreign+1<own):
                    continue
                # Prefer a label center over its own land or very near it.
                score=(center_distance>0,edge<radius,center_distance+edge*.2,k)
                if best is None or score<best[0]:
                    best=(score,tx,ty,bounds)
        if best:
            _,tx,ty,bounds=best
            draw.text((tx-tb[0],ty-tb[1]),line,font=font,
                      fill=(255,255,255,255),stroke_width=stroke,stroke_fill=(10,18,25,255))
            if on_size is not None:
                on_size(font.size)
            return country,region,bounds
    # A large marker may occupy the whole country. Permit compact type
    # over its rings, but never over the exact center. Use real land anchors
    # instead of pushing the name out into the ocean.
    from android_editorial_labels import spans
    ls,os=spans(lat,w,h,span_km)
    anchors=[(cx,cy)]
    for _,_,c,points in area_label_candidates(root,lat,lon,ls,os,0):
        if c==code:
            anchors.extend(((.5+(x-lon)/os)*w,(.5-(y-lat)/ls)*h) for y,x in points)
            break
    bounds=compact_country_label(draw,code,line,w,h,guard,font_factory,anchors,avoid,
                                 initial=max(12,round(w*.010)),on_size=on_size)
    return country,region,bounds


@lru_cache(maxsize=4)
def _visible_countries(path,stamp,lat,lon,ls,os):
    """Pick genuine points inside each visible country, even if its capital
    and original label centroid are outside the frame. Wrap the dateline."""
    from shapely.geometry import box
    from shapely import wkb
    west,east=lon-os/2,lon+os/2
    south,north=max(-90,lat-ls/2),min(90,lat+ls/2)
    if south>=north:
        return ()
    best={}
    with sqlite3.connect("file:"+path+"?mode=ro",uri=True) as con:
        for shift in (-360,0,360):
            window=box(west-shift,south,east-shift,north)
            rows=con.execute("SELECT code,name,wkb FROM areas WHERE level=0 AND miny<=? AND maxy>=? AND minx<=? AND maxx>=?",
                             (north,south,east-shift,west-shift))
            for code,name,raw in rows:
                part=wkb.loads(raw).intersection(window)
                area=part.area
                if area<=0:
                    continue
                old=best.get(code)
                if old is None or area>old[0]:
                    pt=part.representative_point()
                    best[code]=(area,name,pt.y,pt.x+shift,code)
    return tuple(sorted(best.values(),key=lambda row:(-row[0],row[4])))

def visible_countries(root,lat,lon,ls,os):
    path=_path(root)
    if not path.is_file():
        return ()
    return _visible_countries(str(path),path.stat().st_mtime_ns,lat,lon,ls,os)



def _region_display(code,name):
    import unicodedata
    key="".join(c for c in unicodedata.normalize("NFKD",name.casefold()) if not unicodedata.combining(c))
    if code=="USA":
        return {"california":"California","nevada":"Nevada","arizona":"Arizona",
                "new mexico":"Nuevo México","new york":"Nueva York","north carolina":"Carolina del Norte",
                "south carolina":"Carolina del Sur","north dakota":"Dakota del Norte",
                "south dakota":"Dakota del Sur","west virginia":"Virginia Occidental",
                "hawaii":"Hawái","oregon":"Oregón"}.get(key,name)
    if code=="MEX":
        for fragment,label in (("chiapas","Chiapas"),("oaxaca","Oaxaca"),("yucatan","Yucatán")):
            if fragment in key:
                return label
    if code=="RUS":
        for fragments,label in ((("kamchat",),"Krai de Kamchatka"),
              (("magadan",),"Magadán"),(("chukot","chucot"),"Chukotka"),
              (("sakha","yakut","saja"),"República de Sajá"),
              (("khabar","jabar"),"Krai de Jabárovsk"),
              (("primor",),"Krai de Primorie"),(("sakhal","sajal"),"Sajalín"),
              (("amur",),"Amur")):
            if any(s in key for s in fragments):
                return label
    return ""


@lru_cache(maxsize=8)
def _area_label_candidates(path,stamp,lat,lon,ls,os,level):
    from shapely.geometry import box,Point
    from shapely import wkb
    west,east=lon-os/2,lon+os/2
    south,north=max(-90,lat-ls/2),min(90,lat+ls/2)
    if south>=north:
        return ()
    best={}
    with sqlite3.connect("file:"+path+"?mode=ro",uri=True) as con:
        for shift in (-360,0,360):
            window=box(west-shift,south,east-shift,north)
            sql=("SELECT code,name,wkb FROM areas WHERE level=? AND miny<=? AND maxy>=? "
                 "AND minx<=? AND maxx>=?")
            if level==1:
                sql+=" AND code IN ('USA','MEX','RUS')"
            for code,name,raw in con.execute(sql,(level,north,south,east-shift,west-shift)):
                label=_region_display(code,name) if level==1 else name
                if not label:
                    continue
                part=wkb.loads(raw).intersection(window)
                area=part.area
                if area<=0:
                    continue
                k=(code,label) if level==1 else code
                old=best.get(k)
                if old is not None and old[0]>=area:
                    continue
                point=part.representative_point()
                x0,y0,x1,y1=part.bounds
                points=[point]
                # Compact set of alternate genuine interior anchors. Useful
                # for narrow countries, clipped polygons and adjacent names.
                for fy in (.2,.35,.5,.65,.8):
                    for fx in (.2,.35,.5,.65,.8):
                        p=Point(x0+(x1-x0)*fx,y0+(y1-y0)*fy)
                        if part.covers(p):
                            points.append(p)
                points[1:]=sorted(points[1:],key=lambda p:p.distance(point))
                anchors=tuple((p.y,p.x+shift) for p in points)
                best[k]=(area,label,code,anchors)
    important={"California","Nevada","Arizona","Texas","Florida","Washington","Oregón",
               "Chiapas","Oaxaca","Yucatán","Krai de Kamchatka","Magadán","Chukotka",
               "República de Sajá","Krai de Jabárovsk","Sajalín"}
    return tuple(sorted(best.values(),key=lambda q:(q[1] not in important,-q[0],q[1])))

def area_label_candidates(root,lat,lon,ls,os,level):
    path=_path(root)
    if not path.is_file():
        return ()
    return _area_label_candidates(str(path),path.stat().st_mtime_ns,lat,lon,ls,os,level)
