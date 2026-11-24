"""Palette derived from supplied Mexico image, applies globally, not to UI/text."""
from PIL import Image
import pytest
from offline_reference_palette import recolor_physical_map, STYLE_CODES


@pytest.mark.parametrize("style",STYLE_CODES)
def test_marine_reference_color_same_everywhere(style):
    photo=Image.new("RGB",(8,8),(90,70,50))
    ocean=Image.new("RGB",(8,8),(134,196,223))
    sea_mask=Image.new("L",(8,8),255)
    for lat,lon in [(-32,-71),(15,-92),(-6,135),(39,142),(0,-179)]:
        out=recolor_physical_map(photo,sea_mask,style,sea_source=ocean,
                                 view=(lat,lon,(8,8),900))
        r,g,b=out.getpixel((4,4))
        assert 0<=r<=10 and 52<=g<=62 and 97<=b<=115,(style,lat,lon,(r,g,b))


@pytest.mark.parametrize("style",STYLE_CODES)
def test_earth_tones_tropical_green_and_arid_land(style):
    base=Image.new("RGB",(3,1))
    base.putdata([(56,92,20),(126,88,69),(255,255,255)])
    ocean=Image.new("L",base.size,0)
    out=recolor_physical_map(base,ocean,style)
    forest,sand,snow=list(out.getdata())
    assert forest[1]>forest[0]>forest[2]
    assert sand[0]>sand[1]>sand[2]
    assert snow==(255,255,255)
    assert out.size==base.size


def test_no_geography_or_user_overlay_edited():
    # Masks from genuine geography control which pixels can become sea.
    base=Image.new("RGB",(2,1),(126,88,69))
    mask=Image.new("L",(2,1))
    mask.putdata([0,255])
    physical=Image.new("RGB",(2,1),(134,196,223))
    out=recolor_physical_map(base,mask,"natural_i",sea_source=physical)
    assert out.size==(2,1)
    assert out.getpixel((0,0)) != out.getpixel((1,0))
