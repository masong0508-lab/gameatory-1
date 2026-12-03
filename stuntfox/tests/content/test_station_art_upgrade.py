"""Station art contract: new room margins and intentionally revised portrait framing."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools' / 'content'))
import stgeo as G
import stfaces as F
import stpeople as M
import stwords as W


class StationArtUpgradeTests(unittest.TestCase):
    def test_expanded_rooms_have_real_walkable_side_margins(self):
        rooms = G.build_rooms()
        for key, width in ((G.WORKSHOP, 1700), (G.LOUNGE, 1500), (G.QUARTERS, 1100),
                           (G.OPS, 1500), (G.NAV, 1400), (G.COMMS, 1500)):
            r = rooms[key]
            self.assertGreaterEqual(r.hx, width)
            self.assertGreaterEqual(r.cams[0][6], width)
            self.assertLessEqual(r.cams[0][5], -width)
            for x in (-width + G.WALL + 8, width - G.WALL - 8):
                self.assertFalse(any(x0-G.BODY < x < x1+G.BODY and z0-G.BODY < -300 < z1+G.BODY
                                     for x0,z0,x1,z1 in r.mesh.boxes))
        self.assertGreaterEqual(rooms[G.QUARTERS].top, 1100)

    def test_portrait_frame_has_directional_depth(self):
        p = F.Pic()
        lo, hi = (40, 60, 90), (80, 110, 160)
        F.backdrop(p, lo, hi)
        rows = p.rows()
        self.assertGreaterEqual(len({c for row in rows for c in row}), 3)
        self.assertEqual(rows[47][0], rows[47][47])
        self.assertNotEqual(rows[0][0], rows[47][0])

    def test_all_revised_faces_still_meet_the_original_contract(self):
        F.check()

    def test_fox_action_retains_station_identity(self):
        fig, pal = M.fox(0, room=True)
        pose, action_pal = M.city_attack()
        self.assertEqual(pal, action_pal)
        self.assertEqual(M.figures()[W.FOX]['palette'], action_pal)
        def faces(parts):
            return {(tuple(vs[i] for i in idx), mat, flags)
                    for vs, fs in parts for n, mat, flags, idx, normal in fs}
        old = faces(fig.parts())
        new = faces(pose)
        self.assertGreaterEqual(len(old & new), len(old) - 6)
        self.assertNotEqual(old, new)
        self.assertGreater(max(z for vs, fs in pose for x,y,z in vs), 80)
        self.assertEqual(max(y for vs, fs in pose for x,y,z in vs),
                         max(y for vs, fs in fig.parts() for x,y,z in vs))
        for vs, fs in pose:
            for n, mat, flags, idx, normal in fs:
                self.assertEqual(n, len(set(idx)))
                pts = [vs[i] for i in idx]
                self.assertGreater(M._dot(M._newell(pts), normal), 0.97)
                centre = tuple(sum(p[k] for p in pts)/n for k in range(3))
                self.assertTrue(all(abs(M._dot(tuple(p[k]-centre[k] for k in range(3)), normal)) < 1.5
                                    for p in pts))
