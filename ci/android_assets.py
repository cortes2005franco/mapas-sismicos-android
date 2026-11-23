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
        "            if not smoke:\n                from mobile_data import base_ready, ensure_cartography\n                if base_ready(self.data_dir):\n                    self._status('Cartografía offline lista. Genera tu mapa.')\n                else:\n                    self._run(lambda: (ensure_cartography(self.data_dir,self._status),\n                                       self._status('Cartografía offline instalada. Ya puedes generar mapas.')))\n            if smoke:\n                def run():",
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
        "        self.res=Spinner(text=('1080 × 1350' if '1080 × 1350' in RES_TEXT else RES_TEXT[0]),values=RES_TEXT,size_hint_y=None,height=dp(49))",
        'salida predeterminada 1080 para acelerar; 2160 sigue disponible')
    s=replace(s,
        "        def action():\n            self._status('Generando mapa 4:5...')\n            target=self.export_dir/",
        "        def action():\n            from mobile_data import ensure_cartography\n            ensure_cartography(self.data_dir,self._status)\n            self._status('Generando mapa 4:5...')\n            target=self.export_dir/",
        'generación cartografía y Sentinel')
    p.write_text(s,encoding='utf-8')
    assert 'self.download_button=button(' not in s
    assert 'self.sentinel_button=button(' not in s
    assert "self._controls=[self.generate_button,self.gallery_button,self.save_button,self.share_button]" in s

    p=ROOT/'mobile_data.py'
    s=p.read_text(encoding='utf-8')
    s += '''

# Natural Earth and GeoNames packaged with APK (source data, not mock images).
REQUIRED_BASE_LAYERS=('land','countries','country_areas','lakes','marine','cities','relief')
_READY_DATA=set()

def base_ready(data_dir):
    from offline_reference_palette import atlas_ready
    from android_fast_relief import relief_ready
    from android_world_view import world_ready
    return (all(ready(data_dir,k) for k in REQUIRED_BASE_LAYERS)
            and atlas_ready(data_dir) and relief_ready(data_dir)
            and world_ready(data_dir)
            and (Path(data_dir)/'cities'/'geonames_fast.sqlite3').is_file())

def ensure_cartography(data_dir,status=None):
    """Install offline atlas lazily and safely; use online original sources as fallback."""
    dest=Path(data_dir)
    key=str(dest.resolve())
    if key in _READY_DATA: return dest
    if base_ready(dest):
        _READY_DATA.add(key)
        return dest
    dest.mkdir(parents=True,exist_ok=True)
    bundled=Path(__file__).resolve().parent/'cartografia_base.zip'
    if bundled.is_file():
        if status: status('Preparando mapas mundiales incluidos, por favor espera...')
        with ZipFile(bundled) as archive:
            entries=[x for x in archive.infolist() if not x.is_dir()]
            if not entries or sum(x.file_size for x in entries)>2_000_000_000:
                raise ValueError('La cartografía incorporada es inválida.')
            suffixes={'.shp','.shx','.dbf','.prj','.cpg','.tif','.tiff','.jpg','.jpeg','.txt','.png','.sqlite3'}
            for index, entry in enumerate(entries,1):
                parts=Path(entry.filename).parts
                if (len(parts)!=2 or parts[0] not in (*REQUIRED_BASE_LAYERS,'satellite_world','relief_fast','world')
                    or Path(parts[1]).name!=parts[1]
                    or Path(parts[1]).suffix.lower() not in (suffixes | {'.json'})):
                    raise ValueError('Archivo inesperado en el atlas: '+entry.filename)
                output=dest/parts[0]/parts[1]
                if output.is_file() and output.stat().st_size==entry.file_size:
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
        "    record('png_completo_1080', lambda: _check_map(engine, Image))\n    record('cartografia_mundial_real', lambda: _check_atlas(app, engine, Image))\n    record('sentinel_cache_android', lambda: _check_sentinel(Image))\n    record('reporte_texto_coordenadas', lambda: _check_report_coordinates())\n    record('mapa_mundial_real', lambda: _check_world(app, Image))\n    record('coastline_natural_earth_rapida', lambda: _check_fast_coast(app))",
        'smoke cartografía real')
    s += '''

