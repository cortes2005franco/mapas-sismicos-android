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
            ("1","Copiapó",-27.36,-70.33,150000,"CL","03","PPLA",4),
            ("2","Caldera",-27.07,-70.82,16000,"CL","03","PPL",3),
            ("3","Sydney",-33.86,151.2,5000000,"AU","NSW","PPLA",2),
            ("4","Date line",-27.3,-179.9,10000,"XX","01","PPLA",2)])
    assert [r[0] for r in visible_rows(tmp_path,-27.36,-70.33,2160,2700,2800)]==["Copiapó","Caldera"]
    assert [r[0] for r in visible_rows(tmp_path,-27.36,-70.33,2160,2700,6000)]==["Copiapó","Caldera"]
    assert [r[0] for r in visible_rows(tmp_path,-27.3,179.9,2160,2700,450)]==["Date line"]
    img=Image.new("RGBA",(2160,2700))
    # Model the real engine, which draws the epicenter before labels.
    painter=ImageDraw.Draw(img)
    painter.ellipse((1040,1310,1120,1390),fill=(255,0,0,255))
    shown=draw_labels(painter,tmp_path,2160,2700,-27.36,-70.33,2800)
    # Copiapó is protected even at the epicenter; the red point remains.
    assert shown==["Copiapó"]
    assert img.getpixel((1080,1350))==(255,0,0,255)
    # The same real coordinates at a closer scale separate Caldera from
    # the epicenter. Its name and point must be rendered there.
    closer=Image.new("RGBA",(2160,2700))
    painter=ImageDraw.Draw(closer)
    assert set(draw_labels(painter,tmp_path,2160,2700,-27.36,-70.33,900))=={"Copiapó","Caldera"}
    ls,os=spans(-27.36,2160,2700,900)
    x=(.5+((-70.82+70.33+180)%360-180)/os)*2160
    y=(.5-(-27.07+27.36)/ls)*2700
    assert closer.getpixel((round(x),round(y)))[3]>0


def test_editorial_curated_regions_complete():
    from android_editorial_labels import CHILE,MANUAL,MANUAL_CAPITALS
    assert len(CHILE)==16
    assert len(MANUAL_CAPITALS)==16
    assert len(MANUAL)==32
    assert {"Calama","Taltal","Vallenar","Ovalle","Illapel","Curicó","Los Ángeles",
            "Osorno","Ancud","Chaitén","Puerto Aysén","Cochrane","Tortel",
            "Puerto Edén","Puerto Natales","Puerto Williams"}<=MANUAL
    assert not {"Pisagua","Pica","Caldera","Huasco","Lebu","Tirúa","Los Vilos","Los Andes"} & MANUAL
    assert "Coyhaique" in MANUAL_CAPITALS
    assert MANUAL_CAPITALS<=MANUAL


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


@pytest.mark.parametrize("editorial",[True,False])
@pytest.mark.parametrize("span",[250,450,900,1200,1600,2200,2800,3500,6000,8500])
def test_generate_offshore_every_view_preserves_border_contract(tmp_path,monkeypatch,editorial,span):
    """Test the real patched engine, not merely its helper functions."""
    import engine
    import android_editorial_labels
    import android_country_borders
    from mobile_settings import parsed_coordinates
    (tmp_path/"relief").mkdir()
    (tmp_path/"cities").mkdir()
    (tmp_path/"cities"/"cities1000.txt").write_text("",encoding="utf-8")
    monkeypatch.setattr(engine,"DATA",tmp_path)
    monkeypatch.setattr(android_editorial_labels,"ready",lambda root:editorial)
    calls=[]
    def layer(root,lat,lon,size,km):
        return Image.new("RGBA",size)
    def legacy_border(root,lat,lon,size,km):
        calls.append("legacy-border")
        return Image.new("RGBA",size),["country-info"]
    def legacy_labels(draw,root,lat,lon,size,km,countries):
        assert countries==["country-info"]
        calls.append("legacy-continental")
    def editorial_labels(draw,root,w,h,lat,lon,km):
        calls.append("editorial")
        return [] # zero visible cities is a valid ocean map
    monkeypatch.setattr(engine,"render_background",lambda root,lat,lon,size,km,**kw:Image.new("RGB",size,(4,42,71)))
    monkeypatch.setattr(android_country_borders,"overlay_borders",layer)
    monkeypatch.setattr(engine,"border_overlay",legacy_border)
    monkeypatch.setattr(engine,"draw_labels",legacy_labels)
    monkeypatch.setattr(engine,"_render_local_labels",lambda *args:calls.append("legacy-local"))
    monkeypatch.setattr(android_editorial_labels,"draw_labels",editorial_labels)
    lat,lon=parsed_coordinates("44°50’S 79°52’W")
    out=tmp_path/"offshore.png"
    engine.generate(lat,lon,resolution=(1080,1350),span_km=span,
                    style="sentinel_2016",output=out)
    with Image.open(out) as im:
        assert im.format=="PNG" and im.size==(1080,1350)
        assert im.getpixel((540,675))==(255,0,0)
    assert calls==(["editorial"] if editorial else
                   ["legacy-border","legacy-continental"] if span>=engine.SPAN_MIN else ["legacy-local"])


def test_single_visible_resolution_and_no_overlapping_city_labels(tmp_path):
    from android_editorial_labels import draw_labels
    from PIL import ImageDraw
    import ast
    source=(Path(__file__).resolve().parents[1]/"main.py").read_text()
    tree=ast.parse(source)
    spinners=[n.value for n in ast.walk(tree) if isinstance(n,ast.Assign)
              and any(isinstance(x,ast.Attribute) and x.attr=="res" for x in n.targets)
              and isinstance(n.value,ast.Call)]
    assert len(spinners)==1
    values=next(k.value for k in spinners[0].keywords if k.arg=="values")
    assert ast.literal_eval(values)==("2160 × 2700",)
    folder=tmp_path/"cities";folder.mkdir()
    with sqlite3.connect(folder/"geonames_fast.sqlite3") as con:
        con.execute("CREATE TABLE editorial(geonameid TEXT,name TEXT,lat REAL,lon REAL,pop INTEGER,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER)")
        con.executemany("INSERT INTO editorial VALUES(?,?,?,?,?,?,?,?,?)",
            [(str(i),"Capital administrativa "+str(i),-20+i*.00001,-70,1000+i,"XX",str(i),"PPLA",2) for i in range(70)])
    class Probe:
        def __init__(self): self.impl=ImageDraw.Draw(Image.new("RGBA",(2160,2700))); self.boxes=[]
        def __getattr__(self,k): return getattr(self.impl,k)
        def text(self,xy,text,**kwargs):
            box=self.impl.textbbox(xy,text,font=kwargs["font"],stroke_width=kwargs["stroke_width"])
            assert not any(box[0]<b[2] and box[2]>b[0] and box[1]<b[3] and box[3]>b[1] for b in self.boxes)
            self.boxes.append(box)
            return self.impl.text(xy,text,**kwargs)
    draw=Probe()
    names=draw_labels(draw,tmp_path,2160,2700,-30.5,-70.5,8500)
    assert 0<len(names)<70


