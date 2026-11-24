"""International borders are always from authentic coordinates, at all levels."""
from pathlib import Path
import shapefile
from android_country_borders import overlay_borders
from mobile_settings import VISTAS


def test_all_ten_map_scales_have_real_projected_international_lines(tmp_path):
    folder=tmp_path/"countries"
    folder.mkdir()
    with shapefile.Writer(str(folder/"ne_10m_test_boundary"),shapeType=shapefile.POLYLINE) as f:
        f.field("NAME","C")
        f.line([[[-0.4,-1.0],[0.2,0],[0.6,1.0]]])
        f.record("Boundary fixture - never bundled")
    assert len(VISTAS)==10
    assert all(span<40000 for _,span in VISTAS)
    for _,span in VISTAS:
        layer=overlay_borders(tmp_path,0,0,(1080,1350),span)
        assert layer.mode=="RGBA" and layer.size==(1080,1350)
        assert layer.getbbox() is not None, span


def test_missing_boundary_fixture_does_not_move_image():
    blank=overlay_borders(".",0,0,(1080,1350),450)
    assert blank.size==(1080,1350)
