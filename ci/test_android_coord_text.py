"""Real-world formatted bulletins: keep coordinates and reject ambiguity."""
import pytest
from mobile_coord_text import extract_report_coordinates as extract

@pytest.mark.parametrize("text,expected", [
    ("-27.3667, -70.3333", (-27.3667,-70.3333)),
    ("9,486 y -84,231.", (9.486,-84.231)),
    ("9,486 y -84,231", (9.486,-84.231)),
    ("-9,486 y 84,231.", (-9.486,84.231)),
    ("9.486 and 84.231", (9.486,84.231)),
    ("9,486; -84,231", (9.486,-84.231)),
    ("9,486, -84,231", (9.486,-84.231)),
    ("9,486 -84,231", (9.486,-84.231)),
    ("9,486\n-84,231", (9.486,-84.231)),
    ("9.486 y −84,231.", (9.486,-84.231)),
    ("0 y 0.", (0,0)),
    ("90 y 180", (90,180)),
    ("-90 y -180", (-90,-180)),
    ("Reporte: 9,486 y -84,231. Magnitud 5.1", (9.486,-84.231)),
    ("35,68 y 139,69", (35.68,139.69)),
    ("-33,9 y 151,2", (-33.9,151.2)),
    ("-27,36 y -70,33", (-27.36,-70.33)),
    ("44°50’S 79°52’W", (-44-50/60,-79-52/60)),
    ("44°50'S 79°52'W", (-44-50/60,-79-52/60)),
    ("M 6.2 - 2026-11-23 02:40:57 UTC -27.3667 -70.3333 profundidad 20 km", (-27.3667,-70.3333)),
    ("Hora Local: 2026/11/20 22:24:09, mag: 5.0, Lat: -22.25, Lon: -68.67, Prof: 104.64", (-22.25,-68.67)),
    ("Información preliminar\nLatitud = -35.44560\nLongitud = -68.98886\nMagnitud 5.2", (-35.44560,-68.98886)),
    ("M 5.2, región de California. 36.5935 N | 121.2207 W", (36.5935,-121.2207)),
    ("Reporte sismo: 17°45'00.0\"S 69°42'36.0\"W; mag 5.4", (-17.75,-69.71)),
    ("M 4.2 a 10 km de Copiapó. (-27.3667, -70.3333) UTC 03:22", (-27.3667,-70.3333)),
    ("sismo magnitud 4.5: LAT -27,3667; LON -70,3333", (-27.3667,-70.3333)),
    ("Informe: 36.5935, -121.2207 / depth 20 km", (36.5935,-121.2207)),
])
def test_report(text,expected):
    lat,lon=extract(text)
    assert lat==pytest.approx(expected[0],abs=1e-6)
    assert lon==pytest.approx(expected[1],abs=1e-6)

@pytest.mark.parametrize("text", [
    "mag: 6.2 depth 140 km 2026-11-23T02:40:57",
    "M 6.2 -27.3 -70.4 y reporte secundario -25.0 -68.0",
    "Lat: -30.0 (no longitude yet)",
    "Lat: -95 Lon: -70.1",
    "91 y -84,231.",
    "9,486 y -181,231.",
    "Reporte: 9,486 y -84,231. Otro: 10,1 y -85,2.",
    "27°65'00.0\"S 70°21'36.0\"W",
])
def test_no_guessing(text):
    with pytest.raises(ValueError):
        extract(text)