@pytest.mark.parametrize("span",[450,1600,2800,6000,8500])
def test_coastal_labels_above_exact_anchor_and_never_on_water(tmp_path,span):
    from android_editorial_labels import draw_labels,spans
    from PIL import ImageDraw
    from math import floor,ceil
    w,h=2160,2700
    lat,lon=-34.18973,-71.35548
    ls,os=spans(lat,w,h,span)
    # Coastal city is 10 pixels inland and north of epicenter.
    x,y=1500,1000
    clat=lat+(.5-y/h)*ls
    clon=lon+(x/w-.5)*os
    folder=tmp_path/"cities";folder.mkdir()
    with sqlite3.connect(folder/"geonames_fast.sqlite3") as con:
        con.execute("CREATE TABLE editorial(geonameid TEXT,name TEXT,lat REAL,lon REAL,pop INTEGER,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER)")
        con.execute("INSERT INTO editorial VALUES(?,?,?,?,?,?,?,?,?)",
                    ("1","Costa",clat,clon,1000,"CL","06","PPL",4))
    sea=Image.new("L",(w,h),255)
    ImageDraw.Draw(sea).rectangle((1490,0,w,h),fill=0)
    im=Image.new("RGBA",(w,h))
    class Probe:
        def __init__(self): self.impl=ImageDraw.Draw(im); self.boxes=[]; self.dots=[]
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,text,**kw):
            b=self.impl.textbbox(xy,text,font=kw["font"],stroke_width=kw["stroke_width"])
            assert b[3]<y
            assert b[0]<=x<=b[2]
            # Text remains directly above its true coastal anchor, even if
            # the text extends across the shoreline.
            self.boxes.append(b)
            return self.impl.text(xy,text,**kw)
        def ellipse(self,b,**kw):
            self.dots.append(((b[0]+b[2])/2,(b[1]+b[3])/2))
            return self.impl.ellipse(b,**kw)
    probe=Probe()
    assert draw_labels(probe,tmp_path,w,h,lat,lon,span,sea_mask=sea)==["Costa"]
    assert probe.dots[0]==pytest.approx((x,y),abs=1e-6)
    assert probe.boxes
    water=Image.new("L",(w,h),255)
    assert draw_labels(ImageDraw.Draw(im),tmp_path,w,h,lat,lon,span,sea_mask=water)==[]


def test_large_atlas_is_not_in_python_startup_archive():
    root=Path(__file__).resolve().parents[1]
    spec=(root/"buildozer.spec").read_text()
    assert "source.exclude_patterns = cartografia_base.zip" in spec
    assert "android.add_assets = cartografia_base.zip:cartografia_base.zip" in spec
    source=(root/"main.py").read_text()
    assert "MAPAS_UI_LISTA" in source
    assert "Clock.schedule_once(lambda dt:Thread(target=warm_atlas,daemon=True).start(),.15)" in source
    assert "from mobile_data import base_ready, ensure_cartography" not in source


def test_required_coastal_capital_stays_at_anchor_instead_of_moving_inland(tmp_path):
    from android_editorial_labels import draw_labels,spans
    from PIL import ImageDraw
    w,h=2160,2700
    lat,lon=-33,-71
    ls,os=spans(lat,w,h,2800)
    x,y=900,1000
    clat=lat+(.5-y/h)*ls
    clon=lon+(x/w-.5)*os
    folder=tmp_path/"cities";folder.mkdir()
    with sqlite3.connect(folder/"geonames_fast.sqlite3") as con:
        con.execute("CREATE TABLE editorial(geonameid TEXT,name TEXT,lat REAL,lon REAL,pop INTEGER,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER)")
        con.execute("INSERT INTO editorial VALUES(?,?,?,?,?,?,?,?,?)",
                    ("1","Valparaíso",clat,clon,100000,"CL","05","PPLA",5))
    # The point is on a narrow coast; sufficient land is a short way east.
    sea=Image.new("L",(w,h),255)
    p=ImageDraw.Draw(sea)
    p.rectangle((899,990,915,1040),fill=0)
    p.rectangle((940,0,1300,h),fill=0)
    im=Image.new("RGBA",(w,h))
    class Probe:
        def __init__(self): self.impl=ImageDraw.Draw(im);self.dots=[];self.lines=[]
        def __getattr__(self,key): return getattr(self.impl,key)
        def ellipse(self,b,**kw):
            self.dots.append(((b[0]+b[2])/2,(b[1]+b[3])/2))
            return self.impl.ellipse(b,**kw)
        def line(self,xy,**kw):
            self.lines.append(xy)
            return self.impl.line(xy,**kw)
    probe=Probe()
    assert draw_labels(probe,tmp_path,w,h,lat,lon,2800,sea_mask=sea)==["Valparaíso"]
    assert probe.dots[0]==pytest.approx((x,y),abs=1e-6)
    assert not probe.lines  # no displaced label or artificial leader


