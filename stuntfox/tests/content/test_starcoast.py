"""Check the standalone coastal layout in the SFW4 data the GBA consumes."""
import collections
import itertools
import struct
import unittest

import common
import mkworld as world


class StarCoastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, _ = world.build(None, star_coast=True)
        cls.header = struct.unpack_from('<26I', cls.data)
        cls.cells = list(struct.iter_unpack('<hhBB', cls.data[cls.header[15]:cls.header[16]]))

    def cell(self, x, z):
        return self.cells[x * 128 + z]

    def test_every_street_is_connected_to_both_stadium_gates(self):
        roads = {(x, z) for x in range(128) for z in range(128)
                 if self.cell(x, z) == (0, 0, 1, world.M_ROAD)}
        self.assertTrue({(39, 36), (80, 36)} <= roads)
        todo = collections.deque([(39, 36)])
        seen = set(todo)
        while todo:
            x, z = todo.popleft()
            for p in ((x - 1, z), (x + 1, z), (x, z - 1), (x, z + 1)):
                if p in roads and p not in seen:
                    seen.add(p)
                    todo.append(p)
        self.assertEqual(len(roads - seen), 0)
        self.assertGreater(max(z for _, z in roads) - min(z for _, z in roads), 100)

        # main.c's two spawns, the east-west run through the loop, and both exits.
        self.assertEqual(self.cell(46, 38)[:3], (0, 0, 1))
        for x in range(39, 81):
            self.assertEqual(self.cell(x, 36)[:3], (0, 0, 1))
        self.assertEqual(self.header[4], 1)
        self.assertEqual(struct.unpack_from('<iiB', self.data, self.header[12]), (60 * 1024, 37376, 1))

    def test_waterfront_street_keeps_a_continuous_building_frontage(self):
        # Moving north/south, a car can follow a single kerb at street level past
        # adjoining buildings for more than half of the playable map.
        longest = 0
        for x in range(2, 128):
            frontage = (self.cell(x, z)[3] == world.M_ROAD and
                        self.cell(x - 1, z)[3] == world.M_KERB and
                        self.cell(x - 2, z)[1] > 384 for z in range(128))
            for on, run in itertools.groupby(frontage):
                if on:
                    longest = max(longest, sum(run))
        self.assertGreater(longest, 64)

    def test_one_eastern_coast_has_a_surface_and_a_submerged_floor(self):
        shoreline = []
        for z in range(128):
            water = [x for x in range(128) if self.cell(x, z)[2] == world.SHAPE_WATER]
            self.assertTrue(water)
            self.assertEqual(water, list(range(water[0], 128)))
            floor, surface, _, _ = self.cell(water[0], z)
            self.assertLess(floor, surface)
            self.assertLessEqual(surface, 0)
            shoreline.append(water[0])
        self.assertGreater(max(shoreline) - min(shoreline), 5)
