"""Prepare real offline Natural Earth / GeoNames atlas and Android runtime checks."""
import argparse
import py_compile
import shutil
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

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
        "            if not smoke:\n                from mobile_data import ensure_cartography\n                self._run(lambda: (ensure_cartography(self.data_dir,self._status),\n                                   self._status('Cartografía offline instalada. Ya puedes generar mapas.')))\n            if smoke:\n                def run():",
        'instalación automática')
    s=replace(s,
        "        from mobile_data import download_all\n        def action():\n            download_all(self.data_dir,self._status)",
        "        from mobile_data import ensure_cartography\n        def action():\n            ensure_cartography(self.data_dir,self._status)",
        'botón mapas')
    s=replace(s,
        "        def action():\n            self._status('Generando mapa 4:5...')\n            target=self.export_dir/",
        "        def action():\n            from mobile_data import ensure_cartography\n            ensure_cartography(self.data_dir,self._status)\n            self._status('Generando mapa 4:5...')\n            target=self.export_dir/",
        'generación cartografía y Sentinel')
    p.write_text(s,encoding='utf-8')

    p=ROOT/'mobile_data.py'
    s=p.read_text(encoding='utf-8')
    s += '''

# Natural Earth and GeoNames packaged with APK (source data, not mock images).
REQUIRED_BASE_LAYERS=('land','countries','country_areas','lakes','marine','cities','relief')

def base_ready(data_dir):
    return all(ready(data_dir,k) for k in REQUIRED_BASE_LAYERS)

def ensure_cartography(data_dir,status=None):
    """Install offline atlas lazily and safely; use online original sources as fallback."""
    dest=Path(data_dir)
    if base_ready(dest): return dest
    dest.mkdir(parents=True,exist_ok=True)
    bundled=Path(__file__).resolve().parent/'cartografia_base.zip'
    if bundled.is_file():
        if status: status('Preparando mapas mundiales incluidos, por favor espera...')
        with ZipFile(bundled) as archive:
            entries=[x for x in archive.infolist() if not x.is_dir()]
            if not entries or sum(x.file_size for x in entries)>2_000_000_000:
                raise ValueError('La cartografía incorporada es inválida.')
            suffixes={'.shp','.shx','.dbf','.prj','.cpg','.tif','.tiff','.jpg','.jpeg','.txt'}
            for index, entry in enumerate(entries,1):
                parts=Path(entry.filename).parts
                if (len(parts)!=2 or parts[0] not in REQUIRED_BASE_LAYERS
                    or Path(parts[1]).name!=parts[1]
                    or Path(parts[1]).suffix.lower() not in suffixes):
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
            if status: status('Cartografía mundial instalada para usar sin internet.')
            return dest
    if status: status('Descargando cartografía original por internet...')
    try:
        download_all(dest,status=status)
    except Exception as exc:
        raise RuntimeError('No se pudo instalar la cartografía. Conéctate a internet y usa «Descargar / actualizar cartografía». '+str(exc)) from exc
    if not base_ready(dest):
        raise RuntimeError('La cartografía no está completa: comprueba internet y espacio libre.')
    return dest
'''
    p.write_text(s,encoding='utf-8')

    p=ROOT/'android_runtime_check.py'
    s=p.read_text(encoding='utf-8')
    s=replace(s,
        "    record('png_completo_1080', lambda: _check_map(engine, Image))",
        "    record('png_completo_1080', lambda: _check_map(engine, Image))\n    record('cartografia_mundial_real', lambda: _check_atlas(app, engine, Image))\n    record('sentinel_cache_android', lambda: _check_sentinel(Image))",
        'smoke cartografía real')
    s += '''

def _check_atlas(app,engine,Image):
    from mobile_data import base_ready,ensure_cartography
    assert (Path(__file__).resolve().parent/'cartografia_base.zip').is_file(), 'APK sin cartografía incluida'
    ensure_cartography(app.data_dir)
    assert base_ready(app.data_dir), 'Faltan capas originales Natural Earth/GeoNames'
    output=Path(app.user_data_dir)/'atlas_nativo_1080.png'
    try:
        result=engine.generate(-27.3667,-70.3333,resolution=(1080,1350),span_km=450,
                               style='natural_i',output=output)
        with Image.open(result) as im:
            assert im.size==(1080,1350)
            assert im.getbbox() is not None
    finally:
        output.unlink(missing_ok=True)
    # Native Android must render both reference styles from genuine offline data.
    for style in ('sentinel_2016','sentinel_maps'):
        target=Path(app.user_data_dir)/('atlas_'+style+'.png')
        try:
            result=engine.generate(-27.3667,-70.3333,resolution=(1080,1350),span_km=450,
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
    p.write_text(s,encoding='utf-8')

    # Android-only offline fallback. Desktop's original satellite rendering
    # remains untouched when a genuine cached scene is available.
    p=ROOT/'map_styles.py'
    s=p.read_text(encoding='utf-8')
    s=replace(s,
        "        sat = cached_or_region_satellite(data_dir, lat, lon, size, span_km).convert('RGB')",
        "        try:\n            sat = cached_or_region_satellite(data_dir, lat, lon, size, span_km).convert('RGB')\n        except FileNotFoundError:\n            from offline_reference_palette import offline_reference_background\n            return offline_reference_background(data_dir, lat, lon, size, span_km, style)",
        'offline fallback sin descargas')
    s=s.replace("'Sentinel-2 2016 (descarga por coordenada)'", "'Relieve satelital offline (colores)'")
    s=s.replace("'Sentinel estilo Maps (solo colores)'", "'Relieve estilo Maps offline'")
    p.write_text(s,encoding='utf-8')

    shutil.copyfile('ci/offline_reference_palette.py', ROOT/'offline_reference_palette.py')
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

    # EOX attribution belongs only on genuine cached EOX imagery; local
    # Natural Earth recoloring must not be mislabeled as Sentinel satellite.
    p=ROOT/'engine.py'
    s=p.read_text(encoding='utf-8')
    old_credit=" if style in ('sentinel_2016','sentinel_maps'):\n  # El servicio EOX exige crédito visible incrustado en imágenes exportadas."
    new_credit=(" if style in ('sentinel_2016','sentinel_maps') and (\n"
                "    __import__('satellite_cache')._cached_file(DATA,lat,lon,(w,h),span_km).is_file()\n"
                "    or __import__('satellite_cache')._find_reusable_region(DATA,lat,lon,(w,h),span_km)\n"
                " ):\n  # El servicio EOX exige crédito visible incrustado en imágenes exportadas.")
    s=replace(s,old_credit,new_credit,'correct imagery attribution')
    p.write_text(s,encoding='utf-8')

    p=ROOT/'buildozer.spec'
    s=p.read_text(encoding='utf-8')
    s=replace(s,'source.include_exts = py,png,jpg,jpeg,txt,md,json',
                  'source.include_exts = py,png,jpg,jpeg,txt,md,json,zip,ttf','inclusión ZIP y tipografía')
    p.write_text(s,encoding='utf-8')
    for item in ('main.py','mobile_data.py','android_runtime_check.py','map_styles.py','offline_reference_palette.py','continental.py','marine_labels.py','engine.py','tests/test_android_offline_palette.py','tests/test_one_time_cache_v15.py','tests/test_sentinel_world_v16.py'):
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
    count=0
    with ZipFile(ARCHIVE,'w',ZIP_DEFLATED,compresslevel=3,allowZip64=True) as atlas:
        for key in NEEDED:
            for file in sorted((folder/key).iterdir()):
                if file.is_file() and file.suffix.lower() in ('.shp','.shx','.dbf','.prj','.cpg','.tif','.tiff','.jpg','.jpeg','.txt'):
                    atlas.write(file,f'{key}/{file.name}')
                    count+=1
    with ZipFile(ARCHIVE) as check:
        assert count>=15,'Atlas incompleto'
        assert all(any(x.startswith(key+'/') for x in check.namelist()) for key in NEEDED)
    assert 'json,zip' in (ROOT/'buildozer.spec').read_text(encoding='utf-8')
    print('Cartografía original incluida:',count,'archivos;',round(ARCHIVE.stat().st_size/1048576,1),'MiB')
    shutil.rmtree(folder)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--patch',action='store_true')
    parser.add_argument('--bundle',action='store_true')
    args=parser.parse_args()
    if args.patch: patch()
    if args.bundle: bundle()
    if not args.patch and not args.bundle: parser.error('Indica --patch o --bundle')
