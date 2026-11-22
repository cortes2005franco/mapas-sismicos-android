"""Checks for the offline visual fallback that preserves original map geometry."""
import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PIL import Image
from offline_reference_palette import recolor_physical_map, _tiled_world_background, atlas_ready
from map_styles import render_background


class OfflinePaletteAndroidTests(unittest.TestCase):
    def test_reference_colors_and_original_neutral_snow(self):
        im = Image.new('RGB', (4, 1))
        im.putdata(((150, 194, 134), (221, 193, 158),
                    (255, 255, 255), (137, 182, 208)))
        ocean = Image.new('L', (4, 1))
        ocean.putdata((0, 0, 0, 255))
        out = recolor_physical_map(im, ocean, 'sentinel_2016')
        self.assertEqual(out.size, (4, 1))
        green, sand, snow, sea = list(out.getdata())
        self.assertTrue(green[1] > green[0] > green[2], green)
        self.assertTrue(175 < sand[0] < 235 and 120 < sand[1] < 185, sand)
        self.assertEqual(snow, (255, 255, 255))
        self.assertTrue(sea[2] > 110 and sea[0] < 20 and sea[1] < 65, sea)

    def test_global_tiles_keep_peru_coordinates_and_cross_antimeridian(self):
        # Unit-test patterns are only test fixtures, never deployed map assets.
        with TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / 'satellite_world'
            folder.mkdir()
            meta = {'width': 240, 'height': 120, 'tile_size': 20}
            (folder/'manifest.json').write_text(json.dumps(meta), encoding='utf-8')
            for row in range(6):
                for col in range(12):
                    color=(20+col*17, 20+row*34, 65)
                    Image.new('RGB',(20,20),color).save(
                        folder/f'bmng_200406_r{row:02d}_c{col:02d}.jpg',
                        quality=99, subsampling=0)
            # No fixture may masquerade as real NASA atlas in a published APK.
            self.assertFalse(atlas_ready(root))
            im = _tiled_world_background(folder, -17.75, -69.71, (240,300), 1600,
                                          validate=False)
            self.assertEqual(im.size,(240,300))
            peru=im.getpixel((120,150))
            self.assertTrue(abs(peru[0]-(20+3*17))<9,peru)
            self.assertTrue(abs(peru[1]-(20+3*34))<9,peru)
            wrapped=_tiled_world_background(folder,0,179.7,(240,300),600,
                                             validate=False)
            self.assertTrue(wrapped.getpixel((20,150))[0]>180,
                            'West side must use tile at +179 degrees')
            self.assertTrue(wrapped.getpixel((220,150))[0]<40,
                            'East side must wrap to -179 degrees')

    def test_offline_fallback_does_not_download_or_change_dimensions(self):
        image = Image.new('RGB', (8, 6), (150, 194, 134))
        sea = Image.new('L', image.size, 0)
        with patch('satellite_cache.cached_or_region_satellite', side_effect=FileNotFoundError), \
             patch('raster_map.raster_background', return_value=image), \
             patch('coastline_mask.ocean_mask', return_value=sea), \
             patch('satellite_cache.prepare_satellite_region', side_effect=AssertionError('Must not download')):
            for style in ('sentinel_2016', 'sentinel_maps'):
                result = render_background('.', -27.36, -70.33, image.size, 450, style)
                self.assertEqual(result.size, image.size)
                self.assertNotEqual(result.getpixel((0, 0)), image.getpixel((0, 0)))

    def test_only_geographic_ocean_pixels_receive_ocean_colors(self):
        image = Image.new('RGB', (2, 1), (137, 182, 208))
        sea = Image.new('L', (2, 1))
        sea.putdata((0, 255))
        out = recolor_physical_map(image, sea, 'sentinel_2016')
        self.assertNotEqual(out.getpixel((0, 0)), out.getpixel((1, 0)))


if __name__ == '__main__':
    unittest.main()
