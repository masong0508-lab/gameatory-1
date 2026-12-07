"""Regression checks for the native shoreline geometry packed into SFW4."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
import mkworld
import shorebank


class ShoreFaces(unittest.TestCase):
    def test_narrow_beach_inlet_keeps_its_individual_faces(self):
        n = 10
        wet = ('ramp', -6144, -2048, 6, 3)
        sand = ('ground', 0, 0, 1, 1)
        cells = [wet] * (n*n)
        # An eight-cell sea edge. Ends and midpoint are all open water.
        cells[6*n+3] = sand
        cells[7*n+3] = ('ramp', -2400, -1600, 3, 1)
        ramps = [(1, 4, 9, 5, (-2048, -2048, 1, 3))]
        seen = []
        def tile(i, side, low, high):
            seen.append((i, side))
            return 633 if i == 6*n+3 else 596
        data = shorebank.pack(cells, ramps, n, tile)
        self.assertEqual(struct.unpack_from('<2H', data), (0, 2))
        self.assertEqual(list(struct.iter_unpack('<BBhhH', data[4:])),
                         [(5 << 2, 1, 0, 0, 633), (6 << 2, 1, -2400, -1600, 596)])
        self.assertEqual(seen, [(6*n+3, 2), (7*n+3, 2)])

    # A step up to water standing higher (a weir) gets Payback's water tile from that water's column:
    # no colours, the ripple's offsets into the screen's reflection. On a wall that was random blocks.
    WATER = mkworld.TEX_WATER

    def step_world(self):
        n = 10
        cells = [('ramp', -6144, -2048, 6, 3)] * (n*n)
        cells[6*n+3] = ('ramp', -4096, 0, 6, 3)     # higher water beside the first pool: a step
        return n, cells

    def faces(self, data, nramps):
        return list(struct.iter_unpack('<BBhhH', data[2 * (nramps + 1):]))

    def test_a_step_up_to_higher_water_gets_its_pools_stone(self):
        n, cells = self.step_world()
        cells[3*n+5] = ('ground', 0, 0, 1, 1)
        ramps = [(1, 4, 9, 5, (-2048, -2048, 1, 3))]
        tile = lambda i, side, low, high: self.WATER if i == 6*n+3 else 633
        data = shorebank.pack(cells, ramps, n, tile, water_tile=self.WATER)
        self.assertEqual(self.faces(data, 1), [(5 << 2, 1, 0, 0, 633), (2 << 2 | 2, 1, 0, 0, 633)])

    def test_a_pool_of_steps_only_takes_the_maps_stone(self):
        n, cells = self.step_world()
        cells[2*n+8] = cells[4*n+8] = ('ground', 0, 0, 1, 1)
        ramps = [(1, 4, 9, 5, (-2048, -2048, 1, 3)), (1, 7, 9, 8, (-2048, -2048, 1, 3))]
        tile = lambda i, side, low, high: self.WATER if i == 6*n+3 else 215
        data = shorebank.pack(cells, ramps, n, tile, water_tile=self.WATER)
        self.assertEqual([f[4] for f in self.faces(data, 2)], [215, 215, 215])

    def test_no_stone_anywhere_leaves_the_step_flat(self):
        n, cells = self.step_world()
        data = shorebank.pack(cells, [(1, 4, 9, 5, (-2048, -2048, 1, 3))], n,
                              lambda i, side, low, high: self.WATER, water_tile=self.WATER)
        self.assertEqual(self.faces(data, 1), [(5 << 2, 1, 0, 0, 0xffff)])

    def test_without_a_water_tile_the_faces_are_as_given(self):
        n, cells = self.step_world()
        data = shorebank.pack(cells, [(1, 4, 9, 5, (-2048, -2048, 1, 3))], n,
                              lambda i, side, low, high: self.WATER)
        self.assertEqual(self.faces(data, 1), [(5 << 2, 1, 0, 0, self.WATER)])

    def test_no_vertical_wall_around_open_sea(self):
        cells = [('ramp', -6144, -2048, 6, 3)] * 4
        data = shorebank.pack(cells, [(0, 0, 2, 2, (-2048, -2048, 1, 3))], 2, None)
        self.assertEqual(data, bytes(4))

    def test_all_native_slope_orientations(self):
        for direction, expected in [(2, (0,0,10,10)), (3, (0,10,10,0)),
                                    (4, (10,10,0,0)), (5, (10,0,0,10))]:
            cell = ('ramp', 0, 10, direction, 1)
            for side, (a,b) in enumerate([(0,1),(1,2),(3,2),(0,3)]):
                self.assertEqual(shorebank.edge_heights(cell, side), (expected[a], expected[b]))

    def test_repeated_slopes_retain_their_cell_length(self):
        n = mkworld.N
        for d in range(2,6):
            key = (0, 128, d, 1)
            data = mkworld.greedy([], lambda i: key if i//n < 3 and i%n < 2 else None, 8, ramps=True)
            for x,z,x1,z1,_ in data:
                self.assertEqual(z1-z if d in (2,4) else x1-x, 1)
            self.assertEqual(sum((x1-x)*(z1-z) for x,z,x1,z1,_ in data), 6)
