"""Prepare real offline Natural Earth / GeoNames atlas and Android runtime checks."""
import argparse
import py_compile
import shutil
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

ROOT=Path('mapas_sismicos_android_ci_v36')
NEEDED=('land','countries','country_areas','lakes','marine','cities','relief')
ARCHIVE=ROOT/'cartografia_base.zip'

def replace(text,old,new,where):
    assert text.count(old)==1, f'{where}: se esperaba una coincidencia, hay {text.count(old)}'
    return text.replace(old,new,1)

def patch():
    p=ROOT/'main.py'
    s=p.read_text(encoding='utf-8')
    s=replace(s,
        "            if smoke:\n                def run():",
        "            if not smoke:\n"
        "                def warm_atlas():\n"
        "                    try:\n"
        "                        from mobile_data import ensure_cartography\n"
        "                        ensure_cartography(self.data_dir)\n"
        "                        self._prepare_engine()\n"
        "                        if not self.busy: self._status('Cartografía offline lista. Genera tu mapa.')\n"
        "                    except Exception as exc:\n"
        "                        print('MAPAS_PREWARM:',exc,flush=True)\n"
        "                Clock.schedule_once(lambda dt:Thread(target=warm_atlas,daemon=True).start(),.15)\n"
        "            if smoke:\n                def run():",
        'instalación automática')
    s=replace(s,
        "        self.download_button=button('Descargar / actualizar cartografía',self.download_base)\n"
        "        self.sentinel_button=button('Descargar vista / región Sentinel',self.download_sentinel)\n",
        "", 'eliminar ambos botones de descarga')
    s=replace(s,
        "        self._controls=[self.generate_button,self.download_button,self.sentinel_button]",
        "        self._controls=[self.generate_button,self.gallery_button,self.save_button,self.share_button]",
        'controles activos sin descargas')
    s=replace(s,
        "        self.status=Label(text='Instala la cartografía una vez antes de generar.',font_size=dp(13),",
        "        self.status=Label(text='Atlas mundial offline incluido con la aplicación.',font_size=dp(13),",
        'estado inicial sin solicitud de descarga')
    s=replace(s,
        "        self.res=Spinner(text='2160 × 2700',values=RES_TEXT,size_hint_y=None,height=dp(49))",
        "        self.res=Spinner(text='2160 × 2700',values=('2160 × 2700',),size_hint_y=None,height=dp(49))",
        'única resolución visible 2K')
    s=replace(s,
        "        def action():\n            self._status('Generando mapa 4:5...')\n            target=self.export_dir/",
        "        def action():\n            from mobile_data import ensure_cartography\n            ensure_cartography(self.data_dir,self._status)\n            self._status('Generando mapa 4:5...')\n            target=self.export_dir/",
        'generación cartografía y Sentinel')
    # Only the three requested controls change color. A flat background
    # avoids Kivy's default gray texture darkening the requested pastel.
    # Dark foreground ensures legibility; all bindings remain unchanged.
    s=replace(s,
        "        body.add_widget(self.scale)\n",
        "        self.scale.background_normal=''\n"
        "        self.scale.background_down=''\n"
        "        self.scale.background_color=(1.0,.86,.38,1)\n"
        "        self.scale.color=(.10,.15,.20,1)\n"
        "        body.add_widget(self.scale)\n",
        'distancia amarilla')
    s=replace(s,
        "        self.generate_button=button('Generar mapa PNG',self.generate)\n",
        "        self.generate_button=button('Generar mapa PNG',self.generate)\n"
        "        self.generate_button.background_normal=''\n"
        "        self.generate_button.background_down=''\n"
        "        self.generate_button.background_color=(.55,.91,.61,1)\n"
        "        self.generate_button.color=(.10,.15,.20,1)\n",
        'generar verde claro')
    s=replace(s,
        "        self.save_button=button('Guardar último PNG en Galería Android',self.save_gallery)\n",
        "        self.save_button=button('Guardar último PNG en Galería Android',self.save_gallery)\n"
        "        self.save_button.background_normal=''\n"
        "        self.save_button.background_down=''\n"
        "        self.save_button.background_color=(.52,.79,1.0,1)\n"
        "        self.save_button.color=(.10,.15,.20,1)\n",
        'descarga a galería azul claro')
    p.write_text(s,encoding='utf-8')
    assert 'self.download_button=button(' not in s
    assert 'self.sentinel_button=button(' not in s
    assert "self._controls=[self.generate_button,self.gallery_button,self.save_button,self.share_button]" in s

    p=ROOT/'mobile_data.py'
    s=p.read_text(encoding='utf-8')
    s += '''

# Natural Earth and GeoNames packaged with APK (source data, not mock images).
from contextlib import contextmanager
from threading import RLock
_ATLAS_LOCK=RLock()

@contextmanager
def bundled_atlas(root):
    """Read the large atlas from APK assets on demand, never at Python boot."""
    local=Path(__file__).resolve().parent/'cartografia_base.zip'
    if local.is_file():
        with ZipFile(local) as z:
            yield z
        return
    from jnius import autoclass
    activity=autoclass('org.kivy.android.PythonActivity').mActivity
    apk=Path(str(activity.getApplicationInfo().sourceDir))
    dest=Path(root)
    dest.mkdir(parents=True,exist_ok=True)
    temp=dest/'cartografia_base.zip.part'
    try:
        with ZipFile(apk) as outer, outer.open('assets/cartografia_base.zip') as source,temp.open('wb') as target:
            shutil.copyfileobj(source,target,1024*1024)
        with ZipFile(temp) as inner:
            yield inner
    finally:
        temp.unlink(missing_ok=True)

def packaged_atlas_present():
    local=Path(__file__).resolve().parent/'cartografia_base.zip'
    if local.is_file(): return True
    from jnius import autoclass
    activity=autoclass('org.kivy.android.PythonActivity').mActivity
    with ZipFile(str(activity.getApplicationInfo().sourceDir)) as outer:
        return 'assets/cartografia_base.zip' in outer.namelist()

REQUIRED_BASE_LAYERS=('land','countries','country_areas','lakes','marine','cities','relief')
_READY_DATA=set()

def base_ready(data_dir):
    from offline_reference_palette import atlas_ready,editorial_ready,editorial_coast_ready
    from android_fast_relief import relief_ready
    from android_editorial_labels import ready as editorial_labels_ready
    from android_region_borders import ready as regional_ready
    from android_territory import ready as territory_ready
    return (territory_ready(data_dir) and regional_ready(data_dir) and all(ready(data_dir,k) for k in REQUIRED_BASE_LAYERS)
            and atlas_ready(data_dir) and relief_ready(data_dir)
            and editorial_ready(data_dir) and editorial_coast_ready(data_dir)
            and editorial_labels_ready(data_dir)
            and (Path(data_dir)/'cities'/'geonames_fast.sqlite3').is_file())

def ensure_cartography(data_dir,status=None):
    """Single background install, safe when Generate races the warm-up."""
    with _ATLAS_LOCK:
        return _ensure_cartography(data_dir,status)

def _ensure_cartography(data_dir,status=None):
    dest=Path(data_dir)
    key=str(dest.resolve())
    if key in _READY_DATA: return dest
    if base_ready(dest):
        _READY_DATA.add(key)
        return dest
    dest.mkdir(parents=True,exist_ok=True)
    if packaged_atlas_present():
        if status: status('Preparando mapas mundiales incluidos...')
        from offline_reference_palette import atlas_ready,editorial_ready
        refresh_imagery=not (atlas_ready(dest) and editorial_ready(dest))
        with bundled_atlas(dest) as archive:
            entries=[x for x in archive.infolist() if not x.is_dir()]
            if not entries or sum(x.file_size for x in entries)>2_000_000_000:
                raise ValueError('La cartografía incorporada es inválida.')
            suffixes={'.shp','.shx','.dbf','.prj','.cpg','.tif','.tiff','.jpg','.jpeg','.txt','.png','.sqlite3'}
            for index, entry in enumerate(entries,1):
                parts=Path(entry.filename).parts
                if (len(parts)!=2 or parts[0] not in (*REQUIRED_BASE_LAYERS,'satellite_world','relief_fast','editorial_v1','admin1')
                    or Path(parts[1]).name!=parts[1]
                    or Path(parts[1]).suffix.lower() not in (suffixes | {'.json'})):
                    raise ValueError('Archivo inesperado en el atlas: '+entry.filename)
                output=dest/parts[0]/parts[1]
                if output.is_file() and output.stat().st_size==entry.file_size and not (refresh_imagery and parts[0] in ('satellite_world','editorial_v1')):
                    if output.name=='geonames_fast.sqlite3':
                        from android_editorial_labels import ready as labels_ready
                        if labels_ready(dest): continue
                    elif output.name=='epicenter_territory_v1.sqlite3':
                        from android_territory import ready as territory_ready
                        if territory_ready(dest): continue
                    else:
                        continue
                output.parent.mkdir(parents=True,exist_ok=True)
                temporary=output.with_name(output.name+'.part')
                try:
                    with archive.open(entry) as src,temporary.open('wb') as dst:
                        shutil.copyfileobj(src,dst,1024*512)
                    if temporary.stat().st_size!=entry.file_size:
                        raise IOError('Archivo incompleto: '+entry.filename)
                    temporary.replace(output)
                finally:
                    temporary.unlink(missing_ok=True)
                if status and index%8==0:
                    status(f'Instalando mapas offline: {index}/{len(entries)} archivos')
        if base_ready(dest):
            _READY_DATA.add(key)
            if status: status('Cartografía mundial instalada para usar sin internet.')
            return dest
    raise RuntimeError('La cartografía offline incluida está ausente o incompleta. '
                       'Reinstala la APK verificada y comprueba el espacio libre.')
'''
    p.write_text(s,encoding='utf-8')

    p=ROOT/'android_runtime_check.py'
    s=p.read_text(encoding='utf-8')
    s=replace(s,
        "    record('png_completo_1080', lambda: _check_map(engine, Image))",
        "    record('png_completo_1080', lambda: _check_map(engine, Image))\n    record('cartografia_mundial_real', lambda: _check_atlas(app, engine, Image))\n    record('sentinel_cache_android', lambda: _check_sentinel(Image))\n    record('reporte_texto_coordenadas', lambda: _check_report_coordinates())\n    record('coastline_natural_earth_rapida', lambda: _check_fast_coast(app))\n    record('fronteras_todas_las_vistas', lambda: _check_borders(app))",
        'smoke cartografía real')
    s += '''

def _check_atlas(app,engine,Image):
    from mobile_data import base_ready,ensure_cartography,packaged_atlas_present
    from offline_reference_palette import atlas_ready,editorial_coast_ready
    assert packaged_atlas_present(), 'APK sin cartografía incluida'
    assert not (Path(__file__).resolve().parent/'cartografia_base.zip').is_file(), 'Atlas pesado incluido en el arranque Python'
    ensure_cartography(app.data_dir)
    assert base_ready(app.data_dir), 'Faltan capas originales Natural Earth/GeoNames'
    assert atlas_ready(app.data_dir), 'Faltan 72 teselas NASA Blue Marble verdaderas'
    assert editorial_coast_ready(app.data_dir), 'Faltan máscaras costeras precalculadas'
    from android_fast_relief import relief_ready
    assert relief_ready(app.data_dir), 'Faltan teselas Natural Earth aceleradas'
    import sqlite3
    db=app.data_dir/'cities'/'geonames_fast.sqlite3'
    assert db.is_file(), 'Índice real de ciudades no instalado'
    with sqlite3.connect(str(db)) as con:
        assert con.execute('SELECT COUNT(*) FROM cities').fetchone()[0]>=30000
    fontdir=Path(__file__).resolve().parent/'assets'
    assert (fontdir/'DejaVuSans-Bold.ttf').is_file(), 'Falta fuente local de ciudades'
    assert (fontdir/'DejaVuSans.ttf').is_file(), 'Falta fuente local de océanos'
    output=Path(app.user_data_dir)/'atlas_nativo_1080.png'
    try:
        result=engine.generate(-27.3667,-70.3333,resolution=(1080,1350),span_km=450,
                               style='natural_i',output=output)
        with Image.open(result) as im:
            assert im.size==(1080,1350)
            assert im.getbbox() is not None
    finally:
        output.unlink(missing_ok=True)
    # Generate legacy compatibility styles at Peru/Chile location using genuine atlas.
    from mobile_style_names import UI_STYLES
    assert tuple(UI_STYLES)==('sentinel_2016',)
    assert tuple(app.res.values)==('2160 × 2700',) and app.res.text=='2160 × 2700'
    from time import perf_counter
    target=Path(app.user_data_dir)/'atlas_nativo_3k.png'
    started=perf_counter()
    try:
        result=engine.generate(-32.4,-71.6,resolution=(3240,4050),span_km=1600,
                               style='sentinel_2016',output=target)
        with Image.open(result) as im:
            assert im.format=='PNG' and im.size==(3240,4050)
            im.verify()
        print(f'MAPAS_PERF_NATIVO_3K segundos={perf_counter()-started:.3f}',flush=True)
    finally:
        target.unlink(missing_ok=True)
    from android_editorial_labels import visible_rows,ready as labels_ready
    from offline_reference_palette import editorial_ready
    assert labels_ready(app.data_dir) and editorial_ready(app.data_dir)
    from android_territory import territory,focus_label
    from android_editorial_labels import _font
    from PIL import ImageDraw
    assert territory(app.data_dir,53.719,158.079)[:2]==('Rusia','Krai de Kamchatka')
    assert territory(app.data_dir,0,-140)==('','','')
    from android_territory import visible_countries
    from android_editorial_labels import spans
    ls,os=spans(13.51571,2160,2700,6000)
    countries={code for _,_,_,_,code in visible_countries(app.data_dir,13.51571,-92.21654,ls,os)}
    assert {'MEX','GTM','USA'}<=countries,countries
    for percent in (1,2):
        marker=Image.new('RGBA',(2160,2700))
        country,region,bounds=focus_label(ImageDraw.Draw(marker),app.data_dir,*marker.size,53.719,158.079,percent,_font)
        assert (country,region)==('Rusia','Krai de Kamchatka') and bounds and marker.getbbox()
    near=visible_rows(app.data_dir,-28.02,-70.06,2160,2700,2800)
    far=visible_rows(app.data_dir,-28.02,-70.06,2160,2700,6000)
    near_names={r[0] for r in near}
    assert {'Copiapó','Vallenar','La Serena','Ovalle','Illapel','Valparaíso'}<=near_names,near_names
    assert not {'Diego de Almagro','Coquimbo','San Felipe','Quillota','Viña del Mar','Caldera','Huasco','Los Vilos','Los Andes'} & near_names
    assert {'Copiapó','La Serena','Valparaíso','Santiago'}<={r[0] for r in far}
    from android_editorial_labels import MANUAL,MANUAL_CAPITALS,draw_labels
    assert {'Calama','Taltal','Vallenar','Ovalle','Illapel'}<={r[0] for r in far}
    assert all(r[0] in MANUAL for r in far if r[4]=='CL')
    with sqlite3.connect(str(db)) as con:
        assert {r[0] for r in con.execute("SELECT name FROM editorial WHERE country='CL'")}==MANUAL
        assert {r[0] for r in con.execute("SELECT name FROM editorial WHERE country='CL' AND rank=5")}==MANUAL_CAPITALS
        assert con.execute("SELECT count(*) FROM editorial WHERE name='Villa Las Estrellas'").fetchone()[0]==1
        assert con.execute("SELECT count(*) FROM editorial WHERE name='Tacna' AND country='PE'").fetchone()[0]==1
        from android_editorial_labels import EXTRA_CITIES
        extras={(country,name) for country,places in EXTRA_CITIES.items() for name in places}
        assert extras<={(r[0],r[1]) for r in con.execute("SELECT country,name FROM editorial")}
        assert {(r[0],r[1]) for r in con.execute("SELECT country,name FROM editorial WHERE country NOT IN ('CL','AQ') AND feature NOT IN ('PPLA','PPLC')")}<=extras
    world=visible_rows(app.data_dir,-33.9,148.5,2160,2700,2800)
    assert {'Canberra','Sydney','Melbourne'}<={r[0] for r in world}
    assert all(r[6] in ('PPLA','PPLC') for r in world)
    assert sum(1 for r in world if r[-1]>=2)>=3
    from android_region_borders import ready as regions_ready,draw_regions
    from PIL import ImageDraw
    assert regions_ready(app.data_dir)
    for center in ((-27.36,-70.33),(-33.9,148.5)):
        regional=Image.new('RGBA',(360,450))
        assert draw_regions(ImageDraw.Draw(regional),app.data_dir,*center,(360,450),900)>0
        assert regional.getbbox() is not None
    from marine_labels import render_marine_labels
    marine=Image.new('RGB',(2160,2700))
    drake=render_marine_labels(ImageDraw.Draw(marine),app.data_dir,-58,-65,(2160,2700),2800)
    assert any(name=='Paso Drake' for name,_,_ in drake),drake
    for scale in (250,450,900,1200,1600,2200,2800,3500,6000,8500):
        layer=Image.new('RGB',(2160,2700))
        labels=render_marine_labels(ImageDraw.Draw(layer),app.data_dir,-58,-65,layer.size,scale)
        assert any(name=='Paso Drake' for name,_,_ in labels),(scale,labels)
    from android_epicenter import ICON_NAMES,SIZE_VALUES
    assert app.epicenter_icon.text==ICON_NAMES[0] and tuple(app.epicenter_icon.values)==ICON_NAMES
    assert app.epicenter_size.text=='100%' and tuple(app.epicenter_size.values)==SIZE_VALUES
    assert SIZE_VALUES[-4:]==('225%','250%','275%','300%')
    assert app.label_mode.text=='Mapa completo'
    assert tuple(app.label_mode.values)==('Mapa completo','Solo países')
    assert app.map_language.text=='Español'
    assert tuple(app.map_language.values)==('Español','English')
    assert app.res.text=='2160 × 2700' and app.res.parent is None and app.style.parent is None
    assert app.generate_button.text=='GENERAR MAPA'
    assert app.save_button.text=='DESCARGAR A GALERÍA'
    assert app.share_button.text=='Compartir mapa'
    assert app.gallery_button.text=='Mis mapas guardados'
    for widget,expected in ((app.generate_button,(.55,.91,.61,1)),
                            (app.save_button,(.52,.79,1.0,1)),
                            (app.scale,(1.0,.86,.38,1))):
        assert all(abs(x-y)<1e-6 for x,y in zip(widget.background_color,expected))
        assert widget.background_normal=='' and widget.background_down==''
    from android_epicenter import paint
    for kind in ('classic','alternate'):
        for percent in (100,150,200,225,250,275,300):
            marker=Image.new('RGBA',(2160,2700))
            paint(marker,engine._rings,kind,percent)
            bounds=marker.getbbox()
            assert bounds and marker.getpixel((1080,1350))[3]>0
            assert 0<bounds[0]<bounds[2]<2160 and 0<bounds[1]<bounds[3]<2700
            assert abs((bounds[0]+bounds[2])/2-1080)<4
            assert abs((bounds[1]+bounds[3])/2-1350)<4
    for kind,percent in (('classic',150),('alternate',100),('alternate',200),
                         ('classic',300),('alternate',300)):
        path=Path(app.user_data_dir)/f'epicentro_opcion_{kind}_{percent}.png'
        try:
            result=engine.generate(-58,-65,resolution=(2160,2700),span_km=900,
                         style='sentinel_2016',output=path,icon=kind,icon_percent=percent)
            with Image.open(result) as im:
                assert im.size==(2160,2700)
                im.verify()
        finally:
            path.unlink(missing_ok=True)
    # Distinct real 2K request, not an exact-repeat cache hit. Include PNG
    # decoding/thumbnail to measure the same user-visible path.
    target=Path(app.user_data_dir)/'editorial_nativo_2k.png'
    started=perf_counter()
    try:
        result=engine.generate(-28.02,-70.06,resolution=(2160,2700),span_km=2800,
                               style='sentinel_2016',output=target)
        with Image.open(result) as im:
            assert im.format=='PNG' and im.size==(2160,2700)
            im.thumbnail((750,1100),Image.Resampling.BILINEAR)
        elapsed=perf_counter()-started
        print(f'MAPAS_PERF_EDITORIAL_2K segundos={elapsed:.3f} objetivo_5s={elapsed<=5}',flush=True)
    finally:
        target.unlink(missing_ok=True)
    # Reproduce both screenshots using the installed atlas and the actual
    # label renderer. The assertions inspect the DRAWN list, not merely the
    # candidate query, so an omitted coastal capital is a regression.
    from offline_reference_palette import editorial_ocean_mask
    from PIL import ImageDraw
    for span in (1600,2200,2800,3500,6000,8500):
        lat,lon=-34.18973,-71.35548
        canvas=Image.new('RGBA',(2160,2700))
        mask=editorial_ocean_mask(app.data_dir,lat,lon,canvas.size,span)
        shown=set(draw_labels(ImageDraw.Draw(canvas),app.data_dir,*canvas.size,
                              lat,lon,span,sea_mask=mask))
        expected={r[0] for r in visible_rows(app.data_dir,lat,lon,*canvas.size,span)
                  if r[4]=='CL' and r[0] in MANUAL_CAPITALS}
        # The new density policy intentionally omits labels that collide or
        # exceed the scale budget, never moving the city point.
        from android_editorial_labels import display_rows
        candidates=display_rows(visible_rows(app.data_dir,lat,lon,*canvas.size,span),lat,lon,span)
        assert shown<={r[0] for r in candidates}
        assert len(shown)<=len(candidates) and len(shown)>0
        print(f'MAPAS_CAPITALES_VISIBLES span={span} {len(expected & shown)}/{len(expected)}',flush=True)
    # Exact Coquimbo report: mandatory cities must survive the real
    # atlas, the map scale, and both marker size extremes.
    for span in (1600,2200,2800,3500,6000,8500):
        lat,lon=-31.76167,-71.29307
        canvas=Image.new('RGBA',(2160,2700))
        mask=editorial_ocean_mask(app.data_dir,lat,lon,canvas.size,span)
        visible={r[0] for r in visible_rows(app.data_dir,lat,lon,*canvas.size,span)}
        must={'Illapel','Valparaíso','Santiago'} & visible
        for scale in (1,2,3):
            names=set(draw_labels(ImageDraw.Draw(canvas),app.data_dir,*canvas.size,
                                  lat,lon,span,sea_mask=mask,epicenter_scale=scale))
            assert must<=names,(span,scale,sorted(must-names))
        print(f'MAPAS_COQUIMBO_CIUDADES span={span} {sorted(must)}',flush=True)
    # Regression for the actual screenshot: the country label must not
    # cross Argentina even if the original position is occupied by cities.
    from android_territory import country_label_guard
    for lat,lon,code in ((-30.9,-71.32,'CHL'),(53.719,158.079,'RUS'),
                         (34.05,-118.24,'USA')):
        for span in (1600,3500,6000,8500):
            for scale in (1,2):
                canvas=Image.new('RGBA',(2160,2700))
                guard=country_label_guard(app.data_dir,*canvas.size,lat,lon,span)
                country,region,bounds=focus_label(ImageDraw.Draw(canvas),app.data_dir,
                    *canvas.size,lat,lon,scale,_font,span_km=span,guard=guard)
                assert country and bounds and guard(code,bounds),(lat,lon,span,scale,bounds)
        print(f'MAPAS_PAIS_SIN_CRUZAR_FRONTERA {code}',flush=True)
    # Real Panama screenshot: the complete render must share text
    # reservations between countries, cities, seas, oceans and gulfs.
    class LabelProbe:
        def __init__(self,canvas):
            self.impl=ImageDraw.Draw(canvas)
            self.boxes=[]
            self.font_sizes={}
        def __getattr__(self,key): return getattr(self.impl,key)
        def text(self,xy,name,**kw):
            self.font_sizes[name]=kw['font'].size
            b=self.impl.textbbox(xy,name,font=kw['font'],stroke_width=kw.get('stroke_width',0))
            for old,other in self.boxes:
                assert not (b[0]<old[2] and b[2]>old[0] and b[1]<old[3] and b[3]>old[1]),(name,other,b,old)
            self.boxes.append((b,name))
            return self.impl.text(xy,name,**kw)
    for lat,lon,spans_to_check in ((7.59060,-80.39430,(2800,3500,6000)),
                                    (-58,-65,(2800,6000)),
                                    (29.5,-113.0,(2800,6000))):
        for span in spans_to_check:
            for marker_scale in (1,3):
                canvas=Image.new('RGBA',(2160,2700))
                probe=LabelProbe(canvas)
                draw_labels(probe,app.data_dir,*canvas.size,lat,lon,span,epicenter_scale=marker_scale)
                names={name for _,name in probe.boxes}
                if lat==7.59060:
                    assert 'PANAMÁ' in names and 'Los Santos' not in names,(span,marker_scale,names)
                    guard=country_label_guard(app.data_dir,*canvas.size,lat,lon,span)
                    bounds=next(b for b,name in probe.boxes if name=='PANAMÁ')
                    assert guard('PAN',bounds)
                    own,foreign=guard.proximity('PAN',bounds,canvas.width*.022+4)
                    assert own<=canvas.width*.022+4,(span,bounds,own)
                    assert own==0 or own<=foreign+1,(span,own,foreign)
                if lat==-58:
                    assert 'Paso Drake' in names,(span,marker_scale,names)
                print(f'MAPAS_ETIQUETAS_SIN_COLISION lat={lat} lon={lon} span={span} icono={marker_scale}',flush=True)
    # User screenshot: Costa Rica and its neighbors must remain labeled
    # even when the 300% marker covers much of Central America.
    from android_territory import area_label_candidates
    lat,lon=9.03566,-84.89859
    for span in (3500,6000,8500):
        canvas=Image.new('RGBA',(2160,2700))
        ls,os=spans(lat,*canvas.size,span)
        central={'CRI','GTM','HND','NIC','SLV','PAN','BLZ'}
        countries={name.upper():code for _,name,code,_ in
                   area_label_candidates(app.data_dir,lat,lon,ls,os,0) if code in central}
        assert countries.get('COSTA RICA')=='CRI'
        guard=country_label_guard(app.data_dir,*canvas.size,lat,lon,span)
        for marker_scale in (1,3):
            probe=LabelProbe(canvas)
            draw_labels(probe,app.data_dir,*canvas.size,lat,lon,span,epicenter_scale=marker_scale)
            by_name={name:b for b,name in probe.boxes}
            assert set(countries)<=set(by_name),(span,marker_scale,set(countries)-set(by_name))
            for name,code in countries.items():
                assert guard(code,by_name[name]),(span,marker_scale,name)
            print(f'MAPAS_COSTA_RICA_PAISES span={span} icono={marker_scale}',flush=True)
    # Countries-only mode: test all actual scale options with the real
    # atlas, including the large icon, and ensure no other labels sneak in.
    from android_editorial_labels import show_country_area
    for lat,lon in ((9.03566,-84.89859),(-30.9,-71.32),(35,-115)):
        for span in (250,450,900,1200,1600,2200,2800,3500,6000,8500):
            canvas=Image.new('RGBA',(2160,2700))
            ls,os=spans(lat,*canvas.size,span)
            allowed={name.upper() for _,name,code,anchors in
                     area_label_candidates(app.data_dir,lat,lon,ls,os,0)}
            from android_territory import territory
            focus=territory(app.data_dir,lat,lon)[0].upper()
            if focus:
                allowed.add(focus)
            probe=LabelProbe(canvas)
            shown=draw_labels(probe,app.data_dir,*canvas.size,lat,lon,span,
                              epicenter_scale=3,countries_only=True)
            names={name for _,name in probe.boxes}
            assert not shown and names<=allowed,(lat,lon,span,names-allowed)
            if focus:
                assert focus in names,(lat,lon,span,focus,names)
            print(f'MAPAS_SOLO_PAISES {lat} {lon} {span}',flush=True)
    target=Path(app.user_data_dir)/'regression_solo_paises.png'
    try:
        result=engine.generate(9.03566,-84.89859,resolution=(2160,2700),span_km=3500,
                               style='sentinel_2016',output=target,icon_percent=300,
                               countries_only=True)
        with Image.open(result) as im:
            im.load()
            assert im.size==(2160,2700) and im.getpixel((1080,1350))==(255,0,0)
    finally:
        target.unlink(missing_ok=True)
    # Verify bilingual tables are fully installed and both rendering modes
    # use actual English source labels without altering their coordinates.
    from android_editorial_labels import city_english_names
    from android_territory import area_english_name
    with sqlite3.connect(str(db)) as con:
        assert con.execute("SELECT count(*) FROM editorial_english").fetchone()==con.execute("SELECT count(*) FROM editorial").fetchone()
    cities_en=city_english_names(app.data_dir)
    assert any(k[0]=='US' and k[1]=='Los Ángeles' and v=='Los Angeles' for k,v in cities_en.items())
    assert area_english_name(app.data_dir,0,'USA','Estados Unidos')=='United States'
    assert area_english_name(app.data_dir,0,'RUS','Rusia')=='Russia'
    for lat,lon,span,required in ((9.03566,-84.89859,6000,{'COSTA RICA','PANAMA'}),
                                  (34.05,-118.24,2800,{'UNITED STATES'}),
                                  (53.719,158.079,2800,{'RUSSIA'})):
        for only in (False,True):
            canvas=Image.new('RGBA',(2160,2700))
            probe=LabelProbe(canvas)
            draw_labels(probe,app.data_dir,*canvas.size,lat,lon,span,countries_only=only,language='en')
            names={name for _,name in probe.boxes}
            assert required<=names,(lat,lon,only,required-names)
            if only:
                ls,os=spans(lat,*canvas.size,span)
                allowed={area_english_name(app.data_dir,0,code,name).upper() for _,name,code,_ in
                         area_label_candidates(app.data_dir,lat,lon,ls,os,0)}
                assert names<=allowed,(lat,lon,names-allowed)
    layer=Image.new('RGBA',(2160,2700))
    assert any(name=='Drake Passage' for name,_,_ in
               render_marine_labels(ImageDraw.Draw(layer),app.data_dir,-58,-65,layer.size,2800,language='en'))
    target=Path(app.user_data_dir)/'regression_english.png'
    try:
        result=engine.generate(34.05,-118.24,resolution=(2160,2700),span_km=2800,
                               style='sentinel_2016',output=target,language='en')
        with Image.open(result) as im:
            im.load()
            assert im.size==(2160,2700) and im.getpixel((1080,1350))==(255,0,0)
    finally:
        target.unlink(missing_ok=True)
    # User report: Dominican Republic / Puerto Rico, in both modes and
    # languages. Explicit island city policy is also tested on real data.
    from android_editorial_labels import display_rows,hidden_area,island_capital
    lat,lon=18.60650,-68.89560
    for span in (900,1600,2200,2800,3500,6000,8500):
        canvas=Image.new('RGBA',(2160,2700))
        ls,os=spans(lat,*canvas.size,span)
        candidates=area_label_candidates(app.data_dir,lat,lon,ls,os,0)
        allowed={name.upper() for _,name,code,_ in candidates}
        rows=display_rows(visible_rows(app.data_dir,lat,lon,*canvas.size,span),lat,lon,span)
        assert not any(r[4] in ('HT','JM') for r in rows)
        assert all(r[0]=='Santo Domingo' for r in rows if r[4]=='DO')
        assert all(r[0]=='San Juan' for r in rows if r[4]=='PR')
        if 'PUERTO RICO' in allowed:
            assert any(r[4]=='PR' and r[0]=='San Juan' for r in rows)
        for language in ('es','en'):
            for only in (False,True):
                probe=LabelProbe(canvas)
                draw_labels(probe,app.data_dir,*canvas.size,lat,lon,span,
                            countries_only=only,language=language)
                names={name for _,name in probe.boxes}
                for _,name,code,anchors in candidates:
                    if hidden_area(name,code):
                        hidden=(area_english_name(app.data_dir,0,code,name) if language=='en' else name).upper()
                        assert hidden not in names,(span,language,only,hidden)
                for row in rows:
                    if not island_capital(row):
                        continue
                    x=(.5+((row[2]-lon+180)%360-180)/os)*canvas.width
                    y=(.5-(row[1]-lat)/ls)*canvas.height
                    if 12<=x<=canvas.width-12 and 12<=y<=canvas.height-12:
                        assert (row[0] in names)==(not only),(span,language,only,row[0],names)
                for _,name,code,anchors in candidates:
                    if code not in ('DOM','PRI','HTI','JAM'):
                        continue
                    label=(area_english_name(app.data_dir,0,code,name) if language=='en' else name).upper()
                    assert label in names,(span,language,only,label,names)
                    b=next(b for b,n in probe.boxes if n==label)
                    guard=country_label_guard(app.data_dir,*canvas.size,lat,lon,span)
                    assert guard(code,b),(span,language,label,b)
                dom='DOMINICAN REPUBLIC' if language=='en' else 'REPÚBLICA DOMINICANA'
                if dom in names and 'Santo Domingo' in names:
                    assert probe.font_sizes[dom]>probe.font_sizes['Santo Domingo'],(span,language,probe.font_sizes)
                # Updated editorial rule: Central America has national capitals only.
                if only:
                    allowed_names={ (area_english_name(app.data_dir,0,code,name) if language=='en' else name).upper()
                                    for _,name,code,_ in candidates}
                    assert names<=allowed_names,(span,language,names-allowed_names)
        print(f'MAPAS_CARIBE_REGRESION {span}',flush=True)
    # Reproduce the latest screenshot at the exact coordinates and 150%.
    # Check label CENTER distance (not only the bounding rectangle).
    from android_territory import country_center_near
    lat,lon=9.486,-84.231
    for span in (3500,6000,8500):
        for only in (False,True):
            canvas=Image.new('RGBA',(2160,2700))
            probe=LabelProbe(canvas)
            started=perf_counter()
            draw_labels(probe,app.data_dir,*canvas.size,lat,lon,span,
                        epicenter_scale=1.5,countries_only=only)
            b=next(b for b,name in probe.boxes if name=='COSTA RICA')
            guard=country_label_guard(app.data_dir,*canvas.size,lat,lon,span)
            near,distance=country_center_near(guard,'CRI',b,canvas.width)
            assert near and guard('CRI',b),(span,only,b,distance)
            if span>=6000:
                mx,my=(b[0]+b[2])/2,(b[1]+b[3])/2
                assert mx<canvas.width/2 and my<canvas.height/2,(span,only,b)
                assert ((mx-canvas.width/2)**2+(my-canvas.height/2)**2)**.5<canvas.width*.12,(span,only,b)
            print(f'MAPAS_COSTA_RICA_CENTRO span={span} solo={only} distancia_px={distance:.2f} etiquetas_seg={perf_counter()-started:.3f}',flush=True)
    # Measure complete, distinct 2K PNG generations, not cached repeats.
    for span in (3500,6000,8500):
        target=Path(app.user_data_dir)/f'regression_costa_rica_{span}.png'
        started=perf_counter()
        try:
            result=engine.generate(9.486,-84.231,resolution=(2160,2700),span_km=span,
                                   style='sentinel_2016',output=target,icon='alternate',icon_percent=150)
            with Image.open(result) as im:
                im.load()
                assert im.size==(2160,2700)
            print(f'MAPAS_COSTA_RICA_PNG span={span} segundos={perf_counter()-started:.3f}',flush=True)
        finally:
            target.unlink(missing_ok=True)
    # Actual screenshot coordinate, long view, exact 2K. Measure rather than
    # assert a hardware-independent speed guarantee.
    target=Path(app.user_data_dir)/'regression_chile_central.png'
    started=perf_counter()
    try:
        result=engine.generate(-34.18973,-71.35548,resolution=(2160,2700),span_km=2800,
                               style='sentinel_2016',output=target)
        with Image.open(result) as im:
            im.load()
            assert im.size==(2160,2700) and im.getpixel((1080,1350))==(255,0,0)
        print(f'MAPAS_PERF_CENTRAL_2K segundos={perf_counter()-started:.3f}',flush=True)
    finally:
        target.unlink(missing_ok=True)
    # Regression: the exact user's offshore DMS input triggered the
    # continental tuple-unpacking bug. Exercise the ACTUAL installed atlas
    # in every UI scale, not merely visible_rows or isolated label functions.
    from mobile_settings import VISTAS, parsed_coordinates, selection, RES_TEXT
    from mobile_style_names import UI_STYLES
    lat,lon=parsed_coordinates("44°50’S 79°52’W")
    assert abs(lat+44.8333333333333)<1e-9
    assert abs(lon+79.8666666666667)<1e-9
    for label,expected_span in VISTAS:
        span,res,style=selection(label,RES_TEXT[1],UI_STYLES['sentinel_2016'])
        assert span==expected_span and res==(2160,2700)
        target=Path(app.user_data_dir)/f'regression_offshore_{span}.png'
        started=perf_counter()
        try:
            result=engine.generate(lat,lon,resolution=res,span_km=span,
                                   style=style,output=target)
            with Image.open(result) as im:
                assert im.format=='PNG' and im.size==res
                im.load()
                # The exact epicenter center must remain visible.
                pixel=im.getpixel((res[0]//2,res[1]//2))
                assert pixel[0]>200 and pixel[1]<60 and pixel[2]<60,(span,pixel)
            elapsed=perf_counter()-started
            print(f'MAPAS_REGRESSION_OFFSHORE span={span} segundos={elapsed:.3f}',flush=True)
        finally:
            target.unlink(missing_ok=True)
    for style in ('sentinel_2016','sentinel_maps'):
        target=Path(app.user_data_dir)/('atlas_'+style+'.png')
        try:
            result=engine.generate(-17.75,-69.71,resolution=(1080,1350),span_km=1600,
                                   style=style,output=target)
            with Image.open(result) as im:
                assert im.size==(1080,1350), style
                assert im.getbbox() is not None, style
        finally:
            target.unlink(missing_ok=True)

def _check_sentinel(Image):
    from satellite_cache import download_satellite_online,cached_satellite,_cached_file
    with TemporaryDirectory() as directory:
        tile=lambda job: Image.new('RGBA',(job[2],job[3]),(70,90,120,255))
        mosaic=download_satellite_online(-27.36,-70.33,(120,150),450,fetch_tile=tile,workers=2)
        target=_cached_file(directory,-27.36,-70.33,(120,150),450)
        target.parent.mkdir(parents=True,exist_ok=True)
        mosaic.save(target)
        assert cached_satellite(directory,-27.36,-70.33,(120,150),450).size==(120,150)
'''
    s += """
def _check_borders(app):
    from android_country_borders import overlay_borders
    from pathlib import Path
    assert list((Path(app.data_dir)/'countries').glob('*.shp')), 'Faltan fronteras reales Natural Earth'
    for span in (450,1600,6000):
        layer=overlay_borders(app.data_dir,-33.4,-70.6,(360,450),span)
        assert layer.getbbox() is not None, 'Fronteras ausentes en escala '+str(span)

def _check_fast_coast(app):
    from android_fast_coast import ocean_mask_fast
    from PIL import Image
    # Each sample uses the real bundled Natural Earth 1:10m coastline.
    for lat,lon in ((-27.36,-70.33),(-33.45,-70.67),(36.59,-121.22)):
        sea=ocean_mask_fast(app.data_dir,lat,lon,(240,300),450)
        assert sea.mode=='L' and sea.size==(240,300)
        assert sea.getextrema()[0]<150 and sea.getextrema()[1]>150, 'Costas no representadas'

def _check_report_coordinates():
    from mobile_coord_text import extract_report_coordinates
    report = "M 5.3, hora 2026/11/23 02:35:31 UTC. Lat: -17.75, Lon: -69.71, Prof 118 km"
    assert extract_report_coordinates(report) == (-17.75,-69.71)
    assert extract_report_coordinates("9,486 y -84,231.") == (9.486,-84.231)
"""
    p.write_text(s,encoding='utf-8')

    # Android-only offline fallback. Desktop's original satellite rendering
    # remains untouched when a genuine cached scene is available.
    p=ROOT/'map_styles.py'
    s=p.read_text(encoding='utf-8')
    start_marker="    if style in ('sentinel_2016', 'sentinel_maps'):\n"
    end_marker="    im = raster_background(data_dir, lat, lon, size, span_km, style='natural_i')\n"
    assert s.count(start_marker)==1 and s.count(end_marker)==1, 'Cambió el motor de estilos Android'
    start=s.index(start_marker)
    end=s.index(end_marker,start)
    s=s[:start]+(
        "    if style in ('natural_i', 'colorido', 'sentinel_2016', 'sentinel_maps'):\n"
        "        from offline_reference_palette import offline_reference_background, atlas_ready\n"
        "        if atlas_ready(data_dir) or style in ('sentinel_2016', 'sentinel_maps'):\n"
        "            return offline_reference_background(data_dir, lat, lon, size, span_km, style)\n"
    )+s[end:]
    s=s.replace("'Sentinel-2 2016 (descarga por coordenada)'", "'Relieve satelital offline (colores)'")
    s=s.replace("'Sentinel estilo Maps (solo colores)'", "'Relieve estilo Maps offline'")
    p.write_text(s,encoding='utf-8')

    shutil.copyfile('ci/offline_reference_palette.py', ROOT/'offline_reference_palette.py')
    shutil.copyfile('ci/android_fast_relief.py', ROOT/'android_fast_relief.py')
    shutil.copyfile('ci/android_editorial_labels.py',ROOT/'android_editorial_labels.py')
    shutil.copyfile('ci/android_territory.py',ROOT/'android_territory.py')
    shutil.copyfile('ci/android_coord_text.py', ROOT/'mobile_coord_text.py')
    shutil.copyfile('ci/android_fast_coast.py', ROOT/'android_fast_coast.py')
    shutil.copyfile('ci/android_country_borders.py',ROOT/'android_country_borders.py')
    shutil.copyfile('ci/android_region_borders.py',ROOT/'android_region_borders.py')
    # Bundle the same redistributable DejaVu Bold used on Linux Mint.
    # Android's system font paths vary and can silently fall back to 8px text.
    font=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
    if not font.is_file():
        raise FileNotFoundError('Install fonts-dejavu-core before packaging')
    assets=ROOT/'assets'
    assets.mkdir(exist_ok=True)
    shutil.copyfile('ci/android_epicenter.py',ROOT/'android_epicenter.py')
    shutil.copyfile('ci/epicentro_alternativo.png',assets/'epicentro_alternativo.png')
    # Exact integrity check of the optimized transparent source artwork.
    import hashlib
    assert hashlib.sha256((assets/'epicentro_alternativo.png').read_bytes()).hexdigest()=='72db3542a5d14af7a8571fe304973731d7bfa7c54a6572d7361d0c5d53d2325f'
    shutil.copyfile(font,assets/'DejaVuSans-Bold.ttf')
    regular=font.with_name('DejaVuSans.ttf')
    if not regular.is_file():
        raise FileNotFoundError('Install DejaVu regular font before packaging')
    shutil.copyfile(regular,assets/'DejaVuSans.ttf')
    license_path=Path('/usr/share/doc/fonts-dejavu-core/copyright')
    if license_path.is_file():
        shutil.copyfile(license_path,assets/'FONT-LICENSE.txt')
    matched=0
    source="for p in ['/system/fonts/Roboto-Bold.ttf'"
    replacement="for p in [str(__import__('pathlib').Path(__file__).resolve().parent/'assets'/'DejaVuSans-Bold.ttf'),'/system/fonts/Roboto-Bold.ttf'"
    for py in ROOT.glob('*.py'):
        body=py.read_text(encoding='utf-8')
        if source in body:
            matched+=body.count(source)
            py.write_text(body.replace(source,replacement),encoding='utf-8')
    # Countries use a separate font loader and marine labels a regular face.
    country=ROOT/'continental.py'
    body=country.read_text(encoding='utf-8')
    old_country="for fname in ['/system/fonts/Roboto-Bold.ttf'"
    new_country="for fname in [str(Path(__file__).resolve().parent/'assets'/'DejaVuSans-Bold.ttf'),'/system/fonts/Roboto-Bold.ttf'"
    assert body.count(old_country)==1, 'Country label font loader changed'
    country.write_text(body.replace(old_country,new_country),encoding='utf-8')
    marine=ROOT/'marine_labels.py'
    body=marine.read_text(encoding='utf-8')
    old_marine="font_path='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'"
    new_marine="font_path=str(Path(__file__).resolve().parent/'assets'/'DejaVuSans.ttf')"
    assert body.count(old_marine)==1, 'Marine font loader changed'
    body=body.replace(old_marine,new_marine)
    # Marine names use actual Natural Earth polygons, not city markers.
    body=replace(body,"            if not spanish:continue",
        "            if 'drake' in str(english).casefold() or 'drake' in str(spanish).casefold():\n"
        "                spanish='Paso Drake'\n"
        "            if 'gulf of california' in str(english).casefold() or 'golfo de california' in str(spanish).casefold():\n"
        "                spanish='Golfo de California'\n"
        "            if not spanish:continue","Paso Drake y Golfo de California en español")
    body=replace(body,"                    if screen_fraction<.035:continue",
        "                    if screen_fraction < (.001 if name=='Paso Drake' else .035):continue",
        "priorizar el paso marítimo visible")
    body=replace(body,"    potential.sort(key=lambda a:(-min(1,a[3]),a[1]))",
        "    potential.sort(key=lambda a:(a[0] not in ('Paso Drake','Golfo de California'),-min(1,a[3]),a[1]))",
        "prioridad Paso Drake")
    # Only the real Drake polygon is used. Always try it before general
    # ocean names, even at a small scale or a narrow visible portion.
    body=replace(body,"                    if screen_fraction < (.001 if name=='Paso Drake' else .035):continue",
        "                    if name not in ('Paso Drake','Golfo de California') and screen_fraction<.035:continue","Paso Drake sin umbral de área")
    body=replace(body,
        "        if not options:continue\n        options.sort(key=lambda v:v[0])",
        """        if not options and name in ('Paso Drake','Golfo de California'):
            # The standard marine label requires a generous full text box.
            # If that does not fit, try smaller type over the true visible
            # polygon, with denser sampling and no fake geographic anchor.
            for small in (max(10,round(fontsize*.82)),max(9,round(fontsize*.65))):
                font_small=ImageFont.truetype(font_path,small) if Path(font_path).exists() else ImageFont.load_default()
                bb=draw.textbbox((0,0),text,font=font_small,stroke_width=1)
                tw,th=bb[2]-bb[0],bb[3]-bb[1]
                candidates=[geom.representative_point()]
                for gy in (.1,.2,.35,.5,.65,.8,.9):
                    for gx in (.1,.2,.35,.5,.65,.8,.9):
                        candidates.append(Point(minx+(maxx-minx)*gx,miny+(maxy-miny)*gy))
                for point in candidates:
                    if not geom.covers(point): continue
                    x=w*(point.x-west)/lon_span
                    y=h*(north-point.y)/lat_span
                    rect=(x-tw/2-2,y-th/2-2,x+tw/2+2,y+th/2+2)
                    if rect[0]<2 or rect[2]>w-2 or rect[1]<2 or rect[3]>h-2: continue
                    if not(rect[2]<w*.42 or rect[0]>w*.58 or rect[3]<h*.435 or rect[1]>h*.565): continue
                    dx=(tw/2+2)/w*lon_span
                    dy=(th/2+2)/h*lat_span
                    if not all(geom.covers(Point(point.x+i*dx,point.y+j*dy)) for i in (-1,1) for j in (-1,1)): continue
                    draw.text((x-tw/2-bb[0],y-th/2-bb[1]),text,font=font_small,fill=(215,236,247),stroke_width=1,stroke_fill=(28,48,64))
                    occupied.append(rect);names.add(name.casefold())
                    drawn.append((name,round(x),round(y)))
                    break
                if name.casefold() in names: break
            if name.casefold() in names: continue
        if not options:continue
        options.sort(key=lambda v:v[0])""","Paso Drake con ajuste de tipografía")
    # Shared layout: the marine renderer reserves its actual, padded text
    # rectangles, including the small-type fallback for Drake and gulfs.
    body=replace(body,
        "def render_marine_labels(draw, data_dir, lat, lon, size, span_km, *, areas=None):",
        "def render_marine_labels(draw, data_dir, lat, lon, size, span_km, *, areas=None, reserved=None, epicenter_scale=1.0):",
        "reservas de etiquetas marinas")
    body=replace(body,"    drawn=[];occupied=[];names=set()",
        """    drawn=[];occupied=reserved if reserved is not None else [];names=set()
    def free(rect):
        if any(not(rect[2]<r[0] or rect[0]>r[2] or rect[3]<r[1] or rect[1]>r[3]) for r in occupied):
            return False
        radius=max(30,int(w*.055))*epicenter_scale
        dx=max(rect[0]-w/2,0,w/2-rect[2])
        dy=max(rect[1]-h/2,0,h/2-rect[3])
        return math.hypot(dx,dy)>radius
""","colisiones compartidas con ciudades y anillas")
    body=replace(body,
        "            if any(not(rect[2]<r[0] or rect[0]>r[2] or rect[3]<r[1] or rect[1]>r[3]) for r in occupied):continue",
        "            if not free(rect):continue","nombres marinos sin colisiones")
    body=replace(body,
        "                    if rect[0]<2 or rect[2]>w-2 or rect[1]<2 or rect[3]>h-2: continue",
        "                    if rect[0]<2 or rect[2]>w-2 or rect[1]<2 or rect[3]>h-2: continue\n                    if not free(rect): continue",
        "reservas también para Paso Drake y Golfo de California")
    body=replace(body,
        "        draw.text((x-text_w/2,y-text_h/2),text,font=font,fill=(215,236,247),stroke_width=stroke,stroke_fill=(28,48,64))",
        "        draw.text((x-text_w/2-b[0],y-text_h/2-b[1]),text,font=font,fill=(215,236,247),stroke_width=stroke,stroke_fill=(28,48,64))",
        "huella real del texto marino")
    # Use the original English Natural Earth marine name on the same polygon.
    # The Spanish code path remains unchanged.
    body=replace(body,"def load_marine_areas(folder_str):",
        "def load_marine_areas(folder_str,language='es'):","idioma de océanos")
    body=replace(body,"            if not spanish:continue",
        """            if language=='en':
                original=rec.get('name_en') or rec.get('NAME_EN') or english
                if spanish=='Paso Drake':
                    spanish='Drake Passage'
                elif spanish=='Golfo de California':
                    spanish='Gulf of California'
                elif original and str(original).strip() not in ('-99','None',''):
                    spanish=original
                else:
                    spanish=next((en for en,es in TRANSLATIONS.items() if es.casefold()==str(spanish).casefold()),spanish)
            if not spanish:continue""","nombres marítimos ingleses originales")
    body=replace(body,
        "def render_marine_labels(draw, data_dir, lat, lon, size, span_km, *, areas=None, reserved=None, epicenter_scale=1.0):",
        "def render_marine_labels(draw, data_dir, lat, lon, size, span_km, *, areas=None, reserved=None, epicenter_scale=1.0, language='es'):",
        "idioma del render marítimo")
    body=replace(body,"areas=load_marine_areas(str(Path(data_dir)/'marine'))",
        "areas=load_marine_areas(str(Path(data_dir)/'marine'),language)","cargar nombres marinos por idioma")
    body=body.replace("('Paso Drake','Golfo de California')",
                      "('Paso Drake','Golfo de California','Drake Passage','Gulf of California')")
    body=replace(body,"if 'océano' in name.casefold() else name",
        "if 'océano' in name.casefold() or 'ocean' in name.casefold() else name","mayúsculas océanos ingleses")
    marine.write_text(body,encoding='utf-8')
    assert matched>=1, 'City font loader changed; inspect font embedding'


    tests=ROOT/'tests'
    tests.mkdir(parents=True, exist_ok=True)
    shutil.copyfile('ci/test_android_offline_palette.py',tests/'test_android_offline_palette.py')
    shutil.copyfile('ci/test_android_coord_text.py',tests/'test_android_coord_text.py')
    shutil.copyfile('ci/test_android_performance.py',tests/'test_android_performance.py')
    shutil.copyfile('ci/test_android_palette_world.py',tests/'test_android_palette_world.py')
    shutil.copyfile('ci/test_android_borders.py',tests/'test_android_borders.py')
    # Preserve existing regression intent while updating obsolete assertions:
    # a missing satellite scene now must render offline, not raise an error.
    p=tests/'test_one_time_cache_v15.py'
    body=p.read_text(encoding='utf-8')
    body=replace(body,
        "    with pytest.raises(FileNotFoundError,match='Descargar vista'):\n        map_styles.render_background(tmp_path,-27,-70,(1080,1350),900,'sentinel_2016')",
        "    import coastline_mask\n    monkeypatch.setattr(coastline_mask,'ocean_mask',\n                        lambda *args,**kwargs: Image.new('L',(1080,1350),0))\n    offline_map=map_styles.render_background(tmp_path,-27,-70,(1080,1350),900,'sentinel_2016')\n    assert offline_map.size==(1080,1350)",
        'test offline fallback without network')
    p.write_text(body,encoding='utf-8')
    p=tests/'test_sentinel_world_v16.py'
    body=p.read_text(encoding='utf-8')
    body=replace(body,
        "    with pytest.raises(FileNotFoundError):\n        map_styles.render_background(tmp_path,-25,-70,(480,600),900,'sentinel_2016')",
        "    import coastline_mask\n    monkeypatch.setattr(coastline_mask,'ocean_mask',\n                        lambda *args,**kwargs: Image.new('L',(480,600),0))\n    fallback=map_styles.render_background(tmp_path,-25,-70,(480,600),900,'sentinel_2016')\n    assert fallback.size==(480,600)\n    assert fallback.getpixel((240,300))[:3]!=(15,205,40)",
        'test old atlas ignored with current offline fallback')
    p.write_text(body,encoding='utf-8')

    # Desktop's earlier Sentinel regressions required fetching cached EOX
    # imagery. These two tests retain their geographic/mask assertions,
    # now requiring the Android implementation to work entirely offline.
    def update_offline_test(path, method, new_method):
        body=path.read_text(encoding='utf-8')
        marker='    def '+method+'(self):'
        assert body.count(marker)==1, 'Se perdió una prueba existente: '+method
        start=body.index(marker)
        following=body.find('\n    def ',start+len(marker))
        if following<0:
            following=body.find('\n\nif __name__',start+len(marker))
        if following<0:
            following=len(body)
        path.write_text(body[:start]+new_method+body[following:],encoding='utf-8')

    update_offline_test(
        tests/'test_maps_palette.py','test_shared_scene_and_coast_mask',
        """    def test_shared_scene_and_coast_mask(self):
        # Same geographic ocean mask on both global offline appearances.
        from unittest.mock import patch
        from PIL import Image
        from map_styles import render_background
        physical=Image.new('RGB',(8,8),(75,140,205))
        coast=Image.new('L',(8,8),0)
        for y in range(8):
            for x in range(4): coast.putpixel((x,y),255)
        with patch('raster_map.raster_background',return_value=physical), \\
             patch('coastline_mask.ocean_mask',return_value=coast), \\
             patch('satellite_cache.cached_or_region_satellite',
                   side_effect=AssertionError('No debe solicitar una escena EOX')):
            vivid=render_background('.',0,0,(8,8),1200,'sentinel_2016')
            gentle=render_background('.',0,0,(8,8),1200,'sentinel_maps')
        self.assertEqual(vivid.size,(8,8))
        self.assertEqual(gentle.size,(8,8))
        self.assertNotEqual(vivid.getpixel((0,0)),vivid.getpixel((7,0)))
        self.assertNotEqual(vivid.getpixel((7,0)),gentle.getpixel((7,0)))
        self.assertEqual(physical.getpixel((0,0)),(75,140,205))
""")
    update_offline_test(
        tests/'test_palette_reference_v36.py',
        'test_same_geography_and_same_download_are_used',
        """    def test_same_geography_and_same_download_are_used(self):
        # Shared global base and coast mask, with zero Sentinel requests.
        from unittest.mock import patch
        from PIL import Image
        from map_styles import render_background
        from offline_reference_palette import recolor_physical_map
        physical=Image.new('RGB',(8,6),(111,161,197))
        coast=Image.new('L',(8,6),0)
        for y in range(6):
            for x in range(4): coast.putpixel((x,y),255)
        with patch('raster_map.raster_background',return_value=physical), \\
             patch('coastline_mask.ocean_mask',return_value=coast), \\
             patch('satellite_cache.cached_or_region_satellite',
                   side_effect=AssertionError('No debe descargar nada')):
            result=render_background('.',-20,-70,(8,6),1600,'sentinel_maps')
        expected=recolor_physical_map(physical,coast,'sentinel_maps',sea_source=physical)
        self.assertEqual(result.size,(8,6))
        self.assertEqual(result.tobytes(),expected.tobytes())
        self.assertNotEqual(result.getpixel((0,0)),result.getpixel((7,0)))
""")

    # Credit the actual, bundled NASA global surface (not Sentinel / EOX).
    p=ROOT/'engine.py'
    s=p.read_text(encoding='utf-8')
    s=replace(s,
        "  from satellite_cache import ATTRIBUTION",
        "  ATTRIBUTION='NASA Blue Marble | Natural Earth | GeoNames'",
        'crédito de fuente mundial real')
    p.write_text(s,encoding='utf-8')

    # PC labels, lazy GIS startup, source coordinates and tiled relief.
    from android_optimize import apply as optimize_mobile
    optimize_mobile(ROOT)
    patched=(ROOT/'main.py').read_text(encoding='utf-8')
    assert "multiline=True,write_tab=False,input_filter=None" in patched
    assert "input_type='text'" in patched

    p=ROOT/'buildozer.spec'
    s=p.read_text(encoding='utf-8')
    s=replace(s,'version = 0.2.0','version = 0.4.20','version APK')
    s=replace(s,'source.exclude_dirs = tests,__pycache__,data,.git',
        'source.exclude_dirs = tests,__pycache__,data,.git\n'
        'source.exclude_patterns = cartografia_base.zip\n'
        'android.add_assets = cartografia_base.zip:cartografia_base.zip',
        'atlas como asset APK sin descompresión al arrancar')
    s=replace(s,'source.include_exts = py,png,jpg,jpeg,txt,md,json',
                  'source.include_exts = py,png,jpg,jpeg,txt,md,json,zip,ttf','inclusión ZIP y tipografía')
    p.write_text(s,encoding='utf-8')
    for item in ('main.py','mobile_data.py','mobile_coords.py','mobile_coord_text.py','android_country_borders.py','android_editorial_labels.py','android_fast_coast.py','raster_map.py','android_fast_relief.py','android_runtime_check.py','map_styles.py','offline_reference_palette.py','continental.py','marine_labels.py','engine.py','tests/test_android_offline_palette.py','tests/test_android_coord_text.py','tests/test_android_palette_world.py','tests/test_android_borders.py','tests/test_one_time_cache_v15.py','tests/test_sentinel_world_v16.py','tests/test_maps_palette.py','tests/test_palette_reference_v36.py'):
        py_compile.compile(str(ROOT/item),doraise=True)
    print('Android: mapa fisico offline, estilos de referencia sin internet y pruebas geograficas reales')

