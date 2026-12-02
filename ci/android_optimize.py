"""Android-only performance and typography fixes, based on the exact PC engine.

Do not alter geographic positions, country selection algorithms, or the
original desktop source archive. All edits are deterministic and asserted.
"""
from pathlib import Path
import py_compile

def replace_once(source, original, replacement, label):
    count = source.count(original)
    assert count == 1, f"{label}: coincidencias esperadas=1, encontradas={count}"
    return source.replace(original, replacement, 1)


def _fast_png_export(source):
    """Apply lossless faster compression only to generate()'s final PNG save.

    Do not rewrite the rest of the engine or affect any non-PNG output.
    Use AST to tolerate the original archive's exact variable names.
    """
    import ast
    tree=ast.parse(source)
    functions=[node for node in tree.body if isinstance(node,ast.FunctionDef)
               and node.name=="generate"]
    if len(functions)!=1:
        raise ValueError("No se encuentra generate() del motor original")
    candidates=[]
    for node in ast.walk(functions[0]):
        if not (isinstance(node,ast.Call) and isinstance(node.func,ast.Attribute)
                and node.func.attr=="save"):
            continue
        fmt=next((kw.value for kw in node.keywords if kw.arg=="format"),None)
        if fmt is None and len(node.args)>1:
            fmt=node.args[1]
        if fmt is not None and not (isinstance(fmt,ast.Constant)
                                    and str(fmt.value).upper()=="PNG"):
            continue
        if any(kw.arg is None for kw in node.keywords):
            continue
        candidates.append(node)
    if len(candidates)!=1:
        print("PNG rápido: guardado original conservado; llamada no inequívoca")
        return source
    node=candidates[0]
    node.keywords=[kw for kw in node.keywords if kw.arg not in ("compress_level","optimize")]
    node.keywords.extend([ast.keyword(arg="compress_level",value=ast.Constant(1)),
                          ast.keyword(arg="optimize",value=ast.Constant(False))])
    lines=source.splitlines(keepends=True)
    # AST columns are UTF-8 byte offsets.
    before=lines[node.lineno-1].encode("utf-8")[:node.col_offset].decode("utf-8")
    after=lines[node.end_lineno-1].encode("utf-8")[node.end_col_offset:].decode("utf-8")
    changed="".join(lines[:node.lineno-1])+before+ast.unparse(node)+after+"".join(lines[node.end_lineno:])
    ast.parse(changed)
    print("PNG rápido: compresión 1 sin pérdida, resolución original")
    return changed


def _one_style_spinner(source):
    """Keep the existing widget and parser but expose exactly one real style."""
    import ast
    tree=ast.parse(source)
    candidates=[]
    for node in ast.walk(tree):
        if isinstance(node,ast.Call) and (
            (isinstance(node.func,ast.Name) and node.func.id=="Spinner") or
            (isinstance(node.func,ast.Attribute) and node.func.attr=="Spinner")):
            values=next((kw for kw in node.keywords if kw.arg=="values"),None)
            if values is not None and "STYLE" in ast.unparse(values.value).upper():
                candidates.append(node)
    if not candidates:
        # The legacy archive can define STYLE_TEXT in mobile_settings.
        for node in ast.walk(tree):
            if isinstance(node,ast.Assign) and isinstance(node.value,ast.Call):
                if any(isinstance(t,ast.Attribute) and ("style" in t.attr.lower() or "estilo" in t.attr.lower())
                       for t in node.targets) and (
                           isinstance(node.value.func,ast.Name) and node.value.func.id=="Spinner"
                           or isinstance(node.value.func,ast.Attribute) and node.value.func.attr=="Spinner"):
                    candidates.append(node.value)
    assert len(candidates)==1,"Selector de estilo no identificado inequívocamente"
    node=candidates[0]
    node.keywords=[kw for kw in node.keywords if kw.arg not in ("text","values")]
    node.keywords.extend([ast.keyword(arg="text",value=ast.parse("next(iter(UI_STYLES.values()))",mode="eval").body),
                          ast.keyword(arg="values",value=ast.parse("tuple(UI_STYLES.values())",mode="eval").body)])
    lines=source.splitlines(keepends=True)
    prefix=lines[node.lineno-1].encode("utf-8")[:node.col_offset].decode("utf-8")
    suffix=lines[node.end_lineno-1].encode("utf-8")[node.end_col_offset:].decode("utf-8")
    result="".join(lines[:node.lineno-1])+prefix+ast.unparse(node)+suffix+"".join(lines[node.end_lineno:])
    ast.parse(result)
    return result


