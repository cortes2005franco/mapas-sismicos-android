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
    """Use the new catalog on installed Android data, keep legacy test paths."""
    import ast
    tree=ast.parse(source)
    generate=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=="generate")
    continental=set()
    for n in ast.walk(tree):
        if isinstance(n,ast.ImportFrom) and n.module=="continental":
            continental.update(a.asname or a.name for a in n.names)
    # The original generator imports continental rendering and calls the
    # local label renderer in mutually exclusive scale branches. Keep these
    # intact for original desktop/tests; on installed app render new labels.
    class Suppress(ast.NodeTransformer):
        def __init__(self): self.calls=[]
        def visit_Call(self,node):
            self.generic_visit(node)
            name=node.func.id if isinstance(node.func,ast.Name) else (
                 node.func.attr if isinstance(node.func,ast.Attribute) else "")
            is_continental=(name in continental or
                            ("continental" in name.lower() and ("label" in name.lower() or "render" in name.lower())))
            if name=="_render_local_labels" or is_continental:
                self.calls.append(name)
                return ast.IfExp(test=ast.Name(id="_editorial_labels_enabled",ctx=ast.Load()),
                                 body=ast.List(elts=[],ctx=ast.Load()),orelse=node)
            return node
    transform=Suppress()
    generate=transform.visit(generate)
    assert "_render_local_labels" in transform.calls and len(transform.calls)>=2,(
        transform.calls,ast.unparse(generate))
    # Insert once after the exact existing background/border composition,
    # before the original epicenter, marine names and attribution.
    anchor=[i for i,n in enumerate(generate.body)
            if isinstance(n,ast.Assign) and isinstance(n.value,ast.Call)
            and isinstance(n.value.func,ast.Attribute)
            and n.value.func.attr=="alpha_composite"
            and any(isinstance(c,ast.Call) and isinstance(c.func,ast.Name)
                    and c.func.id=="overlay_borders" for c in ast.walk(n.value))]
    assert len(anchor)==1,anchor
    patch=ast.parse("from android_editorial_labels import ready as _editorial_ready, draw_labels as _draw_editorial\n"
                    "_editorial_labels_enabled=_editorial_ready(DATA)\n"
                    "if _editorial_labels_enabled:\n"
                    "    from PIL import ImageDraw as _EditorialDraw\n"
                    "    _draw_editorial(_EditorialDraw.Draw(im),DATA,w,h,lat,lon,span_km)\n").body
    generate.body[anchor[0]+1:anchor[0]+1]=patch
    ast.fix_missing_locations(generate)
    lines=source.splitlines(keepends=True)
    source="".join(lines[:generate.lineno-1])+ast.unparse(generate)+"\n"+"".join(lines[generate.end_lineno:])
    ast.parse(source)
    print("Editorial: llamadas originales de ciudades sustituidas en Android:",transform.calls,flush=True)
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


    # Ensure main work isn't done before the UI has appeared.
    assert source.count("self._prepare_engine()") == 2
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
