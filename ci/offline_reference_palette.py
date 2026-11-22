"""Offline Natural Earth color grading for the reference-style seismic maps.

Geography comes from the original Natural Earth raster and coastline polygons;
this module changes only RGB values; it never moves geographic features.
A physical-color raster is NOT a categorical Sentinel land-cover product.
"""
from PIL import Image, ImageChops, ImageEnhance


def _scale(channel, multiplier, offset=0):
    return channel.point([max(0, min(255, round(i * multiplier + offset))) for i in range(256)])


def offline_reference_background(data_dir, lat, lon, size, span_km, style):
    """Render the two reference-style variants without any network access."""
    if style not in ('sentinel_2016', 'sentinel_maps'):
        raise ValueError('Unsupported offline color style: ' + str(style))
    from raster_map import raster_background
    from coastline_mask import ocean_mask
    base = raster_background(data_dir, lat, lon, size, span_km, style='natural_i').convert('RGB')
    mask = ocean_mask(data_dir, lat, lon, size, span_km)
    return recolor_physical_map(base, mask, style)


def recolor_physical_map(base, water_mask, style):
    """Preserve raster detail and coordinate alignment; change colors only."""
    base = base.convert('RGB')
    red, green, blue = base.split()
    green_mask = ImageChops.multiply(
        ImageChops.subtract(green, red).point([min(255, i * 11) for i in range(256)]),
        ImageChops.subtract(green, blue).point([min(255, i * 10) for i in range(256)]),
    )
    dry_mask = ImageChops.multiply(
        ImageChops.subtract(red, green).point([min(255, i * 12) for i in range(256)]),
        ImageChops.subtract(green, blue).point([min(255, i * 12) for i in range(256)]),
    )
    if style == 'sentinel_2016':
        forest = Image.merge('RGB', (_scale(red, .38, 4), _scale(green, .57, 7), _scale(blue, .29, 2)))
        sand = Image.merge('RGB', (_scale(red, .98), _scale(green, .82), _scale(blue, .71)))
        ocean = Image.merge('RGB', (_scale(red, .02), _scale(green, .23), _scale(blue, .65)))
        base = ImageEnhance.Contrast(base).enhance(1.06)
    elif style == 'sentinel_maps':
        forest = Image.merge('RGB', (_scale(red, .59, 9), _scale(green, .70, 11), _scale(blue, .41, 8)))
        sand = Image.merge('RGB', (_scale(red, .96), _scale(green, .90), _scale(blue, .78)))
        ocean = Image.merge('RGB', (_scale(red, .06), _scale(green, .36), _scale(blue, .72)))
        base = ImageEnhance.Contrast(base).enhance(1.02)
    else:
        raise ValueError('Unsupported offline color style: ' + str(style))
    land = Image.composite(forest, base, green_mask)
    land = Image.composite(sand, land, dry_mask)
    # Ocean is a genuine geographic mask. Lakes and glaciers remain untouched.
    return Image.composite(ocean, land, water_mask.convert('L'))
