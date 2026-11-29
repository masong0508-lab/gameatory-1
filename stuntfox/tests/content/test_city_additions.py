"""Authored city additions: real content compiler, save-order compatibility and mission VM.

The synthetic atlas makes the compiler/VM checks ROM-free. The optional real-atlas
check independently checks the routes against the player's actual city geometry.
"""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import common
import atlas
import misfmt as F
import routes
import sfc


ADDITIONS = {'m0.city_relay': 301, 'm4.roof_orbit': 302}
ORIGINAL_ORDER = '695731b470aff92c577ae30452fbea95242bf1c4b98f1021dc09d854ec4f550b'
ROOT = Path(common.ROOT).resolve()


def additions():
    content = sfc.Content.load()
    content.missions = [m for m in content.missions if m.key() in ADDITIONS]
    if {m.key() for m in content.missions} != set(ADDITIONS):
        raise AssertionError('the two appended city challenges must be present')
    content.lock = dict(ids=ADDITIONS, next=303, retired=[])
    return content


def fixture():
    """A road district and three broad roofs; no extracted map bytes or ROM needed."""
    road = atlas.Atlas.blank(0)
    road.put_road(35, 42, 117, 122, bits=15)
    roof = atlas.Atlas.blank(4)
    roof.put_building(64, 105, 69, 113, 9088)
    roof.put_building(67, 92, 70, 103, 7040)
    roof.put_building(65, 82, 70, 90, 6784)
    road.finish()
    roof.finish()
    return sfc.compile(additions(), {0: road, 4: roof},
                       quota=dict(acts=0, contracts=0, medals=0, chal=(0, 1)))


class CityContent(unittest.TestCase):
    def test_existing_progress_ordinals_and_ids_unchanged(self):
        c = sfc.Content.load()
        old = []
        new_slots = {}
        for ci, missions in sfc.order_chapters(c.campaign['chapters'], c.missions):
            counts = {}
            for m in missions:
                key = m.key()
                ordinal = counts.get(m.kind, 0)
                counts[m.kind] = ordinal + 1
                if key in ADDITIONS:
                    self.assertEqual(c.lock['ids'][key], ADDITIONS[key])
                    new_slots[key] = (ci, m.kind, ordinal)
                else:
                    old.append((ci, m.map, m.kind, key, c.lock['ids'][key]))
        digest = hashlib.sha256(json.dumps(old, separators=(',', ':')).encode()).hexdigest()
        self.assertEqual(len(old), 301)
        self.assertEqual(digest, ORIGINAL_ORDER)
        self.assertEqual(new_slots, {'m0.city_relay': (0, F.MK_CHAL, 9),
                                     'm4.roof_orbit': (3, F.MK_CHAL, 10)})
        self.assertEqual(c.lock['next'], 303)

    def test_compiler_round_trip_and_no_story_mutations(self):
        result = fixture()
        self.assertFalse(result.errors, result.errors)
        full, shipped = F.parse(result.blob), F.parse(result.ship)
        self.assertEqual(full['names'], list(ADDITIONS))
        self.assertEqual(shipped['names'], [])
        self.assertEqual([d['id'] for d in shipped['missions']], [301, 302])
        for section in ('missions', 'objs', 'places', 'texts', 'chapters'):
            self.assertEqual(full[section], shipped[section])
        # These are optional challenges: no story flags, unlocks or gateway changes.
        forbidden = {F.OP_SET, F.OP_UNLOCK, F.OP_GATEWAY}
        self.assertFalse(any(o['op'] in forbidden for o in shipped['objs']))

    @common.needs_cc
    def test_real_vm_completes_and_rejects_shortcuts(self):
        result = fixture()
        self.assertFalse(result.errors, result.errors)
        import mkassets
        with tempfile.TemporaryDirectory(prefix='city-vm-') as d:
            out = Path(d)
            blob = out / 'missions.bin'
            blob.write_bytes(result.ship)
            font = out / 'font.c'
            font.write_text('#include <stdint.h>\nconst uint32_t font_tiles[512] = {%s};\n' %
                            ','.join('0x%08x' % v for v in mkassets.font_tiles()))
            exe = out / 'city_vm'
            vm = ROOT / 'tests' / 'vm'
            command = [common.HOSTCC, '-std=gnu11', '-O2', '-Wall',
                       '-ffunction-sections', '-fdata-sections', '-Wl,--gc-sections',
                       '-Wno-unused-function', '-include', str(vm / 'pbmock.h'),
                       '-I' + str(ROOT / 'src'), '-I' + str(vm),
                       str(ROOT / 'src' / 'mission.c'), str(ROOT / 'src' / 'hudline.c'),
                       str(ROOT / 'src' / 'space.c'),
                       str(vm / 'pbmock.c'), str(font),
                       str(Path(__file__).with_name('city_vm.c')), '-o', str(exe)]
            subprocess.run(command, check=True, capture_output=True, text=True)
            run = subprocess.run([str(exe), str(blob)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn('city missions: PASS', run.stdout)


@common.needs_atlas
class CityAtlas(unittest.TestCase):
    def test_actual_city_routes_and_full_campaign_compile(self):
        at = common.cached()
        result = sfc.compile(sfc.Content.load(), at)
        self.assertFalse(result.errors, result.errors)
        missions = {m.key: m for m in result.rm if m.key in ADDITIONS}
        self.assertEqual(set(missions), set(ADDITIONS))
        drive = missions['m0.city_relay']
        last = drive.start
        distance = 0.0
        for obj in drive.objs:
            if obj.op != F.OP_RACE:
                continue
            blocked = []
            points = [last] + obj.places
            self.assertEqual(sfc.V.lane_fraction(at[0], points, blocked), 1.0)
            self.assertFalse(blocked)
            for p, q in zip(points, points[1:]):
                distance += ((p.x-q.x)**2 + (p.y-q.y)**2)**0.5
            last = points[-1]
        self.assertGreater(distance, 300)
        self.assertEqual((last.x, last.y), (drive.start.x, drive.start.y))
        # The roof transfers and ascent rings must have clear straight approaches.
        flight = missions['m4.roof_orbit']
        last = flight.start
        landed = []
        for obj in flight.objs:
            if obj.op == F.OP_LAND:
                landed.extend(p.h for p in obj.places)
            if obj.op == F.OP_RINGS:
                points = [last] + obj.places
                for p, q in zip(points, points[1:]):
                    # Take-off rises clear of the roof before the horizontal segment.
                    p0 = (p.x, p.y, max(p.h + 384, q.h) if p.kind == F.PK_PAD else p.h)
                    self.assertIsNone(routes.seg_clear(at[4], p0, (q.x, q.y, q.h), 192))
            if obj.places:
                last = obj.places[-1]
        self.assertEqual(landed, [9088, 7040, 6784])
        self.assertEqual((last.x, last.y, last.h), (96.0, 102.0, 30000))


if __name__ == '__main__':
    unittest.main()
