"""Extract trustworthy epicenter coordinates from complete Spanish/English reports.

The Kivy text box accepts any pasted text. The original PC parser remains the
authority for clean values, DMS validation, hemisphere signs, and range checks.
Never silently guess between multiple plausible coordinate locations.
"""
import re

from mobile_coords import coordinates as pc_coordinates

NUMBER = r"[+-]?\d{1,3}(?:[.,]\d+)?"
LAT_LABEL = re.compile(r"(?<![A-Z])(?:LATITUD|LATITUDE|LAT)(?![A-Z])\s*[:=]?\s*("+NUMBER+r")", re.I)
LON_LABEL = re.compile(r"(?<![A-Z])(?:LONGITUD|LONGITUDE|LONG|LON)(?![A-Z])\s*[:=]?\s*("+NUMBER+r")", re.I)
# DMS trailing hemisphere and signed decimal hemisphere tokens.
DMS = re.compile(
    r"(?<![\w.])\d{1,3}(?:[.,]\d+)?\s*[°º]\s*"
    r"(?:\d{1,2}(?:[.,]\d+)?\s*['′´])?\s*"
    r"(?:\d{1,2}(?:[.,]\d+)?\s*[\"″])?\s*[NSWEOS]\b", re.I
)
DIRECTION = re.compile(
    r"(?<![\w.])[+-]?\d{1,3}(?:[.,]\d+)?\s*°?\s*[NSWEOS]\b", re.I
)
# Unlabelled pairs need explicit signs: avoids magnitude/time/depth being
# mistaken for lat/lon. Also allow a comma/semicolon-separated positive
# latitude if the longitude has a sign.
SIGNED_PAIR = re.compile(
    r"(?<![\w.\d])([+-]\d{1,2}(?:[.,]\d+))\s*(?:[,;|]|\s+)\s*"
    r"([+-]\d{1,3}(?:[.,]\d+))(?![\d.])"
)
COMMA_PAIR = re.compile(
    r"(?<![\w.\d+-])([+]?[0-9]{1,2}(?:[.]\d+))\s*[,;|]\s*"
    r"([+-]\d{1,3}(?:[.]\d+))(?![\d.])"
)


# A complete pair can use decimal commas, decimal points, integer
# degrees, or mixed formats, with a clear separator. A final period is
# punctuation, not a change of precision. Never infer hemisphere.
PLAIN_PAIR=re.compile(
    r"\s*("+NUMBER+r")\s*(?:[;|/]|\by\b|\band\b|,|\s+)\s*"
    r"("+NUMBER+r")\s*\.?\s*",re.I)
# In longer reports, require an explicit conjunction and two decimal
# values, so a date, magnitude or depth is not treated as a coordinate.
WORD_PAIR=re.compile(
    r"(?<![\w.,\d+-])([+-]?\d{1,3}[.,]\d+)\s+(?:y|and)\s+"
    r"([+-]?\d{1,3}[.,]\d+)(?![\w\d]|[.,]\d)",re.I)

def _decimal_pair(first,second):
    lat,lon=(float(value.replace(",",".")) for value in (first,second))
    if not (-90<=lat<=90 and -180<=lon<=180):
        raise ValueError("Latitud entre -90 y 90; longitud entre -180 y 180.")
    return lat,lon

def _normalize(text):
    if not isinstance(text, str):
        raise ValueError("Pega un texto con latitud y longitud.")
    return (text.replace("−","-").replace("–","-").replace("—","-")
            .replace("′","'").replace("’","'").replace("″",'"')
            .replace("º","°"))


def _single(candidates):
    unique=[]
    for candidate in candidates:
        if candidate not in unique:
            unique.append(candidate)
    if len(unique) != 1:
        raise ValueError("Se encontraron varias ubicaciones posibles; indica LAT y LON para evitar errores.")
    return unique[0]


def extract_report_coordinates(text):
    """Return validated lat/lon without modifying or deleting any pasted text."""
    text=_normalize(text).strip()
    if not text:
        raise ValueError("Pega coordenadas o un reporte que las contenga.")
    # Handle explicit decimal pairs before the old parser, including
    # "9,486 y -84,231." from the user's actual report.
    plain=PLAIN_PAIR.fullmatch(text)
    if plain:
        return _decimal_pair(*plain.groups())
    # The original PC parser handles all other clean formats as before.
    try:
        return pc_coordinates(text)
    except ValueError:
        pass

    a=list(LAT_LABEL.finditer(text))
    b=list(LON_LABEL.finditer(text))
    if a or b:
        if not a or not b:
            raise ValueError("El reporte debe incluir LAT y LON con valores numéricos.")
        candidates=[]
        for lat in a:
            for lon in b:
                candidates.append(pc_coordinates(f"{lat.group(1)}; {lon.group(1)}"))
        return _single(candidates)

    dms=DMS.findall(text)
    if dms:
        if len(dms) != 2:
            raise ValueError("Se detectaron varios valores en grados; indica un solo epicentro.")
        return pc_coordinates(" | ".join(dms))
    direction=DIRECTION.findall(text)
    if direction:
        if len(direction) != 2:
            raise ValueError("Se requieren una latitud N/S y una longitud E/W/O.")
        return pc_coordinates(" | ".join(direction))

    candidates=[]
    for pattern in (SIGNED_PAIR, COMMA_PAIR, WORD_PAIR):
        for match in pattern.finditer(text):
            try:
                candidate=_decimal_pair(match.group(1),match.group(2))
            except ValueError:
                continue
            candidates.append(candidate)
    if not candidates:
        raise ValueError("No encontré dos coordenadas claras. Escribe latitud y longitud, por ejemplo: 9,486 y -84,231. También puedes usar LAT: -27.3 LON: -70.3.")
    return _single(candidates)
