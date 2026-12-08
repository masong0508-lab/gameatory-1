"""The tiles for the walls round the floors below the street (tools/sunkwall.py; citydraw.c sunk_wall)."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
import sunkwall

WATER = 3
GROUND = ('ground', 0, 0, 1, 1)


def unpack(data, nramps):
    mark, nsets = struct.unpack_from('<2H', data)
    index = list(data[4:4 + nramps])
    at = 4 + nramps + (nramps & 1)
    sets = [struct.unpack_from('<4H', data, at + 8 * k) for k in range(nsets)]
    assert len(data) == at + 8 * nsets
    return mark, index, sets


class SunkWalls(unittest.TestCase):
    n = 10

    def world(self):
        """a sunk road three cells long (x 2..4, z 4) in the ground, 1024 under the street"""
        cells = [GROUND] * (self.n * self.n)
        floor = ('ramp', -1024, -1024, 1, 2)
        for x in range(2, 5):
            cells[x * self.n + 4] = floor
        return cells, (2, 4, 5, 5, (-1024, -1024, 1, 2))

    def test_each_side_takes_the_face_of_the_columns_beside_it_toward_it(self):
        cells, ramp = self.world()
        n, asked = self.n, []

        def tile(i, face, low, high):
            asked.append((divmod(i, n), face, low, high))
            return 100 + face
        mark, index, sets = unpack(sunkwall.pack(cells, [ramp], n, tile, WATER), 1)
        self.assertEqual(mark, 0x5355)
        self.assertEqual(index, [0])
        # -z side: the cells at z 3 show their +z face; +x: the cell at x 5 its -x face; and so on
        self.assertEqual(sets, [(102, 103, 100, 101)])
        self.assertEqual(sorted(asked)[:3], [((1, 4), 1, -1024, 0), ((2, 3), 2, -1024, 0), ((2, 5), 0, -1024, 0)])
        self.assertEqual(len(asked), 3 + 1 + 3 + 1)

    def test_the_tile_most_of_a_side_has(self):
        cells, ramp = self.world()
        n = self.n
        tile = lambda i, face, low, high: 7 if i == 3 * n + 3 else 5
        _, _, sets = unpack(sunkwall.pack(cells, [ramp], n, tile, WATER), 1)
        self.assertEqual(sets, [(5, 5, 5, 5)])

    def test_a_side_without_a_tile_takes_the_one_the_others_have(self):
        cells, ramp = self.world()
        tile = lambda i, face, low, high: None if face == 2 else 9 if face == 1 else 4
        _, _, sets = unpack(sunkwall.pack(cells, [ramp], self.n, tile, WATER), 1)
        self.assertEqual(sets, [(4, 4, 4, 9)])

    def test_no_tile_at_all_keeps_the_flat_walls(self):
        cells, ramp = self.world()
        _, index, sets = unpack(sunkwall.pack(cells, [ramp], self.n, lambda *a: None, WATER), 1)
        self.assertEqual((index, sets), ([0xff], []))

    def test_no_wall_beside_a_floor_as_low(self):
        cells, ramp = self.world()
        n = self.n
        for z in (3, 5):
            for x in range(2, 5):
                cells[x * n + z] = ('ramp', -1024, -1024, 1, 2)
        asked = []

        def tile(i, face, low, high):
            asked.append(face)
            return 11
        _, _, sets = unpack(sunkwall.pack(cells, [ramp], n, tile, WATER), 1)
        self.assertEqual(sorted(asked), [1, 3])
        self.assertEqual(sets, [(11, 11, 11, 11)])

    def test_a_floor_beside_under_the_street_too_up_to_it(self):
        cells, ramp = self.world()
        n = self.n
        cells[1 * n + 4] = ('ramp', -512, -512, 1, 2)
        asked = []
        sunkwall.pack(cells, [ramp], n, lambda i, face, low, high: asked.append((i, low, high)) or 1, WATER)
        self.assertIn((1 * n + 4, -1024, -512), asked)

    def test_only_the_ramps_below_the_street(self):
        cells, sunk = self.world()
        ramps = [(0, 0, 1, 1, (0, 512, 2, 2)),              # a slope up from the street
                 sunk,
                 (6, 6, 7, 7, (-2048, -2048, 1, WATER)),    # a pool: its banks are draw_shore's
                 (8, 8, 9, 9, (-512, -256, 2 | 0x80, 2))]   # a deck's sloped top
        _, index, sets = unpack(sunkwall.pack(cells, ramps, self.n, lambda *a: 6, WATER), 4)
        self.assertEqual(index, [0xff, 0, 0xff, 0xff])
        self.assertEqual(len(sets), 1)

    def test_a_slope_down_asks_at_the_middle_of_each_side(self):
        n = self.n
        cells = [GROUND] * (n * n)
        cells[3 * n + 3] = ('ramp', -1024, 0, 3, 2)     # rises toward +x: -1024 at x0, 0 at x1
        asked = {}
        sunkwall.pack(cells, [(3, 3, 4, 4, (-1024, 0, 3, 2))], n,
                      lambda i, face, low, high: asked.setdefault(face, (low, high)) and 1, WATER)
        self.assertEqual(asked[1], (-1024, 0))          # the low end's side (-x): its neighbour's +x face
        self.assertEqual(asked[0], (-512, 0))           # along the slope
        self.assertNotIn(3, asked)                      # the top's side is at the street: no wall

    def test_sets_are_shared_and_the_index_padded(self):
        cells, ramp = self.world()
        again = (2, 4, 5, 5, ramp[4])
        data = sunkwall.pack(cells, [ramp, again, (0, 0, 1, 1, (0, 0, 1, 2))], self.n, lambda *a: 8, WATER)
        _, index, sets = unpack(data, 3)
        self.assertEqual(index, [0, 0, 0xff])
        self.assertEqual(sets, [(8, 8, 8, 8)])
        self.assertEqual(data[4 + 3], 0xff)


if __name__ == '__main__':
    unittest.main()