def test_marker_defaults_are_identical_and_sizes_are_centered():
    from android_epicenter import ICON_NAMES,SIZE_VALUES,selection,paint
    import engine
    from PIL import Image,ImageDraw
    assert selection()==("classic",100)
    assert selection(ICON_NAMES[1],"175%")==("alternate",175)
    assert SIZE_VALUES[0]=="100%"
    assert SIZE_VALUES[-4:]==("225%","250%","275%","300%")
    for name in ICON_NAMES:
        for value in SIZE_VALUES:
            assert selection(name,value)[1]==int(value[:-1])
    with pytest.raises(ValueError): selection(ICON_NAMES[0],"325%")
    w,h=2160,2700
    original=Image.new("RGBA",(w,h))
    engine._rings(ImageDraw.Draw(original),w/2,h/2,max(30,int(w*.055)))
    default=paint(Image.new("RGBA",(w,h)),engine._rings)
    assert original.tobytes()==default.tobytes()
    for kind in ("classic","alternate"):
        bounds=[]
        for value in map(lambda s:int(s[:-1]),SIZE_VALUES):
            im=paint(Image.new("RGBA",(w,h)),engine._rings,kind,value)
            b=im.getbbox()
            assert b is not None and im.getpixel((w//2,h//2))[3]>0
            assert abs((b[0]+b[2])/2-w/2)<4
            assert abs((b[1]+b[3])/2-h/2)<4
            bounds.append(b[2]-b[0])
        assert all(x<y for x,y in zip(bounds,bounds[1:]))
        assert abs(bounds[-1]/bounds[0]-3)<.06
    with pytest.raises(ValueError): selection("otro","100%")
    with pytest.raises(ValueError): paint(Image.new("RGBA",(w,h)),engine._rings,"classic",999)
    src=(Path(__file__).resolve().parents[1]/"main.py").read_text()
    assert "request_key=(lat,lon,span,tuple(res),style,marker,percent,countries_only,language)" in src
    assert "notify=self._status,icon=marker,icon_percent=percent,countries_only=countries_only,language=language)" in src



def test_epicenter_territory_exact_polygon_and_label(tmp_path):
    import sqlite3
    from shapely.geometry import box,Polygon
    from shapely import wkb
    from PIL import Image,ImageDraw
    from android_territory import _path,_init,territory,focus_label
    from android_editorial_labels import _font
    db=_path(tmp_path)
    db.parent.mkdir()
    with sqlite3.connect(db) as con:
        _init(con)
        outer=Polygon([(150,50),(165,50),(165,60),(150,60)],
                      holes=[[(155,55),(156,55),(156,56),(155,56)]])
        for level,code,name,poly in ((0,"RUS","Rusia",outer),
                 (1,"RUS","Krai de Kamchatka",box(157,52,160,55)),
                 (1,"XXX","Wrong",box(158,53,159,54)),
                 (0,"JPN","Japón",box(138,34,141,37))):
            x0,y0,x1,y1=poly.bounds
            con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                (level,code,name,x0,y0,x1,y1,poly.area,wkb.dumps(poly)))
    assert territory(tmp_path,53.719,158.079)==("Rusia","Krai de Kamchatka","RUS")
    assert territory(tmp_path,55.5,155.5)==("","","")
    assert territory(tmp_path,35.68,139.69)==("Japón","","JPN")
    assert territory(tmp_path,0,-140)==("","","")
    for scale in (1,1.1,1.25,1.5,1.75,2):
        canvas=Image.new("RGBA",(2160,2700))
        country,region,bounds=focus_label(ImageDraw.Draw(canvas),tmp_path,*canvas.size,53.719,158.079,scale,_font)
        assert (country,region)==("Rusia","Krai de Kamchatka")
        from android_territory import country_label_guard
        guard=country_label_guard(tmp_path,*canvas.size,53.719,158.079,6000)
        assert bounds and guard("RUS",bounds)
        assert guard.proximity("RUS",bounds,2160*.022)[0]<=2160*.022
        assert canvas.getbbox() is not None



def test_zoom_density_and_icon_never_move_city(tmp_path):
    from android_editorial_labels import display_rows,draw_labels,spans
    from PIL import Image,ImageDraw
    w,h=2160,2700
    lat,lon=-25.38035,-69.72868
    ls,os=spans(lat,w,h,6000)
    # Reproduce the screenshot: Taltal is near the center, inside the red disk.
    rows=[("Taltal",lat-.02,lon-.75,12000,"CL","02","PPL",4)]
    rows += [("Capital "+str(i),lat+8,lon+i*.04,100000+i,"XX",str(i),"PPLA",2)
             for i in range(70)]
    assert len(display_rows(rows,lat,lon,8500))<=20
    assert len(display_rows(rows,lat,lon,6000))<=24
    assert display_rows(rows,lat,lon,6000)[0][0]=="Taltal"
    folder=tmp_path/"cities"
    folder.mkdir()
    with sqlite3.connect(folder/"geonames_fast.sqlite3") as con:
        con.execute("CREATE TABLE editorial(geonameid TEXT,name TEXT,lat REAL,lon REAL,pop INTEGER,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER)")
        con.executemany("INSERT INTO editorial VALUES(?,?,?,?,?,?,?,?,?)",
                        [(str(i),*row) for i,row in enumerate(rows)])
    class Probe:
        def __init__(self):
            self.impl=ImageDraw.Draw(Image.new("RGBA",(w,h)))
            self.texts={}
            self.dots=[]
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,text,**kw):
            self.texts[text]=xy
            return self.impl.text(xy,text,**kw)
        def ellipse(self,b,**kw):
            self.dots.append(((b[0]+b[2])/2,(b[1]+b[3])/2))
            return self.impl.ellipse(b,**kw)
    first=Probe()
    second=Probe()
    draw_labels(first,tmp_path,w,h,lat,lon,6000,epicenter_scale=1)
    draw_labels(second,tmp_path,w,h,lat,lon,6000,epicenter_scale=3)
    for name in first.texts.keys() & second.texts.keys():
        assert first.texts[name]==second.texts[name]
    x=(.5+((rows[0][2]-lon+180)%360-180)/os)*w
    y=(.5-(rows[0][1]-lat)/ls)*h
    assert any(abs(dx-x)<1e-6 and abs(dy-y)<1e-6 for dx,dy in first.dots)
    assert any(abs(dx-x)<1e-6 and abs(dy-y)<1e-6 for dx,dy in second.dots)
    assert "Taltal" in first.texts and first.texts["Taltal"]==second.texts["Taltal"]



def test_priority_requested_cities_and_region_names():
    from android_editorial_labels import display_rows,EXTRA_CITIES
    from android_territory import _region_display
    rows=[(n,35,-116,1000,"US","CA","PPL",6) for n in EXTRA_CITIES["US"]]
    rows += [("Capital "+str(i),35,-115,1000000+i,"US",str(i),"PPLA",2) for i in range(40)]
    assert {"Los Ángeles","Las Vegas"}<={r[0] for r in display_rows(rows,35,-117,8500)}
    assert _region_display("USA","California")=="California"
    assert _region_display("MEX","Yucatan")=="Yucatán"
    assert _region_display("MEX","Chiapas")=="Chiapas"
    assert _region_display("MEX","Oaxaca")=="Oaxaca"
    assert _region_display("RUS","Magadan")=="Magadán"
    assert _region_display("RUS","Krai de Kamchatka")=="Krai de Kamchatka"


