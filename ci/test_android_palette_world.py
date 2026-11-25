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


def test_new_reference_ocean_shadows_and_teal_relief():
    photo=Image.new("RGB",(3,1),(90,70,50))
    physical=Image.new("RGB",(3,1))
    physical.putdata([(90,178,191),(134,196,223),(230,250,250)])
    mask=Image.new("L",photo.size,255)
    result=recolor_physical_map(photo,mask,"sentinel_2016",sea_source=physical)
    dark,mid,light=list(result.getdata())
    assert 0<=dark[0]<=3 and 38<=dark[1]<=46 and 60<=dark[2]<=70
    assert dark[1]<mid[1]<light[1] and dark[2]<mid[2]<light[2]


def test_full_resolution_color_lookup_preserves_pixels_and_detail():
    from offline_reference_palette import _land_colors, _land_lut
    colors=[(22,41,9),(56,92,20),(100,70,40),(221,193,158),
            (255,255,255),(230,235,240),(30,60,9)]
    scene=Image.new("RGB",(len(colors),1))
    scene.putdata(colors)
    for style in STYLE_CODES:
        exact=_land_colors(scene,style)
        fast=scene.filter(_land_lut(style))
        assert fast.size==scene.size
        assert fast.getpixel((4,0))==(255,255,255)
        for a,b in zip(exact.getdata(),fast.getdata()):
            assert max(abs(x-y) for x,y in zip(a,b))<=8,(style,a,b)
    # Actual 3K path: no reduction of the pixel grid, and no loss of a
    # one-pixel detail between two contrasting source colors.
    full=Image.new("RGB",(3240,4050),(56,92,20))
    full.putpixel((1620,2025),(221,193,158))
    result=recolor_physical_map(full,Image.new("L",full.size,0),"sentinel_2016")
    assert result.size==(3240,4050)
    assert result.getpixel((1620,2025))!=result.getpixel((1619,2025))
