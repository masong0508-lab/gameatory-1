"""Check tools/mkwallmip.py's columns of averages with synthetic tiles and a synthetic world."""
from pathlib import Path
import re
import struct
import sys
import tempfile
import unittest

STUNTFOX = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(STUNTFOX / 'tools'))
import mkpal  # noqa: E402
import mkwallmip  # noqa: E402

BLACK, WHITE, GREY, RED, BLUE = 1, 2, 3, 4, 5
COLORS = {BLACK: (0, 0, 0), WHITE: (30, 30, 30), GREY: (15, 15, 15), RED: (30, 0, 0), BLUE: (0, 0, 30)}


def rom_with(tiles):
    """Synthetic RGB5 colours (others a far-off yellow) and 32-by-32 tiles at the normal input offsets."""
    rom = bytearray(mkpal.PALETTE + 512)
    for i in range(256):
        r, g, b = COLORS.get(i, (31, 31, 0))
        struct.pack_into('<H', rom, mkpal.PALETTE + i * 2, r << 10 | g << 5 | b)
    for tile, pixels in tiles.items():
        at = mkpal.TILE_BANK + tile * 1024
        rom[at:at + 1024] = bytes(pixels)
    return bytes(rom)


def world_with(sides):
    """A world with just its header and box sides' tiles (btex): one box per entry of 16 tile ids."""
    nbox = len(sides)
    head = bytearray(36 + 4 * 32)
    head[:4] = b'SFW4'
    struct.pack_into('<I', head, 4, nbox)
    struct.pack_into('<I', head, 36 + 4 * mkwallmip.BTEX, len(head))
    return bytes(head) + b''.join(struct.pack('<16H', *s) for s in sides)


class WallColumnTests(unittest.TestCase):
    def test_a_solid_tile_keeps_its_colour_in_every_column(self):
        cols = mkwallmip.strips(rom_with({7: [RED] * 1024}), [7])
        self.assertEqual(len(cols), mkwallmip.STRIPS)
        for col in cols:
            self.assertEqual(col, [RED] * 32)

    def test_columns_blur_and_rows_stay(self):
        # black and white texel by texel across each row; rows alternate between that and all red
        px = []
        for v in range(32):
            px += [RED] * 32 if v & 1 else [BLACK if u & 1 else WHITE for u in range(32)]
        cols = mkwallmip.strips(rom_with({9: px}), [9])
        for col in cols:
            self.assertEqual(col, [RED if v & 1 else GREY for v in range(32)])

    def test_each_width_averages_its_own_texels(self):
        # the left half of every row black, the right half white: across 8 texels each side keeps its colour,
        # across all 32 they meet in grey
        cols = mkwallmip.strips(rom_with({3: ([BLACK] * 16 + [WHITE] * 16) * 32}), [3])
        self.assertEqual(mkwallmip.WIDTHS, (8, 32))
        self.assertEqual([c[0] for c in cols], [BLACK, BLACK, WHITE, WHITE, GREY])

    def test_sides_come_from_every_box_and_skip_none(self):
        w = world_with([(5, 6, 0xffff, 0) + (5,) * 12, (0xffff,) * 15 + (mkpal.TILE_IDS + 3,), (12,) * 16])
        self.assertEqual(mkwallmip.world_sides(w), {5, 6, 12})

    def test_output_offsets_and_tile_bank(self):
        rom = rom_with({5: [BLUE] * 1024, 12: [WHITE] * 1024})
        worlds = [world_with([(5,) * 16]), world_with([(12,) * 16, (5,) * 16])]
        with tempfile.TemporaryDirectory() as d:
            out = str(Path(d) / 'pbwmip.c')
            n, size = mkwallmip.main(rom, worlds, out)
            text = Path(out).read_text()
        self.assertEqual((n, size), (2, 2 * mkwallmip.STRIPS * 32))
        of = [int(x) for x in re.search(r'pb_wmipof\[\d+\] = \{([^}]*)\}', text).group(1).replace('\n', ' ').split(',')
              if x.strip()]
        self.assertEqual(len(of), mkpal.TILE_IDS)
        self.assertEqual((of[5], of[12]), (1, 1 + mkwallmip.STRIPS))
        self.assertEqual(sum(1 for x in of if x), 2)
        self.assertIn('pb_wstrip[%d][32]' % (2 * mkwallmip.STRIPS), text)
        self.assertIn('pb_wtiles = 0x%08x;' % (0x08000000 + mkpal.TILE_BANK), text)


if __name__ == '__main__':
    unittest.main()