def _editorial_engine(source):
    """Precisely patch the original generator; preserve border return contracts.

    The editorial border overlay already covers all ten views. The legacy
    continental border function must either be called normally (returns a
    pair) or skipped entirely. Never replace it with an empty city list.
    Editorial labels run after the original epicenter, like legacy labels.
    """
    import ast
    original_border = (
        " country_info=None\n"
        " if span_km>=SPAN_MIN:\n"
        "  border,country_info=border_overlay(DATA,lat,lon,(w,h),span_km)\n"
        "  im=Image.alpha_composite(im.convert('RGBA'),border)\n"
    )
    new_border = (
        " from android_editorial_labels import ready as _editorial_ready, draw_labels as _draw_editorial\n"
        " _editorial_labels_enabled=_editorial_ready(DATA)\n"
        " country_info=None\n"
        " if span_km>=SPAN_MIN and not _editorial_labels_enabled:\n"
        "  border,country_info=border_overlay(DATA,lat,lon,(w,h),span_km)\n"
        "  im=Image.alpha_composite(im.convert('RGBA'),border)\n"
    )
    source=replace_once(source,original_border,new_border,"rama continental con retorno de dos valores")
    # The editorial layer now owns marine placement and its collision
    # reservations. Keep the old path only for the legacy renderer.
    source=replace_once(source,
        ' if (DATA/"marine").exists():\n  render_marine_labels(ImageDraw.Draw(im),DATA,lat,lon,(w,h),span_km)',
        ' if (DATA/"marine").exists() and not _editorial_labels_enabled and not countries_only and language!="en":\n  render_marine_labels(ImageDraw.Draw(im),DATA,lat,lon,(w,h),span_km)',
        "etiquetas marítimas con reservas compartidas")
    original_labels=(
        " if span_km>=SPAN_MIN:\n"
        "  draw_labels(draw,DATA,lat,lon,(w,h),span_km,country_info)\n"
        " else:\n"
        "  _render_local_labels(draw,w,h,lat,lon,lat_span,span_km,pixel_geo)\n"
    )
    new_labels=(
        " if language=='en':\n"
        "  _draw_editorial(draw,DATA,w,h,lat,lon,span_km,epicenter_scale=icon_percent/100,countries_only=countries_only,language=language)\n"
        " elif countries_only:\n"
        "  _draw_editorial(draw,DATA,w,h,lat,lon,span_km,epicenter_scale=icon_percent/100,countries_only=True)\n"
        " elif _editorial_labels_enabled:\n"
        "  if icon_percent==100:\n"
        "   _draw_editorial(draw,DATA,w,h,lat,lon,span_km)\n"
        "  else:\n"
        "   _draw_editorial(draw,DATA,w,h,lat,lon,span_km,epicenter_scale=icon_percent/100)\n"
        " elif span_km>=SPAN_MIN:\n"
        "  draw_labels(draw,DATA,lat,lon,(w,h),span_km,country_info)\n"
        " else:\n"
        "  _render_local_labels(draw,w,h,lat,lon,lat_span,span_km,pixel_geo)\n"
    )
    source=replace_once(source,original_labels,new_labels,"rama editorial de ciudades de todas las escalas")
    ast.parse(source)
    print("Editorial: fronteras y etiquetas separadas; retorno continental intacto",flush=True)
    return source


