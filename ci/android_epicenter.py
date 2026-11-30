"""Optional epicenter styles. The original renderer is the default, unchanged."""
from pathlib import Path
from functools import lru_cache

ICON_NAMES=("Actual (predeterminado)","Alternativo (ondas luminosas)")
SIZE_VALUES=("100%","110%","125%","150%","175%","200%","225%","250%","275%","300%")
DEFAULT_ICON=ICON_NAMES[0]

def selection(icon=DEFAULT_ICON,size="100%"):
    if icon not in ICON_NAMES or size not in SIZE_VALUES:
        raise ValueError("Selecciona un icono y un porcentaje válidos.")
    return ("classic" if icon==DEFAULT_ICON else "alternate"),int(size[:-1])

def validate(icon,percent):
    if icon not in ("classic","alternate") or percent not in tuple(int(x[:-1]) for x in SIZE_VALUES):
        raise ValueError("Icono o tamaño no admitido.")
    return percent/100

@lru_cache(maxsize=1)
def _source():
    from PIL import Image
    path=Path(__file__).resolve().parent/"assets"/"epicentro_alternativo.png"
    with Image.open(path) as im:
        return im.convert("RGBA")

@lru_cache(maxsize=12)
def _scaled(diameter):
    from PIL import Image
    original=_source()
    height=max(1,round(diameter*original.height/original.width))
    return original.resize((diameter,height),Image.Resampling.LANCZOS)

def paint(layer,original_rings,icon="classic",percent=100):
    from PIL import ImageDraw
    factor=validate(icon,percent)
    w,h=layer.size
    # Match the exact original radius at 100%. No change to the map extent.
    radius=max(30,int(w*.055))*factor
    if icon=="classic":
        original_rings(ImageDraw.Draw(layer),w/2,h/2,radius)
    else:
        sprite=_scaled(max(1,round(radius*2)))
        layer.alpha_composite(sprite,(round((w-sprite.width)/2),round((h-sprite.height)/2)))
    return layer
