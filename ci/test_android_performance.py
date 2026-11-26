"""Performance-path correctness without replacing actual worldwide cartography.

Unit fixtures are synthetic only in tests. Production indexes are created
from the entire official GeoNames database and retained Natural Earth data.
"""
import sqlite3
from pathlib import Path
import shapefile
import pytest
from PIL import Image

from android_fast_coast import ocean_mask_fast


def test_direct_shoreline_renders_correct_sides_of_real_coordinates(tmp_path):
    folder=tmp_path/"land"
    folder.mkdir()
    path=folder/"tiny"
    with shapefile.Writer(str(path)) as writer:
        writer.field("kind","C")
        writer.poly([[[-71,-28],[-69,-28],[-69,-26],[-71,-26],[-71,-28]]])
        writer.record("test polygon only")
    # The center of the 450km view lies in the artificial polygon.
    mask=ocean_mask_fast(tmp_path,-27,-70,(1080,1350),450)
    assert mask.size==(1080,1350)
    assert mask.getpixel((540,675))<10
    assert mask.getpixel((10,10))>245
    # Explicit antimeridian handling must never move the location.
    mask_far=ocean_mask_fast(tmp_path,-27,120,(1080,1350),450)
    assert mask_far.getpixel((540,675))>245


def test_index_queries_keep_original_coordinates_and_only_visible_latitudes(tmp_path):
    import engine
    data=tmp_path/"data"
    folder=data/"cities"
    folder.mkdir(parents=True)
    db=folder/"geonames_fast.sqlite3"
    with sqlite3.connect(str(db)) as con:
        con.execute("""CREATE TABLE cities(
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,lat REAL NOT NULL,lon REAL NOT NULL,
            pop INTEGER,country TEXT,admin1 TEXT,feature TEXT)""")
        con.executemany("INSERT INTO cities VALUES (?,?,?,?,?,?,?,?)",[
            (0,"Copiapó",-27.3667,-70.3333,150000,"CL","03","PPLA"),
            (1,"Valparaíso",-33.0472,-71.6127,290000,"CL","05","PPLA"),
            (2,"Sydney",-33.8688,151.2093,5000000,"AU","NSW","PPLA"),
        ])
    previous=engine.DATA
    try:
        engine.DATA=data
        local=engine._cities_in_view(-27.3667,450/111.195)
        assert len(local)==1
        assert local[0][0]=="Copiapó"
        assert local[0][1:3]==(-27.3667,-70.3333)
        global_lat=engine._cities_in_view(-30,40000/111.195)
        assert len(global_lat)==3
        assert global_lat[2][0]=="Sydney"
    finally:
        engine.DATA=previous


def test_original_style_labels_available_without_loading_graphics_engine():
    import mobile_settings
    from map_styles import STYLES
    assert mobile_settings.STYLES == STYLES
    assert len(mobile_settings.STYLES) == 4


def test_android_exposes_only_one_real_style():
    from mobile_style_names import UI_STYLES,STYLES
    assert tuple(UI_STYLES)==("sentinel_2016",)
    assert UI_STYLES["sentinel_2016"]==STYLES["sentinel_2016"]
    from pathlib import Path
    assert "tuple(UI_STYLES.values())" in (Path(__file__).resolve().parents[1]/"main.py").read_text()


def test_editorial_catalog_projection_and_zoom(tmp_path):
    from android_editorial_labels import visible_rows,draw_labels,spans
    from PIL import ImageDraw
    folder=tmp_path/"cities"
    folder.mkdir()
    with sqlite3.connect(str(folder/"geonames_fast.sqlite3")) as con:
        con.execute("CREATE TABLE editorial(geonameid TEXT,name TEXT,lat REAL,lon REAL,pop INTEGER,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER)")
        con.executemany("INSERT INTO editorial VALUES (?,?,?,?,?,?,?,?,?)",[
            ("1","Copiapó",-27.36,-70.33,150000,"CL","03","PPLA",2),
            ("2","Caldera",-27.07,-70.82,16000,"CL","03","PPL",1),
            ("3","Sydney",-33.86,151.2,5000000,"AU","NSW","PPLA",2),
            ("4","Date line",-27.3,-179.9,10000,"XX","01","PPLA",2)])
    assert [r[0] for r in visible_rows(tmp_path,-27.36,-70.33,2160,2700,2800)]==["Copiapó","Caldera"]
    assert [r[0] for r in visible_rows(tmp_path,-27.36,-70.33,2160,2700,6000)]==["Copiapó"]
    assert [r[0] for r in visible_rows(tmp_path,-27.3,179.9,2160,2700,450)]==["Date line"]
    img=Image.new("RGBA",(2160,2700))
    shown=draw_labels(ImageDraw.Draw(img),tmp_path,2160,2700,-27.36,-70.33,2800)
    assert shown==["Copiapó","Caldera"]
    assert img.getpixel((1080,1350))!=(0,0,0,0)


def test_editorial_curated_regions_complete():
    from android_editorial_labels import CHILE
    assert len(CHILE)==16
    assert CHILE["03"]==("Copiapó","Caldera","Diego de Almagro","Vallenar")
    assert {"Los Vilos","Illapel","Ovalle"}<=set(CHILE["04"])
    assert "Los Andes" in CHILE["05"]


def test_editorial_raster_uses_true_mask_and_keeps_resolution():
    from offline_reference_palette import _editorial_pixels
    nasa=Image.new("RGB",(120,150),(155,117,70))
    physical=Image.new("RGB",nasa.size,(100,170,190))
    mask=Image.new("L",nasa.size,0)
    mask.paste(255,(60,0,120,150))
    out=_editorial_pixels(nasa,physical,mask)
    assert out.size==nasa.size
    land,sea=out.getpixel((15,75)),out.getpixel((100,75))
    assert land[0]>land[1]>land[2]
    assert sea[2]>sea[1]>sea[0]


def test_editorial_lake_color_requires_agreement_of_both_real_sources():
    from offline_reference_palette import recolor_physical_map
    nasa=Image.new("RGB",(3,1))
    nasa.putdata([(155,117,70),(40,100,170),(155,117,70)])
    physical=Image.new("RGB",nasa.size,(100,170,190))
    mask=Image.new("L",nasa.size,0)
    mask.putpixel((2,0),255)
    out=recolor_physical_map(nasa,mask,"sentinel_2016",sea_source=physical,
                            confirm_lakes=True)
    desert,lake,sea=list(out.getdata())
    assert desert[0]>desert[1]>desert[2],desert
    assert lake[2]>lake[1]>lake[0],lake
    assert sea[2]>sea[1]>sea[0],sea