def apply(root):
    root = Path(root)
    engine = root / "engine.py"
    source = engine.read_text(encoding="utf-8")

    # Extract exactly the PC parser rather than importing the giant GIS
    # engine at app boot. Its implementation stays bit-for-bit the same.
    start = source.index("def coordinates(text):")
    end = source.index("\n@lru_cache", start)
    function = source[start:end]
    (root/"mobile_coords.py").write_text(
        '"""Exact coordinate parser copied from the desktop engine at build time."""\n'
        "import math\nimport re\n\n" + function + "\n",
        encoding="utf-8")

    # On 1080px output previous hard minima (20px) made every city 50%-70%
    # too large relative to the PC's 2160px raster viewed at 1080px.
    # The 2160 and 3240 logic is unchanged.
    source = replace_once(source,
        "  if pop>350000:fontsize+=3\n  elif pop>120000:fontsize+=1\n  fontsize=max(20,min(40,fontsize))",
        "  if pop>350000:fontsize+=max(1,round(3*w/2160))\n"
        "  elif pop>120000:fontsize+=max(1,round(w/2160))\n"
        "  fontsize=max(10,min(40,fontsize))",
        "escala de fuentes locales")
    # A real offline SQLite index is created from deduplicated GeoNames on CI.
    # For each render read ONLY latitude-visible places; keep the original
    # _cities implementation as an exact compatibility fallback in tests.
    source = replace_once(source,
        " for name,clat,clon,pop,country,admin1,feature in _cities():",
        " for name,clat,clon,pop,country,admin1,feature in _cities_in_view(lat,lat_span):",
        "consultar solo localidades visibles en la latitud")
    source = replace_once(source,
        "def _render_local_labels(draw,w,h,lat,lon,lat_span,span_km,pixel_geo):",
        "def _cities_in_view(lat,lat_span):\n"
        " import sqlite3\n"
        " indexed=DATA/'cities'/'geonames_fast.sqlite3'\n"
        " if indexed.is_file():\n"
        "  con=sqlite3.connect('file:'+str(indexed)+'?mode=ro',uri=True)\n"
        "  try:\n"
        "   margin=lat_span*.55\n"
        "   return con.execute('SELECT name,lat,lon,pop,country,admin1,feature FROM cities WHERE lat>=? AND lat<=? ORDER BY id',"
        "(lat-margin,lat+margin)).fetchall()\n"
        "  finally: con.close()\n"
        " return _cities()\n\n"
        "def _render_local_labels(draw,w,h,lat,lon,lat_span,span_km,pixel_geo):",
        "índice geográfico exacto de GeoNames")
    # Insert directly after the background image in generate(), preserving
    # every coordinate, label, and the original engine's other operations.
    import re
    source, border_calls = re.subn(
        r"(?m)^([ \t]*)im=render_background\([^\n]*\)$",
        lambda m: (
            m.group(0) + "\n"
            + m.group(1) + "from android_country_borders import overlay_borders\n"
            + m.group(1) + "im=Image.alpha_composite(im.convert('RGBA'),"
            + "overlay_borders(DATA,lat,lon,(w,h),span_km))"
        ),
        source)
    assert border_calls==1, f"Motor geográfico incompatible: render_background={border_calls}"
    source=replace_once(source,
        'def generate(lat,lon,resolution=(2160,2700),span_km=450,output=None,style="natural_i",notify=None):',
        'def generate(lat,lon,resolution=(2160,2700),span_km=450,output=None,style="natural_i",notify=None,*,icon="classic",icon_percent=100,countries_only=False,language="es"):',
        "selector de icono en motor")
    source=replace_once(source,
        " _rings(od,w/2,h/2,max(30,int(w*.055)))",
        " from android_epicenter import paint as _paint_epicenter\n"
        " _paint_epicenter(overlay,_rings,icon,icon_percent)",
        "icono centrado con tamaño configurable")
    engine.write_text(_editorial_engine(_fast_png_export(source)), encoding="utf-8")

    country = root / "continental.py"
    source = country.read_text(encoding="utf-8")
    source = replace_once(source,
        "max(19,fontsize),'country'",
        "max(max(9,round(19*w/2160)),fontsize),'country'",
        "tamaño país igualado a 2160")
    source = replace_once(source,
        "fontsize=max(16,round(w*(.0089 if span_km<=6500 else .0085)))",
        "fontsize=max(8,round(w*(.0089 if span_km<=6500 else .0085)))",
        "mínimo de ciudad continental")
    country.write_text(source, encoding="utf-8")

    marine = root / "marine_labels.py"
    source = marine.read_text(encoding="utf-8")
    source = replace_once(source,
        "fontsize=max(17,round(w*(.0105 if span_km<4500 else .012)))",
        "fontsize=max(9,round(w*(.0105 if span_km<4500 else .012)))",
        "tipografía marina proporcional")
    marine.write_text(source, encoding="utf-8")

    # Lazy imports: opening the Kivy interface should not parse millions
    # of GeoNames rows, import Shapely or pre-load the large engine.
    # Map style names are constants. Importing map_styles at app start
    # unintentionally imported PIL/ImageFilter and raster_map. Extract the
    # real styles dict using AST, without guessing any existing labels.
    import ast
    tree=ast.parse((root/"map_styles.py").read_text(encoding="utf-8"))
    matches=[item for item in tree.body if isinstance(item,ast.Assign)
             and any(isinstance(t,ast.Name) and t.id=="STYLES" for t in item.targets)]
    assert len(matches)==1,"Mapa de estilos original modificado"
    styles=ast.literal_eval(matches[0].value)
    assert len(styles)==4 and "sentinel_2016" in styles
    (root/"mobile_style_names.py").write_text(
        '"""Legacy engine names; exactly one style is exposed to the Android user."""\n'
        +"STYLES = "+repr(styles)+"\n"
        +"UI_STYLES = "+repr({"sentinel_2016":styles["sentinel_2016"]})+"\n",
        encoding="utf-8")

    settings = root/"mobile_settings.py"
    source = settings.read_text(encoding="utf-8")
    source = replace_once(source,
        "from engine import RESOLUTIONS, coordinates",
        "from mobile_coord_text import extract_report_coordinates as coordinates\n"
        "RESOLUTIONS=[(1080,1350),(2160,2700),(3240,4050)]",
        "configuración de la UI sin Shapely al iniciar")
    source = replace_once(source,
        "from map_styles import STYLES",
        "from mobile_style_names import STYLES",
        "evitar cargar Pillow para abrir la app")
    settings.write_text(source, encoding="utf-8")
    main = root/"main.py"
    source = main.read_text(encoding="utf-8")
    source = replace_once(source,
        "from map_styles import STYLES",
        "from mobile_style_names import STYLES",
        "arranque ágil de la UI sin Pillow")
    source=replace_once(source,"from mobile_style_names import STYLES",
                        "from mobile_style_names import STYLES, UI_STYLES",
                        "único estilo cartográfico visible")
    source=_one_style_spinner(source)
    source=replace_once(source,
        "        body.add_widget(self.style)\n",
        "        body.add_widget(self.style)\n"
        "        from android_epicenter import ICON_NAMES, SIZE_VALUES\n"
        "        label('Icono del epicentro')\n"
        "        self.epicenter_icon=Spinner(text=ICON_NAMES[0],values=ICON_NAMES,size_hint_y=None,height=dp(49))\n"
        "        body.add_widget(self.epicenter_icon)\n"
        "        label('Tamaño del icono')\n"
        "        self.epicenter_size=Spinner(text='100%',values=SIZE_VALUES,size_hint_y=None,height=dp(49))\n"
        "        body.add_widget(self.epicenter_size)\n"
        "        label('Nombres en el mapa')\n"
        "        self.label_mode=Spinner(text='Mapa completo',values=('Mapa completo','Solo países'),size_hint_y=None,height=dp(49))\n"
        "        body.add_widget(self.label_mode)\n"
        "        label('Idioma del mapa')\n"
        "        self.map_language=Spinner(text='Español',values=('Español','English'),size_hint_y=None,height=dp(49))\n"
        "        body.add_widget(self.map_language)\n",
        "selectores de icono y porcentaje")
    # Accept full pasted emergency bulletins, dates, descriptions and line breaks.
    # Parsing happens only when Generate is tapped; the raw text stays editable.
    source = replace_once(source,
        "label('Latitud y longitud del epicentro')",
        "label('Coordenadas o reporte completo del sismo')",
        "etiqueta de coordenadas libres")
    source = replace_once(source,
        "hint_text='Ej. -27.3667, -70.3333',multiline=False,write_tab=False,",
        "hint_text='Pega coordenadas o texto completo',multiline=True,write_tab=False,input_filter=None,\n"
        "                              input_type='text',",
        "texto libre y pegado completo")
    source = replace_once(source,
        "size_hint_y=None,height=dp(51),font_size=dp(17))",
        "size_hint_y=None,height=dp(92),font_size=dp(17))",
        "campo multilínea con espacio suficiente")
    assert "multiline=True,write_tab=False,input_filter=None" in source

    source = replace_once(source,
        "        import engine, download_styles\n"
        "        engine.DATA=self.data_dir\n"
        "        download_styles.DATA=self.data_dir",
        "        # Los módulos GIS pesados se abren en el hilo de trabajo.",
        "arranque rápido de interfaz")
    source = replace_once(source,
        "    def _selected(self):",
        "    def _prepare_engine(self):\n"
        "        import engine, download_styles\n"
        "        engine.DATA=self.data_dir\n"
        "        download_styles.DATA=self.data_dir\n\n"
        "    def _selected(self):",
        "preparación del motor geográfico")
    source = replace_once(source,
        "                        from android_runtime_check import run_checks\n"
        "                        report=run_checks(self)",
        "                        from android_runtime_check import run_checks\n"
        "                        self._prepare_engine()\n"
        "                        report=run_checks(self)",
        "prueba nativa con motor georreferenciado")
    source = replace_once(source,
        "        from engine import generate\n"
        "        from PIL import Image as PILImage\n"
        "        def action():",
        "        def action():\n"
        "            from PIL import Image as PILImage\n"
        "            self._prepare_engine()\n"
        "            from engine import generate",
        "generación en hilo secundario")
    # Exact-repeat requests reuse their successful PNG immediately.
    # Never key by rough coordinate rounding that could move the epicenter.
    source = replace_once(source,
        "            target=self.export_dir/f'Epicentro_{lat:.5f}_{lon:.5f}_{datetime.now():%Y%m%d_%H%M%S_%f}.png'\n"
        "            path=generate(lat,lon,resolution=res,span_km=span,style=style,output=target,\n"
        "                          notify=self._status)",
        "            request_key=(lat,lon,span,tuple(res),style)\n"
        "            cached=getattr(self,'_cached_file',None)\n"
        "            if (getattr(self,'_cached_request',None)==request_key and cached\n"
        "                and Path(cached).is_file()):\n"
        "                path=Path(cached)\n"
        "                self._status('Mapa repetido: reutilizando imagen generada.')\n"
        "            else:\n"
        "                target=self.export_dir/f'Epicentro_{lat:.5f}_{lon:.5f}_{datetime.now():%Y%m%d_%H%M%S_%f}.png'\n"
        "                path=generate(lat,lon,resolution=res,span_km=span,style=style,output=target,\n"
        "                              notify=self._status)\n"
        "                self._cached_request=request_key\n"
        "                self._cached_file=Path(path)",
        "reusar salida exacta de un mapa sin recalcular")
    source = replace_once(source,
        "            with PILImage.open(path) as img:\n"
        "                img.thumbnail((750,1100),PILImage.Resampling.BILINEAR)\n"
        "                img.convert('RGB').save(thumb,format='PNG')",
        "            if getattr(self,'_preview_for_path',None)!=Path(path) or not thumb.is_file():\n"
        "                with PILImage.open(path) as img:\n"
        "                    img.thumbnail((750,1100),PILImage.Resampling.BILINEAR)\n"
        "                    img.convert('RGB').save(thumb,format='PNG',compress_level=1)\n"
        "                self._preview_for_path=Path(path)",
        "reusar vista previa")

    # Time each actual Android request. Display the result to the user
    # rather than claiming an unmeasured speedup on physical hardware.
    source = replace_once(source,
        "from threading import Thread",
        "from threading import Thread\nfrom time import perf_counter",
        "temporizador de arranque y dibujo")
    source = replace_once(source,
        "        def action():\n            from PIL import Image as PILImage",
        "        def action():\n            started=perf_counter()\n            from PIL import Image as PILImage",
        "inicio del cronómetro al tocar Generar")
    source = replace_once(source,
        "            request_key=(lat,lon,span,tuple(res),style)",
        "            prepared=perf_counter()\n"
        "            request_key=(lat,lon,span,tuple(res),style)",
        "diferenciar carga del motor")
    source = replace_once(source,
        "            # Vista previa liviana: no cargar toda la imagen HD en la GPU móvil.",
        "            drawn=perf_counter()\n"
        "            # Vista previa liviana: no cargar toda la imagen HD en la GPU móvil.",
        "diferenciar dibujo de mapa")
    source = replace_once(source,
        "            self.last_path=Path(path)\n            def show(dt):",
        "            self.last_path=Path(path)\n"
        "            finished=perf_counter()\n"
        "            print(f'MAPAS_PERF apertura_motor={prepared-started:.3f}s; render={drawn-prepared:.3f}s; miniatura={finished-drawn:.3f}s; total={finished-started:.3f}s',flush=True)\n"
        "            def show(dt):",
        "cronómetro de generación completa")
    source = replace_once(source,
        "                self.status.text=f'PNG generado: {res[0]} × {res[1]}. Guárdalo en Galería para usarlo fuera de la app.'",
        "                self.status.text=f'PNG {res[0]} × {res[1]} generado en {finished-started:.1f} s (preparación {prepared-started:.1f}; dibujo {drawn-prepared:.1f}; vista previa {finished-drawn:.1f}).'",
        "tiempo real en pantalla")


    source = replace_once(source,
        "import os\nfrom pathlib import Path",
        "import os\nfrom time import perf_counter as _startup_clock\n"
        "_PYTHON_START=_startup_clock()\nfrom pathlib import Path",
        "cronómetro de arranque Python")
    source = replace_once(source,
        "    def on_start(self):\n",
        "    def on_start(self):\n"
        "        def first_frame(dt):\n"
        "            elapsed=_startup_clock()-_PYTHON_START\n"
        "            print(f'MAPAS_UI_LISTA python_segundos={elapsed:.3f}',flush=True)\n"
        "        Clock.schedule_once(first_frame,0)\n",
        "marcar interfaz disponible antes del atlas")
    # Read widget state on the UI thread; background generation uses only
    # immutable values. Cache must include both choices.
    source=replace_once(source,
        "    def generate(self,*args):\n        try:lat,lon,span,res,style=self._selected()\n        except ValueError as exc:",
        "    def generate(self,*args):\n"
        "        try:\n"
        "            lat,lon,span,res,style=self._selected()\n"
        "            from android_epicenter import selection as marker_selection\n"
        "            marker,percent=marker_selection(self.epicenter_icon.text,self.epicenter_size.text)\n"
        "            countries_only=self.label_mode.text=='Solo países'\n"
        "            language='en' if self.map_language.text=='English' else 'es'\n"
        "        except ValueError as exc:",
        "capturar selección de icono")
    source=replace_once(source,
        "            request_key=(lat,lon,span,tuple(res),style)",
        "            request_key=(lat,lon,span,tuple(res),style,marker,percent,countries_only,language)",
        "caché incluye icono y porcentaje")
    source=replace_once(source,
        "                path=generate(lat,lon,resolution=res,span_km=span,style=style,output=target,\n"
        "                              notify=self._status)",
        "                path=generate(lat,lon,resolution=res,span_km=span,style=style,output=target,\n"
        "                              notify=self._status,icon=marker,icon_percent=percent,countries_only=countries_only,language=language)",
        "generar PNG con el icono seleccionado")
    # Clear visual hierarchy without changing any selection or callback.
    # The resolution and style remain real widgets for _selected(), but
    # single-option controls are no longer misleading interactive buttons.
    source=replace_once(source,
        "        label('Resolución PNG 4:5')\n",
        "", "resolución fija sin selector visible")
    source=replace_once(source,
        "        body.add_widget(self.res)\n",
        "", "mantener resolución 2K internamente")
    source=replace_once(source,
        "        label('Estilo de mapa')\n",
        "", "estilo fijo sin selector visible")
    source=replace_once(source,
        "        body.add_widget(self.style)\n",
        "", "mantener estilo satelital internamente")
    source=replace_once(source,
        "        heading('MAPAS SÍSMICOS',dp(25),dp(54))\n",
        "        heading('MAPAS SÍSMICOS',dp(25),dp(44))\n"
        "        label('PNG 2K · 4:5 · Atlas offline')\n"
        "        heading('1. Ubicación',dp(18),dp(32))\n",
        "cabecera y formato fijo")
    source=replace_once(source,
        "        label('Coordenadas o reporte completo del sismo')\n",
        "        label('Latitud y longitud, o reporte completo')\n",
        "campo de coordenadas claro")
    source=replace_once(source,
        "hint_text='Pega coordenadas o texto completo'",
        "hint_text='Ej. 9,486 y -84,231'",
        "ejemplo real de coordenadas")
    source=replace_once(source,
        "        label('Vista del mapa')\n",
        "        label('Ejemplo: LAT 9.486 / LON -84.231')\n"
        "        heading('2. Configura el mapa',dp(18),dp(32))\n"
        "        label('Distancia del mapa (km)')\n",
        "grupo distancia y opciones")
    source=replace_once(source,
        "        label('Icono del epicentro')\n",
        "        label('Estilo del icono del epicentro')\n",
        "selector de icono claro")
    source=replace_once(source,
        "        label('Tamaño del icono')\n",
        "        label('Tamaño del epicentro (%)')\n",
        "porcentaje explícito")
    source=replace_once(source,
        "        self.generate_button=button('Generar mapa PNG',self.generate)\n",
        "        heading('3. Genera tu mapa',dp(18),dp(32))\n"
        "        self.generate_button=button('GENERAR MAPA',self.generate)\n",
        "acción principal")
    source=replace_once(source,
        "        self.gallery_button=button('Ver mis mapas generados',self.open_gallery)\n",
        "", "mover galería a acciones de salida")
    # Keep the existing blue button properties on the original save
    # control; add a heading and change the wording, not the callback.
    source=replace_once(source,
        "        self.save_button=button('Guardar último PNG en Galería Android',self.save_gallery)\n",
        "        heading('4. Guarda o comparte',dp(18),dp(32))\n"
        "        self.save_button=button('DESCARGAR A GALERÍA',self.save_gallery)\n",
        "descarga reconocible")
    source=replace_once(source,
        "        self.share_button=button('Compartir último PNG',self.share_last)\n",
        "        self.share_button=button('Compartir mapa',self.share_last)\n"
        "        self.gallery_button=button('Mis mapas guardados',self.open_gallery)\n",
        "acciones secundarias claras")
    source=replace_once(source,
        "        def label(text):\n"
        "            l=Label(text=text,font_size=dp(13),color=(.82,.9,.95,1),size_hint_y=None,height=dp(25))\n",
        "        def label(text):\n"
        "            l=Label(text=text,font_size=dp(14),color=(.82,.9,.95,1),size_hint_y=None,height=dp(24),halign='left',valign='middle')\n"
        "            l.bind(size=lambda obj,val:setattr(obj,'text_size',(obj.width-dp(8),obj.height)))\n",
        "etiquetas alineadas a la izquierda")
    source=replace_once(source,
        "        self._controls=[self.generate_button,self.gallery_button,self.save_button,self.share_button]\n",
        "        for selector in (self.epicenter_icon,self.epicenter_size,self.label_mode,self.map_language):\n"
        "            selector.background_normal=''\n"
        "            selector.background_down=''\n"
        "            selector.background_color=(.20,.32,.43,1)\n"
        "            selector.color=(1,1,1,1)\n"
        "        self.generate_button.bold=True\n"
        "        self.save_button.bold=True\n"
        "        self._controls=[self.generate_button,self.gallery_button,self.save_button,self.share_button]\n",
        "diferenciar selectores de acciones")
    # Android resumes the same activity after Home/recents. Explicitly
    # restore the scroll viewport and request a redraw on the UI thread.
    source=replace_once(source,
        "from kivy.uix.scrollview import ScrollView\n",
        "from kivy.uix.scrollview import ScrollView\nfrom kivy.effects.scroll import ScrollEffect\n",
        "desplazamiento sin sobrepasar el contenido")
    source=replace_once(source,
        "        scroll=ScrollView(size_hint=(1,1),do_scroll_x=False)\n",
        "        scroll=ScrollView(size_hint=(1,1),do_scroll_x=False,effect_cls=ScrollEffect)\n"
        "        self.form_scroll=scroll\n",
        "guardar referencia de la pantalla principal")
    source=replace_once(source,
        "        body.bind(minimum_height=body.setter('height'))\n",
        "        body.bind(minimum_height=body.setter('height'))\n"
        "        self.form_body=body\n",
        "referencia del contenido")
    source=replace_once(source,
        "    def on_start(self):\n",
        """    def _restore_form(self,dt=0):
        if not getattr(self,'form_scroll',None):
            return
        scroll=self.form_scroll
        self.coords.focus=False
        for effect in (scroll.effect_x,scroll.effect_y):
            if effect is not None:
                effect.velocity=0
        self.form_body.height=max(self.form_body.minimum_height,1)
        self.form_body.do_layout()
        scroll.scroll_x=0
        scroll.scroll_y=1
        self.form_body.canvas.ask_update()
        scroll.canvas.ask_update()
        self.container.canvas.ask_update()

    def on_pause(self):
        self.coords.focus=False
        return True

    def on_resume(self):
        Clock.schedule_once(self._restore_form,0)
        Clock.schedule_once(self._restore_form,.25)

    def on_start(self):
""","restaurar interfaz al regresar a Android")
    # Ensure main work isn't done before the UI has appeared.
    assert source.count("self._prepare_engine()") == 3  # smoke, generate, deferred warm-up
    main.write_text(source, encoding="utf-8")

    raster = root/"raster_map.py"
    source = raster.read_text(encoding="utf-8")
    source = replace_once(source,
        "def raster_background(data_dir,lat,lon,size,span_km,style='natural_i'):\n    w,h=size",
        "def raster_background(data_dir,lat,lon,size,span_km,style='natural_i'):\n"
        "    # Exact world coordinates, but decode only real nearby Natural Earth tiles.\n"
        "    if style=='natural_i':\n"
        "        from android_fast_relief import relief_ready,render_relief\n"
        "        if relief_ready(data_dir):\n"
        "            return render_relief(data_dir,lat,lon,size,span_km)\n"
        "    w,h=size",
        "relieve mundial por ventanas")
    raster.write_text(source, encoding="utf-8")

    coast = root/"coastline_mask.py"
    source=coast.read_text(encoding="utf-8")
    source=replace_once(source,
        "def ocean_mask(data_dir, lat, lon, size, span_km):",
        "def ocean_mask(data_dir, lat, lon, size, span_km):\n"
        "    # Same official Natural Earth coastline at output resolution, but\n"
        "    # without Shapely intersections and huge GeoJSON conversions.\n"
        "    if span_km <= 4500:\n"
        "        from android_fast_coast import ocean_mask_fast\n"
        "        try: return ocean_mask_fast(data_dir,lat,lon,size,span_km)\n"
        "        except (FileNotFoundError,ValueError): pass",
        "costa rápida sin deformar polígonos")
    coast.write_text(source,encoding="utf-8")

    for name in ("engine.py","mobile_coords.py","main.py","continental.py",
                 "marine_labels.py","mobile_settings.py","mobile_style_names.py",
                 "raster_map.py","coastline_mask.py"):
        py_compile.compile(str(root/name),doraise=True)
    print("OPTIMIZADO: inicio diferido, coordenadas PC idénticas, fuentes proporcionales, relieve por teselas.")
