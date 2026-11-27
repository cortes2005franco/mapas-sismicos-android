"""Offline first-order administrative boundaries from Natural Earth 1:10m.

Build a compact spatial index, with progressively simplified true polylines.
The original coordinate projection is unchanged. No coast or boundary is
invented; country borders remain a separate stronger overlay.
"""
from pathlib import Path
import math
import sqlite3
import struct

FILE="ne_admin1_v1.sqlite3"
URL="https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_admin_1_states_provinces_lines.zip"

def ready(root):
    p=Path(root)/"admin1"/FILE
    return p.is_file() and p.stat().st_size>100000

def prepare(root):
    import io
    import shapefile
    from zipfile import ZipFile
    from urllib.request import Request,urlopen
    from shapely.geometry import LineString
    from time import sleep
    folder=Path(root)/"admin1"
    folder.mkdir(exist_ok=True)
    for attempt in range(3):
        try:
            with urlopen(Request(URL,headers={"User-Agent":"MapasSismicosAndroid/0.4 (Natural Earth)"}),timeout=90) as response:
                raw=response.read()
            break
        except OSError:
            if attempt==2: raise
            sleep(2**attempt)
    db=folder/FILE
    db.unlink(missing_ok=True)
    count=0
    with ZipFile(io.BytesIO(raw)) as z:
        names=[n for n in z.namelist() if n.endswith(".shp")]
        assert len(names)==1,names
        stem=names[0][:-4]
        with shapefile.Reader(shp=io.BytesIO(z.read(stem+".shp")),
                              shx=io.BytesIO(z.read(stem+".shx")),
                              dbf=io.BytesIO(z.read(stem+".dbf")),encoding="utf-8") as reader, sqlite3.connect(db) as con:
            con.execute("CREATE TABLE lines(level INTEGER,minx REAL,miny REAL,maxx REAL,maxy REAL,coords BLOB)")
            con.execute("PRAGMA synchronous=OFF")
            for shp in reader.iterShapes():
                parts=list(shp.parts)+[len(shp.points)]
                for i,j in zip(parts,parts[1:]):
                    if j-i<2: continue
                    # Split at dateline jumps, retaining true geometry.
                    chains=[[]]
                    for x,y in shp.points[i:j]:
                        if chains[-1] and abs(x-chains[-1][-1][0])>180:
                            chains.append([])
                        chains[-1].append((x,y))
                    for chain in chains:
                        if len(chain)<2: continue
                        line=LineString(chain)
                        if line.is_empty or line.length==0: continue
                        for level,tolerance in enumerate((0.001,0.006,0.018)):
                            points=list(line.simplify(tolerance,preserve_topology=False).coords)
                            for start in range(0,len(points)-1,127):
                                chunk=points[start:start+128]
                                if len(chunk)<2: continue
                                xs,ys=zip(*chunk)
                                payload=struct.pack("<"+"d"*len(chunk)*2,*(v for p in chunk for v in p))
                                con.execute("INSERT INTO lines VALUES (?,?,?,?,?,?)",
                                    (level,min(xs),min(ys),max(xs),max(ys),payload))
                                count+=1
            con.execute("CREATE INDEX view_idx ON lines(level,miny,maxy)")
            con.execute("CREATE TABLE meta(source TEXT NOT NULL)")
            con.execute("INSERT INTO meta VALUES (?)",(URL,))
            assert count>3000,count
    assert ready(root)
    print("Divisiones administrativas reales Natural Earth:",count,"segmentos multiescala",flush=True)
    return folder

def draw_regions(draw,root,lat,lon,size,span_km):
    p=Path(root)/"admin1"/FILE
    if not p.is_file():
        return 0
    w,h=size
    ls=span_km/111.195
    os=min(359.8,ls*w/h/max(.08,math.cos(math.radians(lat))))
    west=lon-os/2
    north=lat+ls/2
    south=max(-90,lat-ls/2)
    level=0 if span_km<=900 else 1 if span_km<=2800 else 2
    width=max(1,round(w/900))
    count=0
    with sqlite3.connect("file:"+str(p)+"?mode=ro",uri=True) as con:
        for shift in (-360,0,360):
            rows=con.execute("""SELECT coords FROM lines WHERE level=? AND
                miny<=? AND maxy>=? AND minx<=? AND maxx>=?""",
                (level,min(90,north),south,west+os-shift,west-shift))
            for (raw,) in rows:
                xy=[((x+shift-west)*w/os,(north-y)*h/ls)
                    for x,y in struct.iter_unpack("<dd",raw)]
                if len(xy)<2: continue
                draw.line(xy,fill=(34,36,29,190),width=width+2)
                draw.line(xy,fill=(244,237,194,215),width=width)
                count+=1
    return count