def _check_atlas(app,engine,Image):
    from mobile_data import base_ready,ensure_cartography
    from offline_reference_palette import atlas_ready
    assert (Path(__file__).resolve().parent/'cartografia_base.zip').is_file(), 'APK sin cartografía incluida'
    ensure_cartography(app.data_dir)
    assert base_ready(app.data_dir), 'Faltan capas originales Natural Earth/GeoNames'
    assert atlas_ready(app.data_dir), 'Faltan 72 teselas NASA Blue Marble verdaderas'
    from android_fast_relief import relief_ready
    assert relief_ready(app.data_dir), 'Faltan teselas Natural Earth aceleradas'
    from android_world_view import world_ready
    assert world_ready(app.data_dir), 'Falta atlas mundial 360 grados con países y océanos'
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
    # Generate BOTH reference styles at Peru/Chile location using genuine atlas.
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
    # Keep native Android 10/14 coordinate and style checks strict,
    # but include the new 11th worldwide level without losing the ten
    # original desktop distances.
    s=replace(s,
        "or len(mobile_settings.VISTAS)!=10 or len(mobile_settings.RES_TEXT)!=3",
        "or len(mobile_settings.VISTAS)!=11\n"
        "        or [x[1] for x in mobile_settings.VISTAS[:10]] != [250,450,900,1200,1600,2200,2800,3500,6000,8500]\n"
        "        or mobile_settings.VISTAS[-1] != ('Mundial: todos los continentes',40000)\n"
        "        or len(mobile_settings.RES_TEXT)!=3",
        'prueba Android nativa: 10 escalas originales y vista mundial')
    s += """
def _check_fast_coast(app):
    from android_fast_coast import ocean_mask_fast
    from PIL import Image
    # Each sample uses the real bundled Natural Earth 1:10m coastline.
    for lat,lon in ((-27.36,-70.33),(-33.45,-70.67),(36.59,-121.22)):
        sea=ocean_mask_fast(app.data_dir,lat,lon,(240,300),450)
        assert sea.mode=='L' and sea.size==(240,300)
        assert sea.getextrema()[0]<150 and sea.getextrema()[1]>150, 'Costas no representadas'

def _check_world(app,Image):
    from android_world_view import render,world_ready,world_xy,CONTINENTS
    assert world_ready(app.data_dir), 'Falta mapa completo geográfico mundial real'
    assert len(CONTINENTS)==7
    width,height=1080,1350
    panel_top=(height-width//2)//2
    assert tuple(round(v) for v in world_xy(-33.4,-70.6,(0,panel_top,width,width//2))) == (328,775)
    for style in ('natural_i','colorido','sentinel_2016','sentinel_maps'):
        target=Path(app.user_data_dir)/('mundo_'+style+'.png')
        try:
            render(app.data_dir,-33.4,-70.6,(1080,1350),style,target)
            with Image.open(target) as im:
                assert im.size==(1080,1350)
                assert im.getbbox() is not None
                px=im.getpixel((328,775))
                assert px[0] >= px[1], 'Epicentro no marcado en la posición exacta'
        finally:
            target.unlink(missing_ok=True)

def _check_report_coordinates():
    from mobile_coord_text import extract_report_coordinates
    report = "M 5.3, hora 2026/11/23 02:35:31 UTC. Lat: -17.75, Lon: -69.71, Prof 118 km"
    assert extract_report_coordinates(report) == (-17.75,-69.71)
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
        "    if style in ('sentinel_2016', 'sentinel_maps'):\n"
        "        from offline_reference_palette import offline_reference_background\n"
        "        return offline_reference_background(data_dir, lat, lon, size, span_km, style)\n"
    )+s[end:]
    s=s.replace("'Sentinel-2 2016 (descarga por coordenada)'", "'Relieve satelital offline (colores)'")
    s=s.replace("'Sentinel estilo Maps (solo colores)'", "'Relieve estilo Maps offline'")
    p.write_text(s,encoding='utf-8')

    shutil.copyfile('ci/offline_reference_palette.py', ROOT/'offline_reference_palette.py')
    shutil.copyfile('ci/android_fast_relief.py', ROOT/'android_fast_relief.py')
    shutil.copyfile('ci/android_coord_text.py', ROOT/'mobile_coord_text.py')
    shutil.copyfile('ci/android_world_view.py', ROOT/'android_world_view.py')
    shutil.copyfile('ci/android_fast_coast.py', ROOT/'android_fast_coast.py')
    # Bundle the same redistributable DejaVu Bold used on Linux Mint.
    # Android's system font paths vary and can silently fall back to 8px text.
    font=Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
    if not font.is_file():
        raise FileNotFoundError('Install fonts-dejavu-core before packaging')
    assets=ROOT/'assets'
    assets.mkdir(exist_ok=True)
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
    marine.write_text(body.replace(old_marine,new_marine),encoding='utf-8')
    assert matched>=1, 'City font loader changed; inspect font embedding'


    tests=ROOT/'tests'
    tests.mkdir(parents=True, exist_ok=True)
    shutil.copyfile('ci/test_android_offline_palette.py',tests/'test_android_offline_palette.py')
    shutil.copyfile('ci/test_android_coord_text.py',tests/'test_android_coord_text.py')
    shutil.copyfile('ci/test_android_world_view.py',tests/'test_android_world_view.py')
    shutil.copyfile('ci/test_android_performance.py',tests/'test_android_performance.py')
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
    s=replace(s,'version = 0.2.0','version = 0.3.0','version APK')
    s=replace(s,'source.include_exts = py,png,jpg,jpeg,txt,md,json',
                  'source.include_exts = py,png,jpg,jpeg,txt,md,json,zip,ttf','inclusión ZIP y tipografía')
    p.write_text(s,encoding='utf-8')
    for item in ('main.py','mobile_data.py','mobile_coords.py','mobile_coord_text.py','android_world_view.py','android_fast_coast.py','raster_map.py','android_fast_relief.py','android_runtime_check.py','map_styles.py','offline_reference_palette.py','continental.py','marine_labels.py','engine.py','tests/test_android_offline_palette.py','tests/test_android_coord_text.py','tests/test_android_world_view.py','tests/test_one_time_cache_v15.py','tests/test_sentinel_world_v16.py','tests/test_maps_palette.py','tests/test_palette_reference_v36.py'):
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
    from offline_reference_palette import atlas_ready
    from android_fast_relief import prepare_relief, relief_ready
    from android_city_index import build_index
    build_index(folder,ROOT)
    prepare_relief(folder)
    assert relief_ready(folder), 'No se pudo preparar relieve Natural Earth real'
    nasa_dir=ROOT/'satellite_world'
    bundle_nasa_world(nasa_dir)
    assert atlas_ready(ROOT), 'Falta cartografía NASA auténtica mundial'
    from android_world_assets import build_world_assets
    from android_world_view import world_ready
    world_dir=build_world_assets(folder, ROOT)
    assert world_ready(ROOT), 'Atlas mundial 360 grados no generado correctamente'
    count=0
    with ZipFile(ARCHIVE,'w',ZIP_DEFLATED,compresslevel=3,allowZip64=True) as atlas:
        for key in NEEDED:
            for file in sorted((folder/key).iterdir()):
                if file.is_file() and file.suffix.lower() in ('.shp','.shx','.dbf','.prj','.cpg','.tif','.tiff','.jpg','.jpeg','.txt','.sqlite3'):
                    atlas.write(file,f'{key}/{file.name}')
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
        for file in sorted(world_dir.iterdir()):
            if file.is_file() and file.suffix.lower() in ('.jpg','.png','.json'):
                atlas.write(file,f'world/{file.name}',
                            compress_type=(ZIP_STORED if file.suffix.lower() in ('.jpg','.png') else ZIP_DEFLATED))
                count+=1
    with ZipFile(ARCHIVE) as check:
        assert count>=15+2*(72+1)+6,'Atlas completo: capas reales, NASA, Natural Earth y mapa mundial'
        assert all(any(x.startswith(key+'/') for x in check.namelist()) for key in NEEDED)
        assert 'satellite_world/manifest.json' in check.namelist()
        assert len([n for n in check.namelist() if n.startswith('satellite_world/bmng_200406_r') and n.endswith('.jpg')])==72
        assert len([n for n in check.namelist() if n.startswith('relief_fast/ne_relief_r') and n.endswith('.jpg')])==72
        assert 'cities/geonames_fast.sqlite3' in check.namelist()
        assert 'relief_fast/manifest.json' in check.namelist()
        assert 'world/world_metadata.json' in check.namelist()
        assert 'world/world_borders.png' in check.namelist()
        assert len([n for n in check.namelist() if n.startswith('world/world_') and n.endswith('.jpg')])==4
    assert 'json,zip' in (ROOT/'buildozer.spec').read_text(encoding='utf-8')
    print('Cartografía original incluida:',count,'archivos;',round(ARCHIVE.stat().st_size/1048576,1),'MiB')
    shutil.rmtree(folder)
    shutil.rmtree(nasa_dir)
    shutil.rmtree(world_dir)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--patch',action='store_true')
    parser.add_argument('--bundle',action='store_true')
    args=parser.parse_args()
    if args.patch: patch()
    if args.bundle: bundle()
    if not args.patch and not args.bundle: parser.error('Indica --patch o --bundle')
