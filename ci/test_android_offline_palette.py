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
        # Beige must stay distinct from snow and retain perceptible variation.
        self.assertTrue(210 < sand[0] < 242 and 173 < sand[1] < 200 and 120 < sand[2] < 165, sand)
        self.assertEqual(snow, (255, 255, 255))
        # Desaturated ocean reference: deep blue, without neon saturation.
        self.assertTrue(0 <= sea[0] <= 10 and 36 < sea[1] < 58 and 80 < sea[2] < 115, sea)

    def test_deep_ocean_matches_user_reference_and_preserves_bathymetry(self):
        # User Mexico image: deep Pacific water near RGB(3,50,100).
        base = Image.new('RGB', (2,1), (99,70,46))
        sea = Image.new('RGB', (2,1))
        sea.putdata([(134,196,223),(143,205,231)])
        mask = Image.new('L',(2,1),255)
        out=recolor_physical_map(base,mask,'sentinel_2016',sea_source=sea)
        red,green,blue=out.getpixel((0,0))
        self.assertTrue(abs(red-4)<=5 and abs(green-50)<=6 and abs(blue-102)<=9,
                        (red,green,blue))
        self.assertNotEqual(out.getpixel((0,0)),out.getpixel((1,0)))

    def test_dark_forest_and_arid_hillshade_keep_detail(self):
        # Samples represent real-world-like colors, never packaged imagery.
        scene=Image.new('RGB',(4,1))
        scene.putdata(((22,41,9),(35,64,21),(100,70,40),(170,130,100)))
        sea=Image.new('L',scene.size,0)
        vivid=recolor_physical_map(scene,sea,'sentinel_2016')
        soft=recolor_physical_map(scene,sea,'sentinel_maps')
        rainforest=vivid.getpixel((0,0))
        arid=vivid.getpixel((2,0))
        bright_arid=vivid.getpixel((3,0))
        self.assertTrue(10 < rainforest[0] < 40 and 55 < rainforest[1] < 100, rainforest)
        self.assertTrue(120 < arid[0] < 170 and arid[0] > arid[1] > arid[2], arid)
        self.assertTrue(165 < bright_arid[0] < 215 and bright_arid[0] > arid[0], bright_arid)
        self.assertEqual(vivid.tobytes(),soft.tobytes(), 'Las zonas verdes y áridas mantienen los mismos tonos de la paleta mundial')

    def test_old_blue_marble_snow_is_styled_only_in_central_andes(self):
        old=Image.new('RGB',(24,30),(246,245,242))
        water=Image.new('L',old.size,0)
        base=recolor_physical_map(old,water,'sentinel_2016')
        central=recolor_physical_map(old,water,'sentinel_2016',
                                     view=(-32,-70,old.size,600))
        outside=recolor_physical_map(old,water,'sentinel_2016',
                                     view=(-8,-70,old.size,600))
        self.assertEqual(base.tobytes(),outside.tobytes(),
                         'No cambiar nieve fuera de la región solicitada')
        warm=central.getpixel((12,15))
        self.assertTrue(warm[0]>warm[1]>warm[2] and warm[0]<225,
                        'Blanco antiguo debe adoptar matiz de roca')
        self.assertEqual(old.getpixel((12,15)),(246,245,242))
        # This styling must never imply up-to-date observed snow coverage.
        self.assertEqual(central.size,old.size)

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