def test_small_country_polygons_and_region_candidates(tmp_path):
    from android_territory import _init,_path,area_label_candidates
    from shapely.geometry import box,Point
    from shapely import wkb
    db=_path(tmp_path)
    db.parent.mkdir()
    polygons=[(0,"SLV","El Salvador",box(-90,13,-88,14)),
              (0,"NIC","Nicaragua",box(-87,11,-83,15)),
              (0,"CRI","Costa Rica",box(-86,8,-82,10)),
              (1,"MEX","Chiapas",box(-94,15,-91,18)),
              (1,"USA","California",box(-124,32,-114,42))]
    with sqlite3.connect(db) as con:
        _init(con)
        for level,code,name,poly in polygons:
            con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                        (level,code,name,*poly.bounds,poly.area,wkb.dumps(poly)))
    countries=area_label_candidates(tmp_path,13,-87,45,45,0)
    assert {r[2] for r in countries}=={"SLV","NIC","CRI"}
    for _,name,code,points in countries:
        poly=next(p for _,c,_,p in polygons if c==code)
        assert all(poly.covers(Point(lon,lat)) for lat,lon in points)
    regions=area_label_candidates(tmp_path,20,-100,60,80,1)
    assert {"Chiapas","California"}<={r[1] for r in regions}



def test_small_island_country_typography():
    from android_editorial_labels import area_font_ratio
    major=area_font_ratio("Venezuela",100,1000,6000)
    assert major==.017
    for name in ("Islas Vírgenes de los Estados Unidos","Santa Lucía","Barbados",
                 "Dominica","Antigua y Barbuda","Anguila"):
        assert area_font_ratio(name,10,1000,6000)<=major*.5
    assert area_font_ratio("Francia",10,1000,6000,((14.6,-61.0),))<=major*.5
    assert area_font_ratio("Francia",100,1000,6000,((46.5,2.5),))==major
    assert area_font_ratio("Isla pequeña",.1,1000,6000)<major
    assert area_font_ratio("Barbados",10,12,450)==major


def test_caribbean_overview_keeps_sovereign_names_but_omits_dependencies(tmp_path,monkeypatch):
    import android_territory
    from android_editorial_labels import draw_labels
    from PIL import Image,ImageDraw
    w,h=2160,2700
    folder=tmp_path/"cities"
    folder.mkdir()
    with sqlite3.connect(folder/"geonames_fast.sqlite3") as con:
        con.execute("CREATE TABLE editorial(geonameid TEXT,name TEXT,lat REAL,lon REAL,pop INTEGER,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER)")
    areas=[(100,"Venezuela","VEN",((7,-66),)),
           (1,"Dominica","DMA",((15.4,-61.4),)),
           (1,"Santa Lucía","LCA",((13.9,-61),)),
           (1,"Barbados","BRB",((13.1,-59.6),)),
           (1,"Francia","FRA",((14.6,-61),)),
           (1,"Anguila","AIA",((18.2,-63.1),))]
    monkeypatch.setattr(android_territory,"area_label_candidates",
                        lambda root,lat,lon,ls,os,level:areas if level==0 else ())
    class Probe:
        def __init__(self):
            self.impl=ImageDraw.Draw(Image.new("RGBA",(w,h)))
            self.sizes={}
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,name,**kw):
            self.sizes[name]=kw["font"].size
            return self.impl.text(xy,name,**kw)
    probe=Probe()
    draw_labels(probe,tmp_path,w,h,9,-66,3500)
    assert probe.sizes["VENEZUELA"]>=36
    assert "DOMINICA" in probe.sizes and probe.sizes["DOMINICA"]<=18,probe.sizes
    for name in ("FRANCIA","ANGUILA","SANTA LUCÍA","BARBADOS"):
        assert name not in probe.sizes,probe.sizes
    # Same drawing code at a close scale keeps local geographic labels.
    from android_editorial_labels import show_country_area
    assert show_country_area("Dominica","DMA",((15.4,-61.4),),900)
    assert show_country_area("Francia","FRA",((46,2),),6000)
    assert show_country_area("Japón","JPN",((35,139),),6000)
    for name,code in (("Cuba","CUB"),("Haití","HTI"),
                      ("República Dominicana","DOM"),("Jamaica","JAM"),
                      ("Trinidad y Tobago","TTO"),("Costa Rica","CRI"),
                      ("Nicaragua","NIC"),("El Salvador","SLV")):
        assert show_country_area(name,code,((15,-75),),6000)


def test_caribbean_overview_removes_secondary_island_capitals():
    from android_editorial_labels import display_rows,show_country_area
    rows=[
        ("San Juan",18.46,-66.1,400000,"PR","00","PPLC",3),
        ("Basse-Terre",16,-61.7,11000,"GP","00","PPLC",3),
        ("Kingstown",13.16,-61.22,12000,"VC","00","PPLC",3),
        ("Bridgetown",13.1,-59.6,100000,"BB","00","PPLC",3),
        ("Cayenne",4.94,-52.33,60000,"GF","00","PPLC",3),
        ("Caracas",10.5,-66.9,1900000,"VE","00","PPLC",3),
        ("Santo Domingo",18.48,-69.9,900000,"DO","00","PPLC",3),
        ("Port of Spain",10.66,-61.51,50000,"TT","00","PPLC",3),
        ("Bogotá",4.71,-74.07,8000000,"CO","00","PPLC",3),
    ]
    assert {r[0] for r in display_rows(rows,14.56735,-61.56288,3500)}=={
        "San Juan","Caracas","Santo Domingo","Port of Spain","Bogotá"}
    assert "San Juan" in {r[0] for r in display_rows(rows,18.46,-66.1,900)}
    assert show_country_area("Puerto Rico","PRI",((18.2,-66.5),),8500)
    assert show_country_area("San Cristóbal y Nieves","KNA",((17.3,-62.7),),6000)
    for name,code,anchor in (
        ("Islas Vírgenes de los Estados Unidos","USV",(18.3,-64.9)),
        ("Isla Serranilla","SER",(15.8,-79.8)),
        ("Francia","FRA",(4.2,-53.1))):
        assert not show_country_area(name,code,(anchor,),6000)
        assert show_country_area(name,code,(anchor,),900)




def test_mandatory_chilean_cities_are_exempt_from_budget():
    from android_editorial_labels import display_rows,MANUAL
    rows=[(name,-31.7,-71.3,1000,"CL","04","PPL",4) for name in MANUAL]
    rows += [("Capital "+str(i),-30,-68,10000000,"AR",str(i),"PPLA",2) for i in range(80)]
    for span in (450,1600,2800,6000,8500):
        assert MANUAL<={r[0] for r in display_rows(rows,-31.7,-71.3,span)}


