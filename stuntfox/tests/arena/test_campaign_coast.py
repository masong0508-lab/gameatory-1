"""The original game and the merged renderer must agree on the connected quay."""
import struct
import tempfile
import unittest
from pathlib import Path

import common
import atlas
import gen
import minimap
import mksolo
import mkworld
import s2build
import starcoast
from paybackmod.mapcodec import decode, COLUMN_BASE


@common.needs_rom
class CampaignCoastTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom = common.fresh_rom()
        mksolo.add_phones(cls.rom)
        cls.before = (cls.rom.painted.get(6) or cls.rom.grid(6))[:]
        s2build.pre_world(cls.rom, common.rom_bytes())
        pointers, _ = decode(cls.rom.d, 6)
        cls.after = [(p - COLUMN_BASE) // 60 for p in pointers]

    def column(self, x, z):
        return self.rom.column(self.after[x * 128 + z])

    def test_native_street_reaches_the_two_way_waterfront(self):
        for z in range(17, 41):
            self.assertEqual(self.column(58, z)[3] & 15, 1, z)
            self.assertEqual(self.column(59, z)[3] & 15, 4, z)
        for x in range(20, 90):
            if 57 <= x <= 60:
                continue
            self.assertEqual(self.column(x, 14)[3] & 15, 2, x)
            self.assertEqual(self.column(x, 15)[3] & 15, 8, x)
        self.assertEqual(self.rom.painted[6], self.after)
        # Cross both junctions from the original street and back. These are
        # Payback's floor and directional wall rules, independent of lane ink.
        for x, direction in ((58, 0), (59, 2)):
            for z in range(14, 45):
                recs = mkworld.pb_records(self.column(x, z))
                self.assertEqual(mkworld.pb_floor(recs, 1024, 1024, 0x100)[1], 0x100)
                for car in (False, True):
                    self.assertFalse(mkworld.pb_blocked(recs, direction, 0x100, car), (x, z, car))
        pic = minimap.read(self.rom.d, 6)
        self.assertEqual(pic[10][29], minimap.ROAD)
        self.assertEqual(pic[7][17], minimap.ROAD)

    def test_authored_warehouse_heights_and_native_collision_agree(self):
        coast, _ = starcoast.grid()
        world, _ = mkworld.build(common.rom_bytes(), merge=True, level=6, rom=self.rom)
        header = struct.unpack_from('<26I', world)
        for x in range(19, 91):
            source = coast[94 * 128 + 129 - x]
            want = (struct.unpack_from('<H', source, 6)[0] - 0x100) * 8
            self.assertGreater(want, 0)
            i = x * 128 + 12
            self.assertEqual(struct.unpack_from('<hh', world, header[15] + 6 * i), (want, want))
            recs = mkworld.pb_records(self.column(x, 12))
            self.assertTrue(mkworld.pb_blocked(recs, 0, 0x100, car=True), x)
            self.assertEqual(struct.unpack_from('<H', world, header[19] + 2 * i)[0], source[10])

    def test_original_land_objects_and_map_border_are_preserved(self):
        sea = self.before[55 * 128 + 29]
        changed = [i for i, (a, b) in enumerate(zip(self.before, self.after)) if a != b]
        self.assertGreater(len(changed), 1500)
        for i in changed:
            x, z = divmod(i, 128)
            self.assertTrue(0 < x < 127 and 0 < z < 127)
            if not (57 <= x <= 60 and 13 <= z <= 44):
                self.assertEqual(self.before[i], sea, (x, z))
            previous = self.rom.column(self.before[i])
            self.assertFalse(any(previous[k + 1] for k in (0, 20, 40)), (x, z))

    def test_cached_playable_map_reproduces_the_released_jobs(self):
        with tempfile.TemporaryDirectory() as cache:
            atlas.Atlas(self.rom, 6, cache)
            playable = atlas.Atlas.cached(cache, 6)
        self.assertEqual(playable.kind[54 * 128 + 12], 'building')
        generated = gen.build_map(6, playable, gen.hand_info()[6])
        content = Path(common.ROOT) / 'content'
        self.assertEqual(generated.places_text(), (content / 'maps/gen/m06.places').read_text())
        self.assertEqual(generated.sfm_text(), (content / 'missions/gen/m06.sfm').read_text())
