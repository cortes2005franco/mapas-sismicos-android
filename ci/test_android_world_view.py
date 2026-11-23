"""Global view geometry, label policy and UI routing tests (no test maps shipped)."""
from math import isclose
from pathlib import Path
import pytest

from android_world_view import (world_xy, CONTINENTS, OCEANS,
                                STYLES, WORLD_SPAN)
from mobile_settings import VISTAS, selection, RES_TEXT
from map_styles import STYLES as PC_STYLES


def test_world_selection_is_true_360_degrees_and_keeps_existing_levels():
    choices=dict(VISTAS)
    assert choices["Mundial: todos los continentes"]==WORLD_SPAN
    assert choices["Intercontinental (8500 km)"]==8500
    for style,label in PC_STYLES.items():
        span,res,code=selection("Mundial: todos los continentes",RES_TEXT[0],label)
        assert (span,res,code)==(40000,(1080,1350),style)
        assert code in STYLES


def test_all_continents_real_geographic_world_coverage():
    assert len(CONTINENTS)==7
    assert all(-180<=lon<=180 and -90<=lat<=90 for _,lon,lat in CONTINENTS)
    assert len(OCEANS)>=5
    rect=(0,405,1080,540)
    for name,lon,lat in CONTINENTS:
        x,y=world_xy(lat,lon,rect)
        assert 0<=x<=1080 and 405<=y<=945, name
    for name,lon,lat in OCEANS:
        x,y=world_xy(lat,lon,rect)
        assert 0<=x<=1080 and 405<=y<=945, name


def test_chile_australia_and_world_borders_are_geometrically_exact():
    rect=(0,405,1080,540)
    assert world_xy(90,-180,rect)==pytest.approx((0,405))
    assert world_xy(-90,180,rect)==pytest.approx((1080,945))
    chile=world_xy(-33.4,-70.6,rect)
    australia=world_xy(-25.2,133.8,rect)
    assert chile==pytest.approx((328.2,775.2),abs=.01)
    assert australia==pytest.approx((941.4,750.6),abs=.01)
    assert chile[0]<australia[0]
    assert (rect[2]/rect[3])==2.0


@pytest.mark.parametrize("lat,lon",[(91,0),(-91,0),(0,181),(0,-181),
                                     (float("nan"),0)])
def test_invalid_global_coordinates_not_silently_moved(lat,lon):
    with pytest.raises(ValueError):
        world_xy(lat,lon,(0,405,1080,540))