def test_coquimbo_protected_cities_and_focus_block(tmp_path,monkeypatch):
    from android_editorial_labels import draw_labels
    import android_territory
    from PIL import Image,ImageDraw
    folder=tmp_path/"cities"
    folder.mkdir()
    rows=[
        ("Illapel",-31.63349,-71.16967,20000,"CL","04","PPL",4),
        ("Valparaíso",-33.036,-71.62963,280000,"CL","05","PPLA",5),
        ("Santiago",-33.45694,-70.64827,4800000,"CL","12","PPLC",5),
        ("La Serena",-29.90453,-71.24894,200000,"CL","04","PPLA",5),
        ("Ovalle",-30.60106,-71.19901,75000,"CL","04","PPL",4),
        ("Rancagua",-34.17083,-70.74444,200000,"CL","08","PPLA",5)]
    with sqlite3.connect(folder/"geonames_fast.sqlite3") as con:
        con.execute("CREATE TABLE editorial(geonameid TEXT,name TEXT,lat REAL,lon REAL,pop INTEGER,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER)")
        con.executemany("INSERT INTO editorial VALUES(?,?,?,?,?,?,?,?,?)",
                        [(str(i),*row) for i,row in enumerate(rows)])
    monkeypatch.setattr(android_territory,"territory",lambda *args:("Chile","Coquimbo","CHL"))
    for span in (1600,2800,6000,8500):
        for scale in (1,2,3):
            canvas=Image.new("RGBA",(2160,2700))
            shown=draw_labels(ImageDraw.Draw(canvas),tmp_path,*canvas.size,
                              -31.76167,-71.29307,span,epicenter_scale=scale)
            assert {r[0] for r in rows}<=set(shown),(span,scale,shown)



def test_country_label_entire_rectangle_cannot_cross_foreign_land(tmp_path):
    import sqlite3
    from shapely.geometry import box
    from shapely import wkb
    from PIL import Image,ImageDraw
    from android_territory import _path,_init,country_label_guard,focus_label
    from android_editorial_labels import _font,spans
    db=_path(tmp_path)
    db.parent.mkdir()
    # Synthetic narrow coastal country and broad neighbor. Force the
    # focus label to move from below the marker, just as in the screenshot.
    with sqlite3.connect(db) as con:
        _init(con)
        for level,code,name,poly in (
            (0,"CHL","Chile",box(-72,-45,-70,-20)),
            (0,"ARG","Argentina",box(-70,-45,-50,-20)),
            (1,"CHL","Coquimbo",box(-72,-35,-70,-29))):
            con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                        (level,code,name,*poly.bounds,poly.area,wkb.dumps(poly)))
    w,h=2160,2700
    lat,lon=-30.9,-71.32
    span=6000
    ls,os=spans(lat,w,h,span)
    boundary=(.5+(-70-lon)/os)*w
    guard=country_label_guard(tmp_path,w,h,lat,lon,span)
    assert not guard("CHL",(boundary-8,1300,boundary+8,1320))
    assert not guard("CHL",(boundary+10,1300,boundary+80,1320))
    assert guard("CHL",(500,1300,600,1320))
    class Probe:
        def __init__(self):
            self.impl=ImageDraw.Draw(Image.new("RGBA",(w,h)))
            self.labels=[]
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,name,**kw):
            self.labels.append(name)
            return self.impl.text(xy,name,**kw)
    painter=Probe()
    # Block the centered-below position; the right candidate is Argentina.
    avoid=[(900,1400,1250,1700)]
    country,region,bounds=focus_label(painter,tmp_path,w,h,lat,lon,1,_font,
                                     avoid=avoid,span_km=span,guard=guard)
    assert (country,region)==("Chile","Coquimbo")
    assert bounds and guard("CHL",bounds)
    assert bounds[2]<=boundary
    assert painter.labels==["CHILE"]


def test_country_label_guard_dateline_and_partial_overlap(tmp_path):
    from shapely.geometry import box
    from shapely import wkb
    from android_territory import _path,_init,country_label_guard
    db=_path(tmp_path)
    db.parent.mkdir()
    with sqlite3.connect(db) as con:
        _init(con)
        for code,poly in (("AAA",box(178,-3,180,3)),("BBB",box(-180,-3,-178,3))):
            con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                        (0,code,code,*poly.bounds,poly.area,wkb.dumps(poly)))
    guard=country_label_guard(tmp_path,2160,2700,0,179.9,900)
    assert not guard("AAA",(1090,1300,1250,1400))
    assert guard("AAA",(950,1300,1050,1400))



def test_marine_reservations_cover_actual_text_and_avoid_other_labels(tmp_path):
    from marine_labels import render_marine_labels
    from PIL import Image,ImageDraw
    from shapely.geometry import box
    w,h=2160,2700
    names=("Océano Pacífico","Mar Caribe","Golfo de California","Paso Drake")
    # Each actual text footprint must be reserved, including alternate
    # positions and the special small-font marine paths.
    for name in names:
        canvas=Image.new("RGBA",(w,h))
        class Probe:
            def __init__(self):
                self.impl=ImageDraw.Draw(canvas)
                self.boxes=[]
            def __getattr__(self,key): return getattr(self.impl,key)
            def text(self,xy,name,**kw):
                self.boxes.append(self.impl.textbbox(xy,name,font=kw["font"],stroke_width=kw["stroke_width"]))
                return self.impl.text(xy,name,**kw)
        probe=Probe()
        existing=(300,200,1700,950)
        reserved=[existing]
        drawn=render_marine_labels(probe,tmp_path,0,0,(w,h),3500,
                                   areas=[(name,1,box(-20,-20,20,20))],
                                   reserved=reserved,epicenter_scale=3)
        assert drawn and len(probe.boxes)==1 and len(reserved)==2,(name,drawn)
        b=probe.boxes[0];r=reserved[-1]
        assert r[0]<=b[0]<=b[2]<=r[2] and r[1]<=b[1]<=b[3]<=r[3]
        assert not (b[0]<existing[2] and b[2]>existing[0] and b[1]<existing[3] and b[3]>existing[1])
        dx=max(r[0]-w/2,0,w/2-r[2]);dy=max(r[1]-h/2,0,h/2-r[3])
        assert (dx*dx+dy*dy)**.5>3*int(w*.055)


