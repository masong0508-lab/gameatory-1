"""Conservative hub ROM view subsets retain every potentially visible face."""
from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools' / 'content'))
import station as P
import stgeo as G


def faces(parts):
    # Resolve remapped vertex IDs back to original coordinates and preserve
    # normals, flags, material and winding in the comparison.
    return [(tuple(p['v'][i] for i in f[3:3+f[0]]), f[:3], normal)
            for p in parts for f, normal in zip(p['f'], p['n'])]


def outside(face, x):
    # Independently model the exact identity-place transform in model.c
    # for the runtime-guarded hub basis. The two z floors are intentional.
    t = (450*2286 + 1100*16225) >> 14
    up = (-450*16225 + 1100*2286) >> 14
    pts = [(vx-x, up + ((16225*vy + 2286*vz) >> 14),
            t + ((-2286*vy + 16225*vz) >> 14)) for vx,vy,vz in face[0]]
    return (all(cz < 24 for cx,cy,cz in pts),
            all(136*cx > 121*cz for cx,cy,cz in pts),
            all(-136*cx > 121*cz for cx,cy,cz in pts),
            all(136*cy > 81*cz for cx,cy,cz in pts),
            all(-136*cy > 81*cz for cx,cy,cz in pts))


class HubViewsTest(unittest.TestCase):
    def test_view_faces_and_clipping(self):
        h = P.parse(P.pack())
        r = h['rooms'][G.HUB]
        original = faces(r['parts'])
        self.assertEqual(len(r['views']), P.HUB_VIEW_N)
        for k, view in enumerate(r['views']):
            with self.subTest(bin=k):
                selected = faces(view['parts'])
                self.assertTrue(selected)
                self.assertLess(len(selected), len(original))
                self.assertLessEqual(view['nparts'], G.MAX_PARTS)
                # Ordered subsequence, even if a mesh has duplicate faces.
                it = iter(original)
                for face in selected:
                    self.assertTrue(any(v == face for v in it))
                lo = P.HUB_VIEW_MIN + (k << P.HUB_VIEW_SHIFT)
                hi = lo + (1 << P.HUB_VIEW_SHIFT) - 1
                # A shared outside plane at both endpoints proves it for
                # every integer camera X in the interval: x is affine.
                for face in (Counter(original) - Counter(selected)).elements():
                    a, b = outside(face, lo), outside(face, hi)
                    self.assertTrue(any(u and v for u,v in zip(a,b)), (k, face))
        for i,r in enumerate(h['rooms']):
            if i not in (0,G.HUB):
                self.assertEqual(r['nview'], 0)

    def test_changed_camera_uses_original_mesh_only(self):
        r = G.hub()
        c = list(r.cams[0]); c[1] += 1; r.cams[0] = tuple(c)
        self.assertEqual(P.hub_views(r, P.Out(0)), b'')
