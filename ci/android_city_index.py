"""Compile full, safely deduplicated GeoNames data into fast SQLite by latitude.

The SQLite file is produced on GitHub from the SAME official GeoNames rows
and existing engine.unique_cities algorithm. Android does no sorting/dedup at
the first render. All locations and their coordinates remain unchanged.
"""
from pathlib import Path
import sqlite3
import sys

FILE="geonames_fast.sqlite3"


def build_index(data_dir,app_root):
    root=Path(data_dir)
    app_root=Path(app_root).resolve()
    index=root/"cities"/FILE
    sys.path.insert(0,str(app_root))
    import engine
    old=engine.DATA
    engine.DATA=root
    try:
        engine._cities.cache_clear()
        rows=engine._cities()
    finally:
        engine.DATA=old
        engine._cities.cache_clear()
    if len(rows)<30000:
        raise ValueError("GeoNames mundial incompleto; no generar índice simplificado")
    tmp=index.with_name(index.name+".part")
    tmp.unlink(missing_ok=True)
    try:
        with sqlite3.connect(str(tmp)) as con:
            con.execute("PRAGMA journal_mode=DELETE")
            con.execute("PRAGMA synchronous=OFF")
            con.execute("PRAGMA page_size=4096")
            con.execute("""CREATE TABLE cities(
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                pop INTEGER NOT NULL,
                country TEXT,
                admin1 TEXT,
                feature TEXT)""")
            con.executemany(
                "INSERT INTO cities(id,name,lat,lon,pop,country,admin1,feature) VALUES (?,?,?,?,?,?,?,?)",
                ((i,*row) for i,row in enumerate(rows)))
            con.execute("CREATE INDEX cities_lat ON cities(lat)")
            con.execute("CREATE TABLE meta (key TEXT PRIMARY KEY,value TEXT NOT NULL)")
            con.execute("INSERT INTO meta VALUES ('schema','1')")
            con.execute("INSERT INTO meta VALUES ('source','GeoNames cities1000 deduplicado con motor PC')")
            con.execute("INSERT INTO meta VALUES ('count',?)",(str(len(rows)),))
            from android_editorial_labels import build_editorial
            build_editorial(con,root/"cities")
        with sqlite3.connect(f"file:{tmp}?mode=ro",uri=True) as con:
            assert con.execute("PRAGMA quick_check").fetchone()[0]=="ok"
            assert con.execute("SELECT count(*) FROM cities").fetchone()[0]==len(rows)
            assert con.execute("SELECT count(*) FROM cities WHERE country='CL'").fetchone()[0]>30
            assert con.execute("SELECT count(*) FROM cities WHERE country='AU'").fetchone()[0]>30
        tmp.replace(index)
    finally:
        tmp.unlink(missing_ok=True)
    print("ÍNDICE GEONAMES AUTÉNTICO:",len(rows),"localidades,",index.stat().st_size,"bytes")
    return index