def test_focus_panama_near_own_land_and_not_over_marine_name(tmp_path):
    from shapely.geometry import box
    from shapely import wkb
    from android_territory import _init,_path,country_label_guard,focus_label
    from android_editorial_labels import _font
    from PIL import Image,ImageDraw
    db=_path(tmp_path);db.parent.mkdir()
    # Synthetic narrow isthmus, neighboring country and open sea.
    with sqlite3.connect(db) as con:
        _init(con)
        for code,name,poly in (("PAN","Panamá",box(-83,7,-79,9.5)),
                              ("COL","Colombia",box(-78.8,-4,-72,10))):
            con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                        (0,code,name,*poly.bounds,poly.area,wkb.dumps(poly)))
    w,h=2160,2700
    lat,lon=7.5906,-80.3943
    for span in (2800,3500,6000,8500):
        guard=country_label_guard(tmp_path,w,h,lat,lon,span)
        # Occupied ocean name directly south of the marker.
        marine=(850,1500,1300,1640)
        for scale in (1,2,3):
            canvas=Image.new("RGBA",(w,h))
            country,_,b=focus_label(ImageDraw.Draw(canvas),tmp_path,w,h,lat,lon,scale,_font,
                                     avoid=[marine],span_km=span,guard=guard)
            assert country=="Panamá" and b and guard("PAN",b),(span,scale,b)
            assert not (b[0]<marine[2] and b[2]>marine[0] and b[1]<marine[3] and b[3]>marine[1])
            own,foreign=guard.proximity("PAN",b,w*.022)
            assert own<=w*.022 and (own==0 or own<=foreign+1),(span,scale,b,own,foreign)



def test_costa_rica_country_survives_large_epicenter(tmp_path):
    from shapely.geometry import box
    from shapely import wkb
    from android_territory import _init,_path,country_label_guard
    from android_editorial_labels import draw_labels
    from PIL import Image,ImageDraw
    db=_path(tmp_path);db.parent.mkdir()
    lat,lon=9.03566,-84.89859
    # Small synthetic coastal country entirely near the red disk, with
    # neighboring land to the north and southeast. No real data replaced.
    with sqlite3.connect(db) as con:
        _init(con)
        for code,name,poly in (("CRI","Costa Rica",box(-85.0,8.95,-84.8,9.14)),
                              ("NIC","Nicaragua",box(-86.5,9.15,-84.1,11.5)),
                              ("PAN","Panamá",box(-84.79,7.5,-82.5,8.94))):
            con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                        (0,code,name,*poly.bounds,poly.area,wkb.dumps(poly)))
    w,h=2160,2700
    for span in (3500,6000,8500):
        class Probe:
            def __init__(self):
                self.impl=ImageDraw.Draw(Image.new("RGBA",(w,h)))
                self.boxes={}
            def __getattr__(self,key): return getattr(self.impl,key)
            def text(self,xy,name,**kw):
                b=self.impl.textbbox(xy,name,font=kw["font"],stroke_width=kw["stroke_width"])
                assert not any(b[0]<q[2] and b[2]>q[0] and b[1]<q[3] and b[3]>q[1] for q in self.boxes.values())
                self.boxes[name]=b
                return self.impl.text(xy,name,**kw)
        probe=Probe()
        # No cities are needed for this regression: the marker alone
        # caused the old country fallback to reject every interior anchor.
        folder=tmp_path/"cities";folder.mkdir(exist_ok=True)
        with sqlite3.connect(folder/"geonames_fast.sqlite3") as con:
            con.execute("CREATE TABLE IF NOT EXISTS editorial(geonameid TEXT,name TEXT,lat REAL,lon REAL,pop INTEGER,country TEXT,admin1 TEXT,feature TEXT,rank INTEGER)")
        draw_labels(probe,tmp_path,w,h,lat,lon,span,epicenter_scale=3)
        assert {"COSTA RICA","NICARAGUA","PANAMÁ"}<=set(probe.boxes),(span,probe.boxes)
        guard=country_label_guard(tmp_path,w,h,lat,lon,span)
        b=probe.boxes["COSTA RICA"]
        assert guard("CRI",b)
        assert not (b[0]<=w/2<=b[2] and b[1]<=h/2<=b[3])
        from android_territory import country_center_near
        assert country_center_near(guard,"CRI",b,w)[0],(span,b)




def test_countries_only_skips_cities_regions_and_marine(tmp_path,monkeypatch):
    import android_editorial_labels as editorial
    import android_territory
    import marine_labels
    from PIL import Image,ImageDraw
    w,h=2160,2700
    (tmp_path/"marine").mkdir()
    calls=[]
    def visible(*args):
        calls.append("cities")
        return [("San José",9.95,-84.08,300000,"CR","08","PPLC",5)]
    def areas(root,lat,lon,ls,os,level):
        calls.append(("areas",level))
        if level==1:
            return [(50,"California","USA",((15,-84),))]
        return [(10,"Costa Rica","CRI",((9.5,-85),)),
                (12,"Panamá","PAN",((8,-80),))]
    def marine(draw,*args,**kw):
        calls.append("marine")
        draw.text((40,40),"OCÉANO PACÍFICO",font=editorial._font(20))
    monkeypatch.setattr(editorial,"visible_rows",visible)
    monkeypatch.setattr(android_territory,"area_label_candidates",areas)
    monkeypatch.setattr(marine_labels,"render_marine_labels",marine)
    class Probe:
        def __init__(self):
            self.impl=ImageDraw.Draw(Image.new("RGBA",(w,h)))
            self.names=[]
            self.dots=0
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,name,**kw):
            self.names.append(name)
            return self.impl.text(xy,name,**kw)
        def ellipse(self,*args,**kw):
            self.dots+=1
            return self.impl.ellipse(*args,**kw)
    full=Probe()
    editorial.draw_labels(full,tmp_path,w,h,9.03566,-84.89859,3500)
    assert "San José" in full.names and "OCÉANO PACÍFICO" in full.names
    assert "California" in full.names and full.dots
    calls.clear()
    only=Probe()
    assert editorial.draw_labels(only,tmp_path,w,h,9.03566,-84.89859,3500,
                                 countries_only=True,epicenter_scale=3)==[]
    assert set(only.names)=={"COSTA RICA","PANAMÁ"} and only.dots==0
    assert calls==[("areas",0)]