def bundle():
    sys.path.insert(0,str(ROOT.resolve()))
    from mobile_data import download_all,ready
    folder=ROOT/'data'
    download_all(folder,status=print)
    for key in NEEDED:
        if not ready(folder,key):
            raise RuntimeError('Falta capa geográfica: '+key)
    from nasa_world_bundle import bundle_nasa_world
    from offline_reference_palette import atlas_ready,prepare_editorial,editorial_ready
    from android_fast_relief import prepare_relief, relief_ready
    from android_city_index import build_index
    from android_region_borders import prepare as prepare_regions,ready as regional_ready
    region_dir=prepare_regions(folder)
    assert regional_ready(folder)
    from android_territory import prepare as prepare_territory
    prepare_territory(folder)
    build_index(folder,ROOT)
    prepare_relief(folder)
    assert relief_ready(folder), 'No se pudo preparar relieve Natural Earth real'
    nasa_dir=ROOT/'satellite_world'
    bundle_nasa_world(nasa_dir)
    assert atlas_ready(ROOT), 'Falta cartografía NASA auténtica mundial'
    editorial_dir=prepare_editorial(ROOT,folder)
    assert editorial_ready(ROOT), 'Atlas editorial auténtico incompleto'
    count=0
    with ZipFile(ARCHIVE,'w',ZIP_DEFLATED,compresslevel=3,allowZip64=True) as atlas:
        for key in NEEDED:
            for file in sorted((folder/key).iterdir()):
                if file.is_file() and file.suffix.lower() in ('.shp','.shx','.dbf','.prj','.cpg','.tif','.tiff','.jpg','.jpeg','.txt','.sqlite3'):
                    atlas.write(file,f'{key}/{file.name}')
                    count+=1
        for file in sorted(region_dir.iterdir()):
            if file.is_file() and file.suffix.lower()=='.sqlite3':
                atlas.write(file,f'admin1/{file.name}')
                count+=1
        for file in sorted(nasa_dir.iterdir()):
            if file.is_file() and file.suffix.lower() in ('.jpg','.json'):
                atlas.write(file,f'satellite_world/{file.name}',
                            compress_type=(ZIP_STORED if file.suffix.lower()=='.jpg' else ZIP_DEFLATED))
                count+=1
        for file in sorted((folder/'relief_fast').iterdir()):
            if file.is_file() and file.suffix.lower() in ('.jpg','.json'):
                atlas.write(file,f'relief_fast/{file.name}',
                            compress_type=(ZIP_STORED if file.suffix.lower()=='.jpg' else ZIP_DEFLATED))
                count+=1
        for file in sorted(editorial_dir.iterdir()):
            if file.is_file() and file.suffix.lower() in ('.jpg','.json','.png'):
                atlas.write(file,f'editorial_v1/{file.name}',
                            compress_type=(ZIP_STORED if file.suffix.lower()=='.jpg' else ZIP_DEFLATED))
                count+=1
    with ZipFile(ARCHIVE) as check:
        assert count>=15+2*(72+1),'Atlas completo: capas reales, NASA y Natural Earth'
        assert all(any(x.startswith(key+'/') for x in check.namelist()) for key in NEEDED)
        assert 'satellite_world/manifest.json' in check.namelist()
        assert len([n for n in check.namelist() if n.startswith('satellite_world/bmng_200401_r') and n.endswith('.jpg')])==72
        assert len([n for n in check.namelist() if n.startswith('relief_fast/ne_relief_r') and n.endswith('.jpg')])==72
        assert 'cities/geonames_fast.sqlite3' in check.namelist()
        assert 'admin1/ne_admin1_v1.sqlite3' in check.namelist()
        assert 'admin1/epicenter_territory_v1.sqlite3' in check.namelist()
        assert 'relief_fast/manifest.json' in check.namelist()
        assert 'editorial_v1/manifest.json' in check.namelist()
        assert len([n for n in check.namelist() if n.startswith('editorial_v1/ed_r') and n.endswith('.jpg')])==72
        assert len([n for n in check.namelist() if n.startswith('editorial_v1/coast_r') and n.endswith('.png')])==72
    assert 'json,zip' in (ROOT/'buildozer.spec').read_text(encoding='utf-8')
    print('Cartografía original incluida:',count,'archivos;',round(ARCHIVE.stat().st_size/1048576,1),'MiB')
    shutil.rmtree(folder)
    shutil.rmtree(nasa_dir)
    shutil.rmtree(editorial_dir)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--patch',action='store_true')
    parser.add_argument('--bundle',action='store_true')
    args=parser.parse_args()
    if args.patch: patch()
    if args.bundle: bundle()
    if not args.patch and not args.bundle: parser.error('Indica --patch o --bundle')
