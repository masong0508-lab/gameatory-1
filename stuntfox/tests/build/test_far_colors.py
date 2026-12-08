"""Check SFW4 far colors with synthetic tiles and the production city renderer."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

STUNTFOX = Path(__file__).resolve().parents[2]
SRC = STUNTFOX / 'src'
sys.path.insert(0, str(STUNTFOX / 'tools'))
import mkfar  # noqa: E402
import mkpal  # noqa: E402
import mkplanet  # noqa: E402
import numpy as np  # noqa: E402
import mkworld  # noqa: E402


def surface_data(colors, tiles):
    """Put synthetic RGB5 colors and 32-by-32 tiles at the normal input offsets."""
    rom = bytearray(mkpal.PALETTE + 512)
    for i in range(256):
        r, g, b = colors.get(i, (31, 31, 0))
        struct.pack_into('<H', rom, mkpal.PALETTE + i * 2, r << 10 | g << 5 | b)
    for tile, pixels in tiles.items():
        if tile == mkpal.TEX_WATER:
            assert len(set(pixels)) == 1
            rom[mkpal.WATER:mkpal.WATER + 240 * 162] = bytes([pixels[0]]) * (240 * 162)
        else:
            at = mkpal.TILE_BANK + tile * 1024
            rom[at:at + 1024] = pixels
    return rom


class IslandColourTests(unittest.TestCase):
    def test_map_haze_uses_weighted_rgb_not_palette_index_average(self):
        pal = [(31, 0, 31)] * 256
        pal[0] = (13, 16, 19)  # perfect match but reserved
        pal[30] = (13, 16, 19)
        pal[31] = (13, 16, 19)  # first tie wins
        img = np.array([[[6, 10, 14], [14, 16, 18]]], dtype=float)
        # Mean 10,13,16; 25% haze gives 13,16.25,19.5.
        self.assertEqual(mkplanet.island_colour(img, pal), 30)


class NightIslandColourTests(unittest.TestCase):
    def test_night_haze_is_toward_the_night_horizon_in_the_night_palette(self):
        npal = [(31, 0, 31)] * 256
        npal[mkplanet.NIGHT_HORIZON] = (0, 2, 15)
        npal[40] = (3, 4, 7)     # 0.75 * (4, 5, 5) + 0.25 * (0, 2, 15) = (3, 4.25, 7.5)
        npal[41] = (4, 5, 5)     # the ground itself, unhazed
        img = np.full((2, 2, 3), (4.0, 5.0, 5.0))
        self.assertEqual(mkplanet.night_island_colour(img, npal), 40)

    def test_night_water_is_the_second_reflection(self):
        rom = surface_data({1: (20, 20, 30), 2: (0, 0, 0)}, {})     # (the wave tile is all 0: no displacement)
        rom[mkpal.WATER:mkpal.WATER + 240 * 162] = bytes([1]) * (240 * 162)
        rom[mkpal.WATER + 240 * 162:mkpal.WATER + 2 * 240 * 162] = bytes([2]) * (240 * 162)
        self.assertEqual(set(mkpal.tile_pixels(rom, mkpal.TEX_WATER)), {1})
        self.assertEqual(set(mkpal.tile_pixels(rom, mkpal.TEX_WATER, night=True)), {2})


class SurfaceColorTests(unittest.TestCase):
    def setUp(self):
        self.ctex = [0xffff] * (128 * 128)
        self.dtex = self.ctex.copy()

    def colors(self, palette, tiles):
        return mkfar.far_colours(surface_data(palette, tiles), self.ctex, self.dtex)

    def test_uses_deck_then_ground_with_x_major_records(self):
        self.ctex[11 * 128 + 19] = 1
        self.dtex[11 * 128 + 19] = 0  # Tile ID zero is a valid deck over tile 1.
        self.ctex[19 * 128 + 11] = 1
        self.dtex[19 * 128 + 11] = mkpal.TILE_IDS
        self.ctex[19 * 128 + 19] = mkpal.TILE_IDS
        colors = self.colors({6: (6, 8, 10), 14: (14, 14, 14),
                              21: (10, 13, 15), 22: (16, 17, 18)},
                             {0: bytes([6]) * 1024, 1: bytes([14]) * 1024})
        expected = bytearray(256)
        expected[1 * 16 + 2] = 21
        expected[2 * 16 + 1] = 22
        self.assertIsInstance(colors, bytes)
        self.assertEqual(colors, bytes(expected))

    def test_water_uses_screen_stride_and_the_native_wave_displacement(self):
        rom = surface_data({}, {})
        for y in range(162):
            for x in range(240):
                rom[mkpal.WATER + y * 240 + x] = (x + y * 13) & 255
        wave = mkpal.TILE_BANK + mkpal.WATER_ID * 1024
        rom[wave:wave + 1024] = bytes(range(256)) * 4
        px = mkpal.tile_pixels(rom, mkpal.TEX_WATER)
        for v, u in ((0, 0), (2, 9), (23, 29), (31, 31)):
            shift = (v * 32 + u) & 255
            screen_x = (2 * u + 1) * 240 // 64 + shift
            screen_y = (2 * v + 1) * 160 // 64 + screen_x // 240
            self.assertEqual(px[v * 32 + u], (screen_x % 240 + 13 * screen_y) & 255)

    def test_water_alias_and_canonical_tile_use_the_external_image(self):
        self.ctex[0] = mkpal.WATER_ID
        self.dtex[8] = mkpal.TEX_WATER
        colors = self.colors({6: (6, 8, 10), 21: (10, 13, 15)},
                             {mkpal.TEX_WATER: bytes([6]) * 1024})
        self.assertEqual(colors[:3], bytes([21, 21, 0]))

    def test_rgb_mean_counts_zero_index_texels_and_repeated_cells(self):
        self.ctex[:4] = [1, 2, 3, 3]
        colors = self.colors({0: (0, 0, 0), 3: (13, 14, 15), 7: (18, 19, 20),
                              8: (12, 13, 14), 125: (29, 5, 29), 200: (16, 16, 16)},
                             {1: bytes([0, 200]) * 512, 2: bytes(1024), 3: bytes([200]) * 1024})
        # The cell RGB means are 8, 0, 16, 16 in each channel. The hazed RGB is (13, 14, 15).
        # The mean of the palette indices is 125, which is an unrelated color.
        self.assertEqual(colors[0], 3)

    def test_search_weights_the_fractional_target_before_quantizing(self):
        self.ctex[0] = 1
        colors = self.colors({31: (12, 12, 12), 32: (13, 11, 13), 200: (9, 6, 6)},
                             {1: bytes([200]) * 1024})
        # The target is (12.25, 11, 12). The two weighted errors are 4.1875 and 3.6875.
        # Equal weights or rounding the target first would choose 31.
        self.assertEqual(colors[0], 32)

    def test_search_skips_zero_and_keeps_first_index_on_ties(self):
        self.ctex[0] = 1
        colors = self.colors({0: (25, 26, 27), 43: (24, 26, 27), 44: (26, 26, 27), 200: (26, 26, 26)},
                             {1: bytes([200]) * 1024})
        # Zero matches exactly. Both usable neighbors are one red step away.
        self.assertEqual(colors[0], 43)


class TileFarColourTests(unittest.TestCase):
    """pb_avg: a wall, roof or ground tile too far off to texture is drawn in the average of what
    its texels show, so it does not turn darker as its tiles come in."""
    PAL = [(0, 0, 0)] + [(31, 31, 31)] * 255

    def test_counts_zero_index_texels_as_drawn(self):
        # Half Payback's black (0), half white: what the wall shows averages to mid grey.
        self.assertEqual(mkpal.far_rgb(bytes([0, 9]) * 512, self.PAL), (15.5, 15.5, 15.5))

    def test_a_mesh_keeps_its_wires_colour(self):
        # A fence's holes are not drawn on it (it is drawn flat, in its wire's colour).
        self.assertEqual(mkpal.far_rgb(bytes([0, 9]) * 512, self.PAL, mesh=True), (31, 31, 31))

    def test_a_tile_of_nothing_but_zero_has_no_far_colour(self):
        self.assertIsNone(mkpal.far_rgb(bytes(1024), self.PAL))
        self.assertIsNone(mkpal.far_rgb(bytes(1024), self.PAL, mesh=True))


class SyntheticMap:
    """Map columns supplied to the real SFW4 builder without loading a cartridge."""
    def __init__(self):
        self.d = surface_data({6: (6, 8, 10), 21: (10, 13, 15)},
                              {tile: bytes([6]) * 1024 for tile in (0x2b, 0x0b, 1)})
        self.columns = [struct.pack('<BBBBHHBBBB4H', 0, 0, 0, 0, height, height,
                                    1, 0, tile, 0x10, 0, 0, 0, 0) + bytes(40)
                        for tile, height in ((0x2b, 0x100), (0x0b, 0x100), (1, 0x140), (0x0d, 0x100))]
        grid = [0] * (128 * 128)
        for sx, sz, column in ((2, 3, 1), (3, 2, 2), (3, 3, 3)):
            for x in range(sx * 8, sx * 8 + 8):
                for z in range(sz * 8, sz * 8 + 8):
                    grid[x * 128 + z] = column
        self.painted = {0: grid}

    def column(self, index):
        return self.columns[index]


class WorldFarRecordTests(unittest.TestCase):
    def test_packs_only_merge_drawable_colors_alongside_material_and_height(self):
        fixture = SyntheticMap()
        for merge, color in ((True, 21), (False, 0)):
            with self.subTest(merge=merge):
                world, _ = mkworld.build(fixture.d, merge=merge, rom=fixture, loops={0: []})
                far, next_section = struct.unpack_from('<II', world, 16 * 4)
                self.assertEqual(next_section - far, 256 * 4)
                records = list(struct.iter_unpack('<BBh', world[far:next_section]))
                self.assertEqual(records[0], (1, 0, 0))  # Road with a usable texture.
                self.assertEqual(records[2 * 16 + 3], (3, color, 0))  # Grass.
                self.assertEqual(records[3 * 16 + 2], (9, color, 512))  # Building.
                self.assertEqual(records[3 * 16 + 3], (3, 0, 0))  # Grass with an unavailable texture.


HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include "render.h"
#include "world.h"

/* No near objects are placed. The branches that use these tables are dormant. */
const s16 sin_table[4096];
#ifdef MERGE
#include "planet.h"
#include "tex.h"
const u32 rtab[2048];
const u8 pb_avg[TEX_IDS];
const u8 pl_island[NWORLD] = {88, 71, 93, 84, 102, 99, 95, 90, 87, 92, 96};
const u8 pl_island_night[NWORLD] = {18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8};
int sf_night(void) { return getenv("SF_NIGHT") != NULL; }   /* (merge.c: Payback's night palette is on) */
const u32 pb_mesh[(TEX_IDS + 31) / 32];
u8 pb_shade[3][256];
u8 pl_cover;
u16 pl_on;
int tex_on;
s32 tex_wall_far;
void tex_floor(TexFloor *fl, s32 h) { abort(); }
const u8 *tex_tile(int id) { abort(); }
void tex_wall_setup(TexWall *t, V3 o, V3 along, V3 down) { abort(); }
void __wrap_r_poly_tex(const V3 *v, int n, int color, int key, int bg, int type, const void *info)
{
    const TexFloor *fl = info;
    if (n != 4 || key || !bg || type != PT_FLOOR || fl->tab != world.ctex || fl->k != 65536) abort();
    printf("island %d %d %d %d", n, color, key, bg);
    for (int i = 0; i < n; i++) printf(" %d %d %d", v[i].x, v[i].y, v[i].z);
    puts("");
}
#else
u16 prop_k;
#endif

void __wrap_r_poly(const V3 *v, int n, int color, int key, int bg)
{
    printf("%d %d %d %d", n, color, key, bg);
    for (int i = 0; i < n; i++) printf(" %d %d %d", v[i].x, v[i].y, v[i].z);
    puts("");
}

int main(int argc, char **argv)
{
    static const Cell cells[CITY * CITY];
    static const u16 sectors[512], items[1];
    static u16 far[512];
    if (argc < 3 || argc > 4) return 2;
#ifdef MERGE
    static const u16 ctex[CITY * CITY];
    world.ctex = ctex;
    if (argc == 4) {
        tex_on = 1;
        world_grid = atoi(argv[3]);
    }
#endif
    world.cell = cells;
    world.sector = sectors;
    world.item = items;
    world.far = far;
    far[2 * (3 * 16 + 7)] = 0x5100;              /* empty */
    far[2 * (4 * 16 + 7)] = (atoi(argv[1]) << 8) | 3; /* grass */
    far[2 * (5 * 16 + 7)] = 0x5201;              /* road */
    r_nofog = atoi(argv[2]);
    cam.pos = v3(36864, 4096, 36864);
    cam.m = (M3){v3(ONE, 0, 0), v3(0, ONE, 0), v3(0, 0, ONE)};
    world_draw();
    return 0;
}
'''


class FarDrawingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = tempfile.TemporaryDirectory(prefix='stuntfox-far-colors-')
        cls.addClassCleanup(cls.directory.cleanup)
        work = Path(cls.directory.name)
        program = work / 'far_drawing.c'
        program.write_text(HARNESS)
        compiler = os.environ.get('HOSTCC', 'cc')
        cls.binaries = {}
        for mode in ('merge', 'standalone'):
            binary = work / mode
            sources = ['citydraw.c', 'render.c', 'world.c', 'loops.c']
            mode_flags = []
            if mode == 'merge':
                mode_flags = ['-DMERGE', '-Wl,--wrap=r_poly_tex']
                sources.append('settings.c')
            subprocess.run([compiler, '-std=gnu11', '-O2', '-ffunction-sections', '-fdata-sections',
                            '-Wno-attributes', '-Wno-pointer-to-int-cast', '-Wno-int-to-pointer-cast',
                            '-I', str(SRC), *mode_flags, str(program), *(str(SRC / name) for name in sources),
                            '-Wl,--gc-sections,--wrap=r_poly', '-o', str(binary)], check=True)
            cls.binaries[mode] = binary

    def assert_draw(self, mode, color, expected, no_fog=0):
        result = subprocess.run([self.binaries[mode], str(color), str(no_fog)], check=True,
                                capture_output=True, text=True, timeout=5)
        self.assertEqual(result.stdout.splitlines(), [
            '4 24 0 1 -4608 -512 -4608 11776 -512 -4608 11776 -512 11776 -4608 -512 11776',
            f'4 {expected} -1 1 -1024 -1024 5120 1024 -1024 5120 1024 -1024 7168 -1024 -1024 7168',
        ])

    def test_textured_island_uses_fixed_map_color_with_identical_geometry(self):
        for map_id, color in ((0, 88), (6, 95), (10, 96)):
            with self.subTest(map=map_id):
                result = subprocess.run([self.binaries['merge'], '201', '0', str(map_id)],
                                        check=True, capture_output=True, text=True, timeout=5)
                self.assertEqual(result.stdout.splitlines(), [
                    f'island 4 {0x100 | color} 0 1 -4608 -512 -4608 11776 -512 -4608 11776 -512 11776 -4608 -512 11776',
                    '4 457 -1 1 -1024 -1024 5120 1024 -1024 5120 1024 -1024 7168 -1024 -1024 7168',
                ])

    def test_textured_island_by_night_uses_the_night_haze(self):
        for map_id, color in ((2, 16), (6, 12)):
            with self.subTest(map=map_id):
                result = subprocess.run([self.binaries['merge'], '201', '0', str(map_id)],
                                        check=True, capture_output=True, text=True, timeout=5,
                                        env=dict(os.environ, SF_NIGHT='1'))
                self.assertEqual(result.stdout.splitlines()[0],
                                 f'island 4 {0x100 | color} 0 1 -4608 -512 -4608 11776 -512 -4608 11776 -512 11776 -4608 -512 11776')

    def test_merge_uses_raw_palette_index_without_changing_submission(self):
        self.assert_draw('merge', 201, 0x100 | 201)

    def test_zero_color_keeps_legacy_fog_and_minimum_fog(self):
        self.assert_draw('merge', 0, 63)
        self.assert_draw('merge', 0, 62, no_fog=1)

    def test_standalone_ignores_nonzero_color(self):
        self.assert_draw('standalone', 201, 63)


if __name__ == '__main__':
    unittest.main()