def test_generate_countries_only_routes_to_editorial_even_without_city_index(tmp_path,monkeypatch):
    import engine
    import android_editorial_labels
    import android_country_borders
    (tmp_path/"relief").mkdir()
    (tmp_path/"cities").mkdir()
    (tmp_path/"cities"/"cities1000.txt").write_text("",encoding="utf-8")
    (tmp_path/"marine").mkdir()
    monkeypatch.setattr(engine,"DATA",tmp_path)
    monkeypatch.setattr(engine,"render_background",lambda root,lat,lon,size,km,**kw:Image.new("RGB",size,(4,42,71)))
    monkeypatch.setattr(android_country_borders,"overlay_borders",lambda root,lat,lon,size,km:Image.new("RGBA",size))
    monkeypatch.setattr(android_editorial_labels,"ready",lambda root:False)
    calls=[]
    monkeypatch.setattr(engine,"border_overlay",lambda root,lat,lon,size,km:(Image.new("RGBA",size),None))
    def unexpected(*args,**kw): raise AssertionError("Legacy or marine labels in countries-only mode")
    monkeypatch.setattr(engine,"render_marine_labels",unexpected)
    monkeypatch.setattr(engine,"draw_labels",unexpected)
    monkeypatch.setattr(engine,"_render_local_labels",unexpected)
    def editorial_labels(draw,root,w,h,lat,lon,km,**kw):
        assert kw=={"epicenter_scale":3,"countries_only":True}
        calls.append(km)
    monkeypatch.setattr(android_editorial_labels,"draw_labels",editorial_labels)
    out=tmp_path/"only.png"
    engine.generate(9,-85,resolution=(1080,1350),span_km=3500,style="sentinel_2016",
                    output=out,icon_percent=300,countries_only=True)
    assert calls==[3500]
    with Image.open(out) as im:
        assert im.size==(1080,1350) and im.getpixel((540,675))==(255,0,0)



def test_english_names_use_same_geonames_id_and_reject_old_names():
    from android_editorial_labels import english_alternates,english_city
    lines=["1\t10\ten\tOld Name\t1\t\t\t1",
           "2\t10\tes\tCiudad\t1\t\t\t",
           "3\t10\ten\tShort\t\t1\t\t",
           "4\t10\ten\tCorrect City\t1\t\t\t",
           "5\t20\ten\tOther City\t1\t\t\t"]
    names=english_alternates({"10"},lines)
    assert names=={"10":"Correct City"}
    assert english_city(("10","Ciudad",0,0,1000,"XX","01","PPLA","Ciudad",""),"Ciudad",names)=="Correct City"
    assert english_city(("10","Copiapó",0,0,1000,"CL","01","PPLA","Copiapo",""),"Copiapó",names)=="Copiapó"


def test_english_area_labels_do_not_change_geometry(tmp_path):
    from android_territory import _path,_init,_english_name,area_english_name,territory,focus_label
    from android_editorial_labels import _font
    from shapely.geometry import box
    from shapely import wkb
    from PIL import Image,ImageDraw
    db=_path(tmp_path);db.parent.mkdir()
    with sqlite3.connect(db) as con:
        _init(con)
        poly=box(-120,30,-110,40)
        con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                    (0,"USA","Estados Unidos",*poly.bounds,poly.area,wkb.dumps(poly)))
        con.execute("INSERT INTO area_english VALUES(?,?,?,?)",(0,"USA","Estados Unidos","United States"))
    assert _english_name({"name_en":"Mexico"},0,"MEX","México")=="Mexico"
    assert _english_name({"name_en":"New Mexico"},1,"USA","Nuevo México")=="New Mexico"
    assert territory(tmp_path,35,-115)[0]=="Estados Unidos"
    assert area_english_name(tmp_path,0,"USA","Estados Unidos")=="United States"
    class Probe:
        def __init__(self):
            self.impl=ImageDraw.Draw(Image.new("RGBA",(2160,2700)))
            self.names=[]
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,name,**kw):
            self.names.append(name)
            return self.impl.text(xy,name,**kw)
    for language,expected in (("es","ESTADOS UNIDOS"),("en","UNITED STATES")):
        painter=Probe()
        assert focus_label(painter,tmp_path,2160,2700,35,-115,1,_font,language=language)[2]
        assert painter.names==[expected]



def test_requested_caribbean_city_filter_all_scales():
    from android_editorial_labels import display_rows
    rows=[(name,18,-70,100000,code,"01",feature,3) for name,code,feature in
          (("Santo Domingo","DO","PPLC"),("La Romana","DO","PPLA"),
           ("San Juan","PR","PPLC"),("Ponce","PR","PPLA"),
           ("Port-au-Prince","HT","PPLC"),("Kingston","JM","PPLC"))]
    for span in (250,900,1600,3500,6000,8500):
        assert {r[0] for r in display_rows(rows,18,-69,span)}=={"Santo Domingo","San Juan"}


def test_dominican_label_prefers_northeast_without_foreign_overlap(tmp_path):
    from android_territory import _path,_init,country_label_guard
    from android_editorial_labels import draw_labels,spans
    from shapely.geometry import box
    from shapely import wkb
    from PIL import Image,ImageDraw
    db=_path(tmp_path);db.parent.mkdir()
    lat,lon=18.60650,-68.89560
    with sqlite3.connect(db) as con:
        _init(con)
        for code,name,poly in (("DOM","República Dominicana",box(-71.7,18,-68.4,19.8)),
                              ("HTI","Haití",box(-74.2,18,-71.7,19.8)),
                              ("PRI","Puerto Rico",box(-67.3,17.95,-65.6,18.55))):
            con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                        (0,code,name,*poly.bounds,poly.area,wkb.dumps(poly)))
    class Probe:
        def __init__(self):
            self.impl=ImageDraw.Draw(Image.new("RGBA",(2160,2700)))
            self.boxes={}
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,name,**kw):
            self.boxes[name]=self.impl.textbbox(xy,name,font=kw["font"],stroke_width=kw.get("stroke_width",0))
            return self.impl.text(xy,name,**kw)
    p=Probe()
    draw_labels(p,tmp_path,2160,2700,lat,lon,2800,countries_only=True)
    assert {"REPÚBLICA DOMINICANA","HAITÍ","PUERTO RICO"}<=set(p.boxes)
    b=p.boxes["REPÚBLICA DOMINICANA"]
    ls,os=spans(lat,2160,2700,2800)
    country_x=(.5+(-70.05-lon)/os)*2160
    country_y=(.5-(18.9-lat)/ls)*2700
    assert (b[0]+b[2])/2>=country_x-3 and (b[1]+b[3])/2<country_y+3,b
    assert country_label_guard(tmp_path,2160,2700,lat,lon,2800)("DOM",b)



def test_hidden_caribbean_labels_all_modes_and_scales(tmp_path,monkeypatch):
    import android_territory as territory
    from android_editorial_labels import draw_labels,hidden_area,show_country_area,area_font_ratio,display_rows
    from PIL import Image,ImageDraw
    excluded=[("VGB","Islas Vírgenes Británicas","British Virgin Islands"),
              ("AIA","Anguila","Anguilla"),("MSR","Montserrat","Montserrat"),
              ("ATG","Antigua y Barbuda","Antigua and Barbuda"),
              ("VCT","San Vicente y las Granadinas","Saint Vincent and the Grenadines"),
              ("LCA","Santa Lucía","Saint Lucia"),("BRB","Barbados","Barbados"),
              ("CUW","Curazao","Curaçao"),("BJN","Bajo Nuevo","Bajo Nuevo Bank")]
    for code,es,en in excluded:
        assert hidden_area(es,code) and hidden_area(en,code)
        for span in (250,900,1200,3500,6000,8500):
            assert not show_country_area(es,code,((18,-66),),span)
    assert not hidden_area("Isla Serranilla","SER")
    assert area_font_ratio("Puerto Rico",.01,1000,8500)==.017
    areas=[(1,es,code,((18,-66),)) for code,es,en in excluded]
    monkeypatch.setattr(territory,"area_label_candidates",lambda *args:areas if args[-1]==0 else [])
    monkeypatch.setattr(territory,"territory",lambda *args:("Anguila","","AIA"))
    import android_editorial_labels as editorial
    monkeypatch.setattr(editorial,"visible_rows",lambda *args:[])
    class Probe:
        def __init__(self):
            self.impl=ImageDraw.Draw(Image.new("RGBA",(2160,2700)))
            self.names=[]
        def __getattr__(self,k): return getattr(self.impl,k)
        def text(self,xy,name,**kw):
            self.names.append(name)
            return self.impl.text(xy,name,**kw)
    for only in (False,True):
        for language in ("es","en"):
            for span in (250,3500,8500):
                p=Probe()
                draw_labels(p,tmp_path,2160,2700,18,-66,span,countries_only=only,language=language)
                assert p.names==[]
    rows=[("Bridgetown",13,-59,1000,"BB","00","PPLC",3),
          ("Castries",14,-61,1000,"LC","00","PPLC",3)]
    assert display_rows(rows,14,-60,250)==[]



def test_country_label_center_rejects_far_ocean_even_if_edge_touches(tmp_path):
    from android_territory import _path,_init,country_label_guard,country_center_near
    from android_editorial_labels import spans
    from shapely.geometry import box
    from shapely import wkb
    db=_path(tmp_path);db.parent.mkdir()
    lat,lon=9.486,-84.231
    w,h=2160,2700
    span=6000
    ls,os=spans(lat,w,h,span)
    with sqlite3.connect(db) as con:
        _init(con)
        poly=box(lon-.1,lat-.5,lon+.5,lat+.5)
        con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                    (0,"CRI","Costa Rica",*poly.bounds,poly.area,wkb.dumps(poly)))
    guard=country_label_guard(tmp_path,w,h,lat,lon,span)
    coast=w/2-.1*w/os
    far=(coast-200,h/2-10,coast,h/2+10)
    assert guard("CRI",far)
    assert guard.proximity("CRI",far,w*.022)[0]<1
    assert not country_center_near(guard,"CRI",far,w)[0]
    close=(coast-35,h/2-10,coast+5,h/2+10)
    assert country_center_near(guard,"CRI",close,w)[0]



def test_new_hidden_labels_and_country_font_priority():
    from android_editorial_labels import hidden_area,show_editorial_city,area_font_ratio
    for name in ("Base naval de la bahía de Guantánamo","Guantanamo Bay Naval Base",
                 "Islas ultramarinas de Estados Unidos","United States Minor Outlying Islands"):
        assert hidden_area(name,"")
    assert not hidden_area("Estados Unidos","USA")
    assert not hidden_area("Cuba","CUB")
    for span in (250,3500,8500):
        assert show_editorial_city(("Tegucigalpa",14,-87,1000000,"HN","00","PPLC",3),span)
        assert area_font_ratio("República Dominicana",.01,1000,span)==.017


def test_costa_rica_northwest_preference_not_distant_island(tmp_path):
    from android_territory import _init,_path,country_label_guard
    from android_editorial_labels import draw_labels
    from shapely.geometry import box
    from shapely import wkb
    from PIL import Image,ImageDraw
    db=_path(tmp_path);db.parent.mkdir()
    lat,lon=9.486,-84.231
    with sqlite3.connect(db) as con:
        _init(con)
        for code,name,poly in (
            ("CRI","Costa Rica",box(-85.8,8.7,-83,10.5)),
            ("CRI","Costa Rica",box(-87.1,5.4,-87,5.5)),
            ("NIC","Nicaragua",box(-86,10.6,-83.1,13)),
            ("PAN","Panamá",box(-82.9,7,-79,9.9))):
            con.execute("INSERT INTO areas VALUES(?,?,?,?,?,?,?,?,?)",
                        (0,code,name,*poly.bounds,poly.area,wkb.dumps(poly)))
    class Probe:
        def __init__(self):
            self.impl=ImageDraw.Draw(Image.new("RGBA",(2160,2700)))
            self.boxes={}
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,name,**kw):
            self.boxes[name]=self.impl.textbbox(xy,name,font=kw["font"],stroke_width=kw.get("stroke_width",0))
            return self.impl.text(xy,name,**kw)
    for span in (6000,8500):
        probe=Probe()
        draw_labels(probe,tmp_path,2160,2700,lat,lon,span,epicenter_scale=1.5,countries_only=True)
        b=probe.boxes["COSTA RICA"]
        x,y=(b[0]+b[2])/2,(b[1]+b[3])/2
        assert x<1080 and y<1350,b
        assert ((x-1080)**2+(y-1350)**2)**.5<2160*.12,b
        assert country_label_guard(tmp_path,2160,2700,lat,lon,span)("CRI",b)



def test_central_america_only_national_capitals_all_views():
    from android_editorial_labels import CENTRAL_CAPITALS,show_editorial_city,area_font_ratio
    for span in (250,450,900,1200,1600,2200,2800,3500,6000,8500):
        for code,name in CENTRAL_CAPITALS.items():
            assert show_editorial_city((name,10,-84,100000,""+code,"01","PPLC",3),span)
            assert not show_editorial_city(("Other city",10,-84,999999,code,"01","PPLA",4),span)
            assert not show_editorial_city(("Other town",10,-84,999999,code,"01","PPL",4),span)
        for name in ("Costa Rica","Honduras","Panamá","Guatemala","El Salvador","Nicaragua","Belice"):
            assert area_font_ratio(name,.001,1000,span)==.017
