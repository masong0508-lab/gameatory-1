"""The people aboard Fox Station as models: each crew member and the pilot in their own shape, colours and stance, in the
model format the renderer reads. station.py packs them into st_blob; stationdraw.c draws them (nothing of the city's
pedestrian models is used in the station).

figures() -> {who: {'scale': int, 'palette': {slot: (rgb at level 0, 1, 2, 3)}, 'poses': [[part, ...], ...]}}
    who       a crew number (stwords.ROOK .. SABLE) or stwords.FOX
    scale     256 = the size of the city's people (the station then draws everybody 1.5 times that); a small crew member less
    palette   the figure's own colour slots at the renderer's four light levels, 8 bits a channel (the build takes the
              nearest colour the screen has: stpal.py). Slots 0, 11 and 13 are never used here: they are the three that
              model_draw can swap for a paint job
    poses     crew: one stance. The pilot: three (standing, and the two halves of his stride)
    part      (vertices, faces): at most 56 vertices (x, y, z) in whole units; a face is (n, slot, flags, [indices], normal)
              with 3..6 corners, convex, and a unit normal that points out of the figure. At most 3 parts and 70 faces a pose
The frame: feet on y = 0, +x the figure's own right hand, the face looks along +z; a person of the city is 236 high with
shoulders 64 wide. Ours have bigger heads (about a quarter of their height) so that a face reads when the whole figure is
45 pixels tall.

How they are built, and why. The renderer has no depth buffer: it sorts faces into buckets 32 units deep by the middle of
each (MF_BACK: by its farthest point) and draws the far buckets first; inside a bucket the face that was handed over FIRST
is drawn LAST. A figure is about 60 units deep, so most of its order is the order of this list. So every face has a layer
(L_*), a pose is written out layer by layer (what lies over other things first), and a face that carries marks (a face with
eyes, a chest with buttons) is MF_BACK, which keeps its marks over it from every side. The light: a face's level is
floor((normal . sun + 1) * 2) with the sun at (0.4, 0.8, 0.45): tops 3, a front that faces the camera 1, turned to the
camera's left 0 and to its right 1 or 2; MF_GLOW is always level 3 (marks whose colour must not change as somebody turns).
A pixel is filled when its centre is inside a polygon: at 45 pixels a unit is a fifth of a pixel, so no mark is under 7.

python3 tools/content/stpeople.py [out directory]    checks the figures and, with a directory, writes pictures of them as
the game draws them (every side, 1x and 4x, on light and dark floors; STATION_PALETTE=<json> shows the screen's colours)
python3 tools/content/stpeople.py sort               counts the pixels the bucket sort gets wrong, over sides and cameras
"""
import contextlib
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stwords as W                    # noqa: E402
import stgeo as G                      # noqa: E402  (the flags, the lens and the sun; its view() draws these figures in a room)

MF_TWO, MF_GLOW, MF_BACK = G.MF_TWO, G.MF_GLOW, G.MF_BACK
MAX_V, MAX_PARTS, MAX_FACES = 56, 3, 70

# layers: a pose's faces are written out in this order, and in a bucket of equal depth the earlier face is drawn over the later
(L_TOP, L_PROP, L_HAND, L_ARM, L_SNOUT, L_MARK, L_EAR, L_HEAD, L_NECK, L_BADGE, L_TAIL, L_BODY, L_HIP, L_LEG, L_SHOE,
 L_SHADOW) = range(16)

# slots every figure uses the same way (the rest are each figure's own; 0, 11 and 13 stay free)
SHADOW, INK = 1, 2


def _unit(v):
    m = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    assert m > 1e-9, 'a face with no area'
    return (v[0] / m, v[1] / m, v[2] / m)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _newell(pts):
    """The normal of a polygon: toward whoever sees its points run counter-clockwise."""
    n = [0.0, 0.0, 0.0]
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        n[0] += (p[1] - q[1]) * (p[2] + q[2])
        n[1] += (p[2] - q[2]) * (p[0] + q[0])
        n[2] += (p[0] - q[0]) * (p[1] + q[1])
    return _unit(n)


def _rot(rx, ry, rz):
    """Rows of the matrix that turns by rx about x, then ry about y, then rz about z (degrees, right-handed)."""
    def mul(a, b):
        return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    cx, sx = math.cos(math.radians(rx)), math.sin(math.radians(rx))
    cy, sy = math.cos(math.radians(ry)), math.sin(math.radians(ry))
    cz, sz = math.cos(math.radians(rz)), math.sin(math.radians(rz))
    mx = [[1, 0, 0], [0, cx, -sx], [0, sx, cx]]
    my = [[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]]
    mz = [[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]]
    return mul(mz, mul(my, mx))


class Fig:
    """One pose of one figure: faces, each with its layer, then cut into parts (parts())."""
    def __init__(self):
        self.faces = []                # (layer, serial, points, slot, flags, normal, tag)
        self.m = None                  # (matrix, offset) the points given go through (turned())

    # ---- placing ----
    @contextlib.contextmanager
    def turned(self, pivot=(0, 0, 0), rx=0.0, ry=0.0, rz=0.0, move=(0, 0, 0)):
        """Everything added inside is turned about pivot (degrees: rx > 0 leans the top forward, ry > 0 turns the face to
        the figure's right, rz > 0 lifts its right side) and then moved."""
        r = _rot(rx, ry, rz)
        t = [pivot[i] + move[i] - sum(r[i][k] * pivot[k] for k in range(3)) for i in range(3)]
        outer = self.m
        if outer:                      # (the inner turn first, then what was already in force)
            ro, to = outer
            t = [sum(ro[i][k] * t[k] for k in range(3)) + to[i] for i in range(3)]
            r = [[sum(ro[i][k] * r[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
        self.m = (r, t)
        try:
            yield
        finally:
            self.m = outer

    def _pt(self, p):
        if not self.m:
            return tuple(float(c) for c in p)
        r, t = self.m
        return tuple(sum(r[i][k] * p[k] for k in range(3)) + t[i] for i in range(3))

    def _dir(self, d):
        if not self.m:
            return d
        return tuple(sum(self.m[0][i][k] * d[k] for k in range(3)) for i in range(3))

    # ---- faces ----
    def poly(self, tag, pts, slot, layer, flags=0, out=None):
        """A convex polygon of 3..6 corners. Its normal is the one its points run counter-clockwise round, or the one
        that points along `out` if that is given."""
        pts = [self._pt(p) for p in pts]
        pts = [p for i, p in enumerate(pts) if max(abs(p[k] - pts[i - 1][k]) for k in range(3)) > 1e-6]
        if len(pts) < 3:
            return
        assert len(pts) <= 6, 'a face has at most 6 corners'
        n = _newell(pts)
        if out is not None and _dot(n, self._dir(out)) < 0:
            pts.reverse()
            n = (-n[0], -n[1], -n[2])
        self.faces.append((layer, len(self.faces), pts, slot, flags, n, tag))

    def prism(self, tag, axis, a, b, slot, layer, skip=(), paint=None, flag=None, lay=None):
        """A tapered box between two rectangles that lie across `axis` ('x', 'y' or 'z'): a and b are (centre, (h1, h2)),
        h1 and h2 the half sizes along the two other axes in x, y, z order. Its faces are named by the way they look:
        'x+' 'x-' 'y+' 'y-' 'z+' 'z-'; skip leaves some out, paint {name: slot}, flag {name: flags} and lay {name: layer}
        change one. -> {name: (a point of the face, its normal)} for mark()."""
        k = 'xyz'.index(axis)
        if a[0][k] > b[0][k]:
            a, b = b, a
        u, v = (k + 1) % 3, (k + 2) % 3                    # (u x v = the axis)

        def ring(r):
            c, h = r
            hu, hv = (h[0], h[1]) if u < v else (h[1], h[0])
            out = []
            for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                p = list(c)
                p[u] += su * hu
                p[v] += sv * hv
                out.append(tuple(p))
            return out
        r0, r1 = ring(a), ring(b)
        todo = [('xyz'[v] + '-', [r0[0], r0[1], r1[1], r1[0]]), ('xyz'[u] + '+', [r0[1], r0[2], r1[2], r1[1]]),
                ('xyz'[v] + '+', [r0[2], r0[3], r1[3], r1[2]]), ('xyz'[u] + '-', [r0[3], r0[0], r1[0], r1[3]]),
                (axis + '+', r1), (axis + '-', r0[::-1])]
        planes = {}
        assert not set(skip) - {t[0] for t in todo}, skip
        for name, pts in todo:
            d = [0, 0, 0]
            d['xyz'.index(name[0])] = 1 if name[1] == '+' else -1
            flat = [p for i, p in enumerate(pts) if p != pts[i - 1]]
            if len(flat) >= 3:
                n = _newell(flat)
                if _dot(n, d) < 0:
                    n = (-n[0], -n[1], -n[2])
                planes[name] = (flat[0], n)
            if name in skip:
                continue
            self.poly('%s %s' % (tag, name), pts, (paint or {}).get(name, slot), (lay or {}).get(name, layer), (flag or {}).get(name, 0),
                      out=tuple(d))
        return planes

    def box(self, tag, x0, x1, y0, y1, z0, z1, slot, layer, skip=(), paint=None, flag=None, lay=None):
        c, h = ((x0 + x1) / 2.0, (z0 + z1) / 2.0), ((x1 - x0) / 2.0, (z1 - z0) / 2.0)
        return self.prism(tag, 'y', ((c[0], y0, c[1]), h), ((c[0], y1, c[1]), h), slot, layer, skip, paint, flag, lay)

    def mark(self, tag, plane, shape, slot, layer=L_MARK, flags=0, lift=1.0):
        """A patch lying on a face (lift units off it): plane is what prism() gave for the face; shape is (a0, a1, b0, b1) or
        a list of (a, b), in the two axes other than the one the face looks along, in x, y, z order."""
        p0, n = plane
        m = max(range(3), key=lambda i: abs(n[i]))
        i, j = [q for q in range(3) if q != m]
        if len(shape) == 4 and not isinstance(shape[0], (tuple, list)):
            a0, a1, b0, b1 = shape
            shape = [(a0, b0), (a1, b0), (a1, b1), (a0, b1)]
        d = _dot(p0, n)
        pts = []
        for a, b in shape:
            q = [0.0, 0.0, 0.0]
            q[i], q[j] = a, b
            q[m] = (d - n[i] * a - n[j] * b) / n[m]
            pts.append(tuple(q[c] + lift * n[c] for c in range(3)))
        self.poly(tag, pts, slot, layer, flags, out=n)

    # ---- out ----
    def parts(self, tags=None):
        """The pose as the renderer takes it: [(vertices, faces)], the faces in layer order, a new part when the 56 vertices
        of one are used up (a part's faces share its vertices). tags: a list that gets each face's name, in the same order."""
        parts, vs, fs, at = [], [], [], {}
        for (layer, serial, pts, slot, flags, n, tag) in sorted(self.faces, key=lambda f: (f[0], f[1])):
            ip = [tuple(int(round(c)) for c in p) for p in pts]
            ip = [p for i, p in enumerate(ip) if p != ip[i - 1]]
            if len(ip) < 3:
                continue
            if len(vs) + len(set(ip) - set(at)) > MAX_V:
                parts.append((vs, fs))
                vs, fs, at = [], [], {}
            for p in ip:
                if p not in at:
                    at[p] = len(vs)
                    vs.append(p)
            fs.append((len(ip), slot, flags, [at[p] for p in ip], n))
            if tags is not None:
                tags.append(tag)
        parts.append((vs, fs))
        return parts


def tone(*rgb4):
    """A slot's colours at light levels 0..3 (colours the screen's palette has, so that what is asked for is what shows)."""
    assert len(rgb4) == 4
    return tuple(tuple(c) for c in rgb4)


def flat(rgb):
    return (tuple(rgb),) * 4


BASE = {SHADOW: flat((24, 24, 24)), INK: flat((16, 16, 16))}
WHITE_FUR = tone((197, 197, 197), (238, 238, 238), (246, 246, 246), (255, 255, 255))
CREAM_FUR = tone((205, 180, 156), (255, 222, 197), (255, 230, 205), (255, 238, 230))
BLACK = tone((16, 16, 16), (24, 24, 24), (32, 32, 32), (57, 57, 57))
DARK = tone((24, 24, 24), (49, 49, 49), (65, 65, 65), (90, 90, 90))
PINK = tone((205, 115, 115), (230, 148, 148), (246, 172, 172), (255, 197, 197))
BRASS = tone((172, 106, 24), (205, 172, 57), (222, 197, 82), (238, 230, 106))
STEEL = tone((98, 98, 98), (139, 139, 139), (172, 172, 172), (213, 213, 213))
BURGUNDY = tone((82, 0, 0), (115, 16, 16), (139, 32, 32), (164, 57, 57))


def shadow(f, hx=40, hz=25, x=0, z=0):
    """The dark patch on the floor under somebody (y = 2), behind everything that stands on it."""
    f.poly('shadow', [(x - hx, 2, z), (x - hx * 0.5, 2, z - hz), (x + hx * 0.5, 2, z - hz), (x + hx, 2, z), (x + hx * 0.5, 2, z + hz),
                      (x - hx * 0.5, 2, z + hz)], SHADOW, L_SHADOW, MF_BACK, out=(0, 1, 0))


def leg(f, sx, xc, hip, slot, shoe, hw=10, hd=11, ankle=14, toe=6, foot=(0, 0), top=(0, 0), inner=False):
    """A leg and its shoe: sx -1 the figure's left, +1 its right; xc its middle's distance from the figure's; the foot
    stands foot = (dx, dz) off and the hip top = (dx, dz) off (a stride, a slouch). inner: the side toward the other leg too
    (it shows when the legs part)."""
    skip = ('y+', 'y-') + (() if inner else ('x-' if sx > 0 else 'x+',))
    x = sx * xc
    f.prism('leg', 'y', ((x + foot[0], ankle, foot[1] + 1), (hw - 0.5, hd - 0.5)), ((x + top[0], hip, top[1]), (hw, hd)), slot, L_LEG, skip)
    f.prism('shoe', 'y', ((x + foot[0], 0, foot[1] + 1 + toe), (hw + 0.5, hd - 0.5 + toe)), ((x + foot[0], ankle, foot[1] + 1), (hw - 0.5, hd - 0.5)), shoe,
            L_SHOE, skip)


def eyes(f, plane, x, y0, y1, w, slot=INK, flags=MF_GLOW, layer=L_MARK):
    for sx in (-1, 1):
        f.mark('eye', plane, (sx * x - w / 2.0, sx * x + w / 2.0, y0, y1), slot, layer, flags)


# ---- the crew ----
def rook():
    """ROOK, commander: a badger of about 55, the biggest aboard. White face, two black stripes over the eyes to small
    white-rimmed ears, grey at the back; a dark navy command coat with brass buttons and shoulder tabs, grey trousers,
    black boots. He stands square, a tin mug of tea held at his chest, the other arm behind his back."""
    WHITE, GREY, NAVY, TROUSER, BOOT, GOLD, TIN, TEA, STRIPE, MUZZLE = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14
    pal = dict(BASE)
    pal.update({WHITE: WHITE_FUR, GREY: tone((82, 82, 82), (106, 106, 106), (131, 131, 131), (156, 156, 156)),
                NAVY: tone((0, 24, 74), (0, 32, 98), (0, 32, 115), (0, 49, 156)),
                TROUSER: tone((74, 74, 74), (98, 98, 98), (115, 115, 115), (139, 139, 139)), BOOT: BLACK, GOLD: BRASS,
                TIN: tone((139, 139, 139), (180, 180, 180), (205, 205, 205), (238, 238, 238)), TEA: flat((148, 82, 8)), STRIPE: BLACK,
                MUZZLE: tone((148, 148, 148), (189, 189, 189), (205, 205, 205), (230, 230, 230))})
    f = Fig()
    shadow(f, 54, 33)
    for sx in (-1, 1):
        leg(f, sx, 18, 80, TROUSER, BOOT, hw=13, hd=14, ankle=16, toe=6)
    coat = f.prism('coat', 'y', ((0, 62, 0), (42, 25)), ((0, 178, 0), (46, 23)), NAVY, L_BODY, ('y-',), flag={'z+': MF_BACK, 'y+': MF_BACK})
    for sx in (-1, 1):
        for y in (152, 124):
            f.mark('button', coat['z+'], (sx * 10 - 4.5, sx * 10 + 4.5, y - 4.5, y + 4.5), GOLD, L_BADGE, MF_GLOW)
        f.mark('tab', coat['y+'], (sx * 35 - 9, sx * 35 + 9, -8, 8), GOLD, L_BADGE, MF_GLOW)
    head = f.prism('head', 'y', ((0, 186, 2), (28, 23)), ((0, 232, 0), (25, 22)), WHITE, L_HEAD, ('y-',), paint={'z-': GREY},
                   flag={'z+': MF_BACK, 'y+': MF_BACK})
    eyes(f, head['z+'], 14, 209, 216, 7, WHITE)
    for sx in (-1, 1):
        f.mark('stripe', head['z+'], (sx * 14 - 6.5, sx * 14 + 6.5, 199, 232), STRIPE, L_MARK, MF_GLOW)
        f.mark('stripe', head['y+'], (sx * 14 - 6.5, sx * 14 + 6.5, -22, 22), STRIPE, L_MARK, MF_GLOW)
        ex = sx * 24
        f.box('ear', ex - 6.5, ex + 6.5, 230, 243, -5, 4, STRIPE, L_EAR, ('y-', 'x-' if sx > 0 else 'x+'), paint={'y+': WHITE})
    f.prism('muzzle', 'z', ((0, 198, 23), (12, 9)), ((0, 197, 41), (8, 6)), MUZZLE, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    # the right arm: a tin mug at the chest
    f.prism('arm', 'y', ((53, 128, 4), (7, 9)), ((53, 177, 0), (7.5, 10)), NAVY, L_ARM, ('y-', 'x-'))
    f.prism('forearm', 'z', ((50, 132, 8), (7, 7)), ((27, 136, 34), (6.5, 6.5)), NAVY, L_HAND, ('z-', 'y-', 'z+'))
    f.box('mug', 14, 30, 134, 154, 33, 47, TIN, L_PROP, ('y-', 'z-'), paint={'y+': TEA})
    # the left: behind his back
    f.prism('arm', 'y', ((-52, 126, -12), (7, 9)), ((-53, 177, 0), (7.5, 10)), NAVY, L_ARM, ('y-', 'x+'))
    f.prism('forearm', 'x', ((-48, 122, -27), (7, 6)), ((-8, 118, -31), (6.5, 6)), NAVY, L_ARM, ('x-', 'y-', 'z+'), paint={'x+': WHITE})
    return f, pal


def pip():
    """PIP, mechanic: a field mouse of 17, small and quick. Sandy brown, cream muzzle, big round ears pink inside, welding
    goggles pushed up on the forehead; orange-red overalls over a white tee, a tool belt too big for him. A big spanner
    over one shoulder, the other hand on the hip."""
    FUR, CREAM, EAR, TEE, OVERALL, BOOT, BELT, TOOL, LENS, GOGGLE = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14
    pal = dict(BASE)
    pal.update({FUR: tone((156, 106, 65), (189, 131, 82), (205, 139, 90), (230, 164, 115)), CREAM: CREAM_FUR, EAR: PINK, TEE: WHITE_FUR,
                OVERALL: tone((172, 65, 0), (222, 106, 16), (238, 123, 24), (255, 156, 74)), BOOT: DARK,
                BELT: tone((74, 57, 32), (98, 74, 41), (123, 82, 49), (148, 106, 65)), TOOL: STEEL, LENS: flat((156, 180, 238)),
                GOGGLE: flat((49, 49, 49))})
    f = Fig()
    shadow(f, 42, 27)
    for sx in (-1, 1):
        leg(f, sx, 14, 90, OVERALL, BOOT, hw=11, hd=12)
    f.prism('body', 'y', ((0, 86, 0), (27, 16)), ((0, 166, 0), (29, 15)), OVERALL, L_BODY, ('y-',), paint={'y+': TEE})
    with f.turned((0, 91, 0), rz=-7):
        f.box('belt', -31, 31, 84, 97, -19, 19, BELT, L_HIP, ('y-', 'y+'))
    # the right arm holds the spanner over the shoulder
    f.prism('arm', 'y', ((42, 122, 6), (6, 7.5)), ((37, 165, 0), (6.5, 8)), TEE, L_ARM, ('y-', 'x-'))
    f.prism('forearm', 'y', ((42, 122, 8), (5.5, 6.5)), ((41, 152, 22), (5.5, 6.5)), FUR, L_HAND, ('y-', 'z-'))
    f.prism('spanner', 'y', ((41, 140, 29), (4.5, 4.5)), ((46, 216, -22), (9, 5)), TOOL, L_PROP, ('y-',), paint={'y+': GOGGLE})
    # the left hand on the hip
    f.prism('arm', 'y', ((-51, 126, -2), (5.5, 7)), ((-37, 165, 0), (6.5, 8)), TEE, L_ARM, ('y-', 'x+'))
    f.prism('forearm', 'y', ((-32, 100, 6), (5.5, 6.5)), ((-51, 126, -2), (5.5, 6.5)), FUR, L_ARM, ('y-', 'y+', 'x+'))
    head = f.prism('head', 'y', ((0, 166, 2), (28, 24)), ((0, 232, 2), (32, 25)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK, 'y+': MF_BACK})
    for sx in (-1, 1):
        f.mark('lens', head['z+'], (sx * 14 - 9, sx * 14 + 9, 215, 225), LENS, L_MARK, MF_GLOW)
    f.mark('goggles', head['z+'], (-31, 31, 213, 227), GOGGLE, L_MARK, MF_GLOW)
    eyes(f, head['z+'], 15, 195, 208, 11)
    f.prism('muzzle', 'z', ((0, 183, 24), (11, 8)), ((0, 184, 37), (6, 5)), CREAM, L_SNOUT, ('z-', 'y-'), paint={'z+': EAR})
    for sx in (-1, 1):
        f.prism('ear', 'y', ((sx * 30, 224, 0), (9, 4)), ((sx * 40, 258, 0), (16, 4)), FUR, L_EAR, ('y-',), paint={'z+': EAR})
    f.prism('tail', 'z', ((-26, 64, -48), (3.5, 3.5)), ((0, 92, -14), (4.5, 4.5)), EAR, L_TAIL, ('z+', 'z-', 'y-'))
    return f, pal


def nova():
    """NOVA, navigator: a barn owl of about 45, slim and upright. A heart-shaped white face with a golden-brown rim, large
    dark eyes behind thin round brass glasses, a small pale beak; a long deep-blue coat with a star pin, a cream scarf; her
    wings are her sleeves. A rolled chart under the left arm, the right hand raised to her glasses."""
    TAWNY, FACE, RIM, COAT, SCARF, SHOE, GOLD, PAPER, BEAK = 3, 4, 5, 6, 7, 8, 9, 10, 12
    pal = dict(BASE)
    pal.update({TAWNY: tone((148, 82, 8), (189, 139, 41), (205, 172, 57), (222, 197, 82)), FACE: WHITE_FUR,
                RIM: tone((131, 57, 0), (148, 82, 8), (172, 106, 24), (189, 139, 41)),
                COAT: tone((0, 41, 139), (0, 49, 172), (0, 57, 197), (41, 90, 222)),
                SCARF: tone((205, 180, 156), (255, 238, 230), (255, 255, 222), (255, 255, 255)), SHOE: DARK, GOLD: BRASS,
                PAPER: tone((189, 189, 189), (230, 230, 230), (246, 246, 246), (255, 255, 255)),
                BEAK: tone((222, 156, 106), (255, 205, 172), (255, 222, 197), (255, 238, 230))})
    f = Fig()
    shadow(f, 40, 28)
    for sx in (-1, 1):
        f.prism('shoe', 'y', ((sx * 11, 0, 8), (9, 16)), ((sx * 11, 24, 2), (8, 9)), SHOE, L_SHOE, ('y+', 'y-', 'x-' if sx > 0 else 'x+'))
    f.prism('skirt', 'y', ((0, 22, 0), (31, 22)), ((0, 112, 0), (22, 14)), COAT, L_HIP, ('y-', 'y+'))
    body = f.prism('body', 'y', ((0, 112, 0), (22, 14)), ((0, 174, 0), (27, 14)), COAT, L_BODY, ('y-',), flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.mark('pin', body['z+'], (-19, -11, 150, 158), GOLD, L_BADGE, MF_GLOW)
    f.mark('scarf end', body['z+'], (3, 15, 138, 174), SCARF, L_BADGE)
    f.mark('scarf end', body['z-'], (-15, -3, 132, 174), SCARF, L_BADGE)
    f.box('scarf', -19, 19, 172, 184, -16, 16, SCARF, L_NECK, ('y-', 'y+'))
    # the left arm and the chart under it
    f.prism('arm', 'y', ((-33, 112, 6), (5.5, 7)), ((-32, 173, 0), (6, 8)), COAT, L_ARM, ('y-', 'x+'))
    f.prism('hand', 'y', ((-33, 94, 8), (3, 4.5)), ((-33, 112, 6), (5, 6.5)), TAWNY, L_HAND, ('y-', 'y+', 'x+'))
    f.prism('chart', 'z', ((-25, 120, -24), (4.5, 4.5)), ((-25, 126, 36), (4.5, 4.5)), PAPER, L_PROP, ('y-',))
    # the right hand at her glasses
    f.prism('arm', 'y', ((36, 136, 10), (5.5, 7)), ((32, 173, 0), (6, 8)), COAT, L_ARM, ('y-', 'x-'))
    f.prism('forearm', 'y', ((36, 136, 12), (5, 6)), ((30, 190, 26), (4.5, 5)), COAT, L_HAND, ('y-', 'y+'))
    f.prism('hand', 'y', ((30, 190, 26), (4.5, 5)), ((28, 206, 27), (3, 3.5)), TAWNY, L_HAND, ('y-', 'z-'))
    head = f.prism('head', 'y', ((0, 180, 2), (25, 23)), ((0, 228, 1), (27, 23)), TAWNY, L_HEAD, ('y-',), paint={'z+': RIM},
                   flag={'z+': MF_BACK})
    eyes(f, head['z+'], 11, 203, 214, 10)
    f.mark('glasses', head['z+'], (-6, 6, 206.5, 211.5), GOLD, L_MARK, MF_GLOW)
    for sx in (-1, 1):
        f.mark('glasses', head['z+'], (sx * 16 if sx > 0 else -26, 26 if sx > 0 else -16, 206.5, 211.5), GOLD, L_MARK, MF_GLOW)
    f.mark('notch', head['z+'], [(-7, 226.5), (7, 226.5), (0, 216)], RIM, L_MARK)
    f.mark('face', head['z+'], [(-23, 226), (23, 226), (25, 207), (0, 183), (-25, 207)], FACE, L_MARK, MF_GLOW)
    f.prism('beak', 'z', ((0, 198, 23), (4, 6)), ((0, 194, 32), (1.5, 2)), BEAK, L_SNOUT, ('z-', 'y-', 'z+'))
    return f, pal


def dusty():
    """DUSTY, driver: a coyote of about 35, lanky and tall. Sandy tan, cream muzzle and throat, big pointed ears (one
    notched), a sticking plaster across the muzzle, goggles on the forehead; a worn brown leather racing jacket with a
    yellow number 7 on the back, a red bandana, faded blue jeans, a bushy tail with a dark tip. A slouch: hands in the
    jacket's pockets, weight on one leg."""
    FUR, CREAM, JACKET, JEANS, BOOT, RED, YELLOW, LENS, TIP, GOGGLE = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14
    pal = dict(BASE)
    pal.update({FUR: tone((131, 106, 74), (172, 148, 115), (189, 164, 139), (205, 180, 156)), CREAM: CREAM_FUR,
                JACKET: tone((74, 57, 32), (106, 82, 49), (131, 98, 57), (156, 106, 65)),
                JEANS: tone((74, 115, 222), (98, 131, 230), (131, 156, 230), (156, 180, 238)),
                BOOT: tone((41, 32, 16), (65, 49, 24), (82, 57, 32), (106, 82, 49)),
                RED: tone((172, 0, 0), (213, 0, 0), (230, 0, 0), (255, 41, 41)), YELLOW: flat((255, 238, 90)), LENS: flat((156, 180, 238)),
                TIP: tone((41, 32, 16), (65, 49, 24), (82, 57, 32), (98, 74, 49)), GOGGLE: flat((49, 49, 49))})
    f = Fig()
    shadow(f, 44, 29, x=-2, z=3)
    leg(f, 1, 13, 106, JEANS, BOOT, hw=9.5, hd=10.5, top=(4, 2))
    leg(f, -1, 13, 106, JEANS, BOOT, hw=9.5, hd=10.5, foot=(-10, 10), top=(4, 2), inner=True)
    body = f.prism('jacket', 'y', ((4, 102, 2), (25, 15)), ((0, 180, -5), (31, 15)), JACKET, L_BODY, ('y-',),
                   flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.mark('seven', body['z-'], (-8, 8, 157, 162), INK, L_BADGE, MF_GLOW)
    f.mark('seven', body['z-'], [(3, 158), (8, 158), (0, 138), (-5, 138)], INK, L_BADGE, MF_GLOW)
    f.mark('patch', body['z-'], (-14, 14, 134, 166), YELLOW, L_BADGE, MF_GLOW)
    f.mark('patch', body['z+'], (-21, -10, 148, 159), YELLOW, L_BADGE, MF_GLOW)
    f.mark('knot', body['z+'], [(-10, 179), (10, 179), (0, 163)], RED, L_BADGE)
    f.box('bandana', -17, 17, 178, 189, -21, 13, RED, L_NECK, ('y-', 'y+'))
    for sx in (-1, 1):
        f.prism('arm', 'y', ((sx * 34 + 3, 112, 9), (5.5, 7)), ((sx * 35, 179, -5), (6.5, 8)), JACKET, L_ARM, ('y-', 'x-' if sx > 0 else 'x+'))
    with f.turned((0, 186, -2), rx=8, move=(0, 0, 3)):
        head = f.prism('head', 'y', ((0, 186, 0), (22, 21)), ((0, 232, 0), (23, 22)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK, 'y+': MF_BACK})
        for sx in (-1, 1):
            f.mark('lens', head['z+'], (sx * 10 - 7, sx * 10 + 7, 221, 229), LENS, L_MARK, MF_GLOW)
        f.mark('goggles', head['z+'], (-22, 22, 219.5, 230.5), GOGGLE, L_MARK, MF_GLOW)
        eyes(f, head['z+'], 12, 208, 215, 10)
        f.mark('cheeks', head['z+'], [(-22, 186.5), (22, 186.5), (22, 198), (10, 204), (-10, 204), (-22, 198)], CREAM, L_MARK)
        muzzle = f.prism('muzzle', 'z', ((0, 197, 20), (10, 8)), ((0, 195, 44), (6, 5)), CREAM, L_SNOUT, ('z-', 'y-'), paint={'z+': INK},
                         flag={'y+': MF_BACK})
        f.mark('plaster', muzzle['y+'], (-9, 9, 27, 34), LENS, L_TOP, MF_GLOW)
        f.prism('ear', 'y', ((-14, 231, -2), (9, 5)), ((-16, 256, -3), (5.5, 2.5)), FUR, L_EAR, ('y-',), paint={'z+': CREAM})
        f.prism('ear', 'y', ((14, 231, -2), (9, 5)), ((17, 272, -3), (1.5, 1.5)), FUR, L_EAR, ('y-', 'y+'), paint={'z+': CREAM})
    f.prism('tail', 'z', ((8, 76, -50), (12, 12)), ((4, 104, -12), (7, 8)), FUR, L_TAIL, ('z+', 'z-', 'y-'))
    f.prism('tail tip', 'z', ((11, 60, -74), (4, 4)), ((8, 76, -50), (12, 12)), TIP, L_TAIL, ('z+', 'y-'))
    return f, pal


def quill():
    """QUILL, archivist: a hedgehog of about 65, short and round. A cream face, brown-grey spines sweeping back in a spiky
    crest, a pointed snout with half-moon spectacles low on it; a dark green waistcoat over a cream shirt, a burgundy bow
    tie, a watch chain. The station's ledger, a thick brown book, clasped to his chest with both arms."""
    FACE, SPINE, FIN, VEST, SHIRT, TROUSER, SHOE, TIE, GOLD, BOOK, PAGES = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15
    pal = dict(BASE)
    pal.update({FACE: CREAM_FUR, SPINE: tone((82, 65, 49), (106, 90, 65), (131, 106, 90), (156, 131, 106)),
                FIN: tone((98, 74, 57), (98, 74, 57), (115, 98, 74), (139, 115, 98)),
                VEST: tone((24, 49, 16), (41, 82, 32), (49, 98, 32), (57, 115, 49)),
                SHIRT: tone((205, 180, 156), (255, 238, 230), (255, 255, 222), (255, 255, 255)),
                TROUSER: tone((65, 65, 65), (90, 90, 90), (106, 106, 106), (131, 131, 131)), SHOE: BLACK, TIE: BURGUNDY, GOLD: BRASS,
                BOOK: tone((98, 74, 41), (123, 82, 49), (139, 98, 57), (172, 123, 74)), PAGES: flat((255, 255, 222))})
    f = Fig()
    shadow(f, 52, 38)
    for sx in (-1, 1):
        leg(f, sx, 15, 70, TROUSER, SHOE, hw=11, hd=12, ankle=12, toe=5)
    f.prism('belly', 'y', ((0, 64, 0), (35, 27)), ((0, 110, 2), (42, 32)), VEST, L_HIP, ('y-', 'y+'))
    body = f.prism('body', 'y', ((0, 110, 2), (42, 32)), ((0, 168, 0), (33, 23)), VEST, L_BODY, ('y-',), flag={'z+': MF_BACK})
    f.mark('bow tie', body['z+'], (-10, 10, 155, 166), TIE, L_BADGE, MF_GLOW)
    f.mark('shirt', body['z+'], [(-15, 167.5), (15, 167.5), (7, 150), (-7, 150)], SHIRT, L_BADGE)
    f.mark('chain', body['z+'], [(-30, 124), (-30, 117), (-10, 108), (-10, 115)], GOLD, L_BADGE, MF_GLOW)
    f.box('ledger', -20, 20, 112, 156, 27, 42, BOOK, L_PROP, ('y-', 'z-'), paint={'y+': PAGES})
    for sx in (-1, 1):
        f.prism('arm', 'y', ((sx * 42, 118, 14), (6, 7.5)), ((sx * 38, 167, 0), (7, 8.5)), SHIRT, L_ARM, ('y-', 'x-' if sx > 0 else 'x+'))
        f.prism('forearm', 'x', ((sx * 41, 121, 36), (5.5, 6)), ((sx * 7, 135, 47), (5, 5)), SHIRT, L_HAND,
                ('y-', 'z-', 'x+' if sx > 0 else 'x-'), paint={'x-' if sx > 0 else 'x+': FACE})
    head = f.prism('head', 'y', ((0, 166, 4), (24, 22)), ((0, 212, 2), (25, 23)), SPINE, L_HEAD, ('y-',), paint={'z+': FACE},
                   flag={'z+': MF_BACK, 'y+': MF_BACK})
    eyes(f, head['z+'], 11, 194, 203, 8)
    f.box('spectacles', -13, 13, 186, 191, 26, 31, GOLD, L_TOP, ('y-', 'z-', 'x+', 'x-'))
    f.prism('snout', 'z', ((0, 181, 24), (9, 8)), ((0, 178, 46), (3.5, 3.5)), FACE, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    for x0, xm, x1, top in ((-24, -14, -6, 230), (-6, 2, 8, 237), (8, 16, 24, 229)):             # the crest, seen from in front
        f.poly('crest', [(x0, 209, 8), (xm, top, 5), (x1, 209, 8)], FIN, L_EAR, MF_TWO)
    for z0, zm, z1, top in ((20, 8, 2, 233), (2, -11, -16, 231), (-16, -33, -20, 214)):             # ... and from the side
        f.poly('crest', [(0, 209, z0), (0, top, zm), (0, 209 if z1 > -20 else 186, z1)], FIN, L_EAR, MF_TWO)
    f.prism('spines', 'y', ((0, 112, -32), (24, 8)), ((0, 170, -22), (20, 8)), SPINE, L_TAIL, ('y-', 'z+'))
    f.poly('spines', [(0, 168, -30), (0, 150, -48), (0, 140, -36)], FIN, L_TAIL, MF_TWO)
    f.poly('spines', [(0, 140, -38), (0, 122, -52), (0, 114, -40)], FIN, L_TAIL, MF_TWO)
    return f, pal


def juno():
    """JUNO, comms: a hare of about 35; with her ears the tallest silhouette aboard. Warm grey-brown, cream cheeks and
    muzzle, very long ears with dark tips (one bent at the tip), a headset; a mustard jumper with rolled sleeves, grey
    slacks. One hand raised to the headset's earpiece, the other relaxed."""
    FUR, CREAM, TIP, JUMPER, SLACKS, SHOE, SET, INNER = 3, 4, 5, 6, 7, 8, 9, 10
    pal = dict(BASE)
    pal.update({FUR: tone((115, 98, 74), (148, 123, 106), (164, 139, 115), (180, 156, 131)), CREAM: CREAM_FUR,
                TIP: tone((57, 32, 16), (82, 57, 32), (98, 74, 49), (106, 82, 49)),
                JUMPER: tone((172, 106, 24), (205, 172, 57), (222, 197, 82), (238, 230, 106)),
                SLACKS: tone((82, 82, 82), (106, 106, 106), (123, 123, 123), (148, 148, 148)), SHOE: DARK, SET: flat((32, 32, 32)),
                INNER: PINK})
    f = Fig()
    shadow(f, 40, 26)
    for sx in (-1, 1):
        leg(f, sx, 14, 104, SLACKS, SHOE, hw=10, hd=11)
    f.prism('jumper', 'y', ((0, 100, 0), (27, 16)), ((0, 176, 0), (30, 15)), JUMPER, L_BODY, ('y-',))
    # the left arm hangs, its sleeve rolled to the elbow
    f.prism('arm', 'y', ((-37, 134, 0), (6, 7.5)), ((-36, 175, 0), (6.5, 8)), JUMPER, L_ARM, ('y-', 'x+'))
    f.prism('forearm', 'y', ((-38, 98, 3), (5, 6.5)), ((-37, 134, 0), (5.5, 7)), FUR, L_HAND, ('y-', 'y+', 'x+'))
    # the right hand at the earpiece
    f.prism('arm', 'x', ((33, 170, 0), (6.5, 7.5)), ((57, 158, 3), (6, 6.5)), JUMPER, L_ARM, ('x-', 'y-'))
    f.prism('forearm', 'y', ((55, 156, 4), (5.5, 6.5)), ((35, 201, 5), (4.5, 5.5)), FUR, L_HAND, ('y-', 'y+'))
    head = f.prism('head', 'y', ((0, 180, 2), (23, 21)), ((0, 228, 1), (24, 22)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK, 'y+': MF_BACK})
    eyes(f, head['z+'], 11, 205, 216, 10)
    f.mark('cheeks', head['z+'], [(-23, 180.5), (23, 180.5), (23, 196), (10, 203), (-10, 203), (-23, 196)], CREAM, L_MARK)
    f.prism('muzzle', 'z', ((0, 191, 21), (10, 8)), ((0, 191, 33), (6, 5)), CREAM, L_SNOUT, ('z-', 'y-'), paint={'z+': TIP})
    f.mark('headband', head['y+'], (-24, 24, -3, 5), SET, L_MARK, MF_GLOW)
    f.box('earpiece', 23, 30, 196, 213, -6, 8, SET, L_EAR, ('y-', 'x-'))
    f.prism('ear', 'y', ((-12, 227, -3), (7, 4.5)), ((-14, 276, -6), (7, 4)), FUR, L_EAR, ('y-', 'y+'), paint={'z+': INNER})
    f.prism('ear tip', 'y', ((-14, 276, -6), (7, 4)), ((-15, 298, -7), (3.5, 2.5)), TIP, L_EAR, ('y-', 'y+'))
    f.prism('ear', 'y', ((12, 227, -3), (7, 4.5)), ((15, 270, -6), (7, 4)), FUR, L_EAR, ('y-', 'y+'), paint={'z+': INNER})
    f.prism('ear tip', 'x', ((13, 272, -6), (6, 4)), ((33, 282, -3), (2.5, 2.5)), TIP, L_EAR, ('x-', 'y-'))
    f.box('tail', -7, 7, 98, 112, -27, -15, CREAM, L_TAIL, ('y-', 'z+'))
    return f, pal


def kestrel():
    """KESTREL, pilot: a kestrel of about 28, slim, compact and very upright. A slate crown and nape, a cream face with the
    falcon's dark stripe under each eye, a hooked beak yellow at the base; a black flight suit with rust-orange shoulder
    panels and a high collar, and on the chest a darker square where a patch was taken off. Her helmet under one arm, the
    other hand on the hip, chin up."""
    SLATE, FACE, SUIT, RUST, BOOT, HELMET, BEAK, VISOR = 3, 4, 5, 6, 7, 8, 9, 10
    pal = dict(BASE)
    pal.update({SLATE: tone((74, 74, 74), (115, 115, 115), (131, 131, 131), (156, 156, 156)), FACE: CREAM_FUR, SUIT: DARK,
                RUST: tone((148, 49, 0), (180, 74, 0), (197, 82, 0), (213, 106, 8)), BOOT: BLACK,
                HELMET: tone((180, 180, 180), (222, 222, 222), (238, 238, 238), (255, 255, 255)),
                BEAK: tone((205, 172, 57), (255, 238, 90), (255, 238, 90), (255, 255, 131)), VISOR: flat((0, 24, 74))})
    f = Fig()
    shadow(f, 40, 26, x=-6)
    for sx in (-1, 1):
        leg(f, sx, 13, 100, SUIT, BOOT, hw=10, hd=11, ankle=20, toe=5)
    body = f.prism('suit', 'y', ((0, 98, 0), (24, 14)), ((0, 176, 0), (29, 14)), SUIT, L_BODY, ('y-',), paint={'y+': RUST},
                   flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.mark('patch', body['z+'], (-19, -8, 141, 152), INK, L_BADGE, MF_GLOW)
    f.mark('panel', body['z+'], (-28, 28, 160, 175.5), RUST, L_BADGE)
    f.mark('panel', body['z-'], (-28, 28, 160, 175.5), RUST, L_BADGE)
    f.box('collar', -14, 14, 176, 188, -12, 12, SUIT, L_NECK, ('y-', 'y+'))
    # the left arm, and the helmet under it
    f.prism('arm', 'y', ((-44, 130, 8), (5, 6.5)), ((-35, 175, 0), (6, 7.5)), SUIT, L_ARM, ('y-', 'x+'), paint={'y+': RUST})
    helmet = f.prism('helmet', 'y', ((-45, 100, 8), (13, 15)), ((-45, 129, 8), (11, 13)), HELMET, L_PROP, ('y-', 'x+'), flag={'z+': MF_BACK})
    f.mark('visor', helmet['z+'], (-54, -36, 109, 121), VISOR, L_TOP, MF_GLOW)
    # the right hand on the hip
    f.prism('arm', 'y', ((51, 134, -4), (5, 6.5)), ((35, 175, 0), (6, 7.5)), SUIT, L_ARM, ('y-', 'x-'), paint={'y+': RUST})
    f.prism('forearm', 'y', ((33, 104, 5), (5, 6.5)), ((51, 134, -4), (5, 6.5)), SUIT, L_ARM, ('y-', 'y+', 'x-'))
    with f.turned((0, 188, 0), rx=-7):
        head = f.prism('head', 'y', ((0, 186, 2), (21, 20)), ((0, 230, 2), (22, 21)), SLATE, L_HEAD, ('y-',), paint={'z+': FACE},
                       flag={'z+': MF_BACK, 'x+': MF_BACK, 'x-': MF_BACK})
        eyes(f, head['z+'], 11, 207, 216, 9)
        for sx in (-1, 1):
            f.mark('stripe', head['z+'], [(sx * 8, 207.5), (sx * 14, 207.5), (sx * 13, 191), (sx * 10, 191)], INK, L_MARK, MF_GLOW)
            f.mark('cheek', head['x+' if sx > 0 else 'x-'], (186.5, 207, 5, 22), FACE, L_MARK)
        f.prism('beak', 'z', ((0, 200, 20), (6, 6.5)), ((0, 192, 36), (2.5, 3)), BEAK, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    f.prism('tail', 'z', ((0, 84, -40), (15, 3)), ((0, 104, -12), (9, 4)), SLATE, L_TAIL, ('z+', 'y-'), paint={'z-': INK})
    return f, pal


def sable():
    """SABLE, ground liaison: a sable of about 30, sleek, of medium height. Dark chocolate fur, a pale golden throat,
    rounded ears with pale rims; a belted cream trench coat, a burgundy silk scarf, dark trousers, a brown satchel strap
    across the chest, a long thick dark tail. One hand on the hip, the other holding a folder."""
    FUR, FACE, THROAT, COAT, SCARF, TROUSER, SHOE, STRAP, FOLDER = 3, 4, 5, 6, 7, 8, 9, 10, 12
    pal = dict(BASE)
    pal.update({FUR: tone((57, 32, 16), (82, 57, 32), (98, 74, 49), (123, 82, 49)),
                FACE: tone((82, 57, 32), (123, 82, 49), (139, 98, 57), (156, 106, 65)),
                THROAT: tone((230, 164, 115), (255, 205, 172), (255, 213, 189), (255, 230, 205)),
                COAT: tone((205, 180, 156), (255, 222, 197), (255, 230, 205), (255, 238, 230)), SCARF: BURGUNDY,
                TROUSER: tone((24, 24, 24), (49, 49, 49), (65, 65, 65), (82, 82, 82)), SHOE: BLACK,
                STRAP: tone((98, 74, 41), (131, 98, 57), (148, 106, 65), (172, 123, 74)),
                FOLDER: tone((0, 41, 139), (41, 90, 222), (74, 115, 222), (131, 156, 230))})
    f = Fig()
    shadow(f, 40, 28)
    for sx in (-1, 1):
        leg(f, sx, 12, 60, TROUSER, SHOE, hw=9.5, hd=10.5, ankle=14, toe=5)
    f.prism('skirt', 'y', ((0, 54, 0), (30, 20)), ((0, 114, 0), (21, 13.5)), COAT, L_HIP, ('y-', 'y+'))
    body = f.prism('coat', 'y', ((0, 114, 0), (21, 13.5)), ((0, 176, 0), (29, 15)), COAT, L_BODY, ('y-',), flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.mark('scarf end', body['z+'], (4, 15, 142, 175.5), SCARF, L_BADGE)
    f.mark('strap', body['z+'], [(-25, 175.5), (-17, 175.5), (20, 118), (12, 118)], STRAP, L_BADGE)
    f.mark('strap', body['z-'], [(-25, 175.5), (-17, 175.5), (20, 118), (12, 118)], STRAP, L_BADGE)
    f.box('scarf', -17, 17, 174, 186, -15, 15, SCARF, L_NECK, ('y-', 'y+'))
    # the right hand holds the folder
    f.prism('arm', 'y', ((38, 132, 4), (5, 6.5)), ((36, 175, 0), (6, 7.5)), COAT, L_ARM, ('y-', 'x-'))
    f.prism('forearm', 'z', ((38, 132, 4), (5, 5.5)), ((31, 138, 27), (4.5, 5)), COAT, L_HAND, ('z-', 'y-', 'x-'), paint={'z+': FUR})
    f.box('folder', 15, 39, 120, 154, 27, 32, FOLDER, L_PROP, ('y-', 'z-', 'x-'))
    # the left on the hip
    f.prism('arm', 'y', ((-51, 134, -4), (5, 6.5)), ((-36, 175, 0), (6, 7.5)), COAT, L_ARM, ('y-', 'x+'))
    f.prism('forearm', 'y', ((-33, 106, 5), (5, 6.5)), ((-51, 134, -4), (5, 6.5)), COAT, L_ARM, ('y-', 'y+', 'x+'))
    head = f.prism('head', 'y', ((0, 182, 2), (22, 20)), ((0, 226, 1), (23, 21)), FUR, L_HEAD, ('y-',), paint={'z+': FACE},
                   flag={'z+': MF_BACK, 'y+': MF_BACK})
    eyes(f, head['z+'], 11, 206, 215, 9)
    f.mark('throat', head['z+'], [(-17, 182.5), (17, 182.5), (9, 193), (-9, 193)], THROAT, L_MARK)
    f.prism('muzzle', 'z', ((0, 196, 20), (9, 7)), ((0, 196, 32), (5, 4.5)), FACE, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    for sx in (-1, 1):
        f.prism('ear', 'y', ((sx * 15, 226, 0), (8, 4)), ((sx * 17, 239, 0), (6, 3.5)), FUR, L_EAR, ('y-', 'x-' if sx > 0 else 'x+'),
                paint={'y+': THROAT})
    f.prism('tail', 'z', ((-8, 30, -72), (7, 7)), ((0, 80, -16), (9, 9)), FUR, L_TAIL, ('z+', 'y-'))
    return f, pal


# ---- the pilot ----
def fox(pose=0):
    """FOX, the pilot: a red fox of about 25, athletic. Orange stunt jacket with a white stripe, blue jeans, dark boots,
    driving gloves; pointed ears with black backs, a white muzzle and cheeks, a bushy white-tipped tail. Pose 0 stands, 1
    and 2 are the two halves of his stride."""
    FUR, WHITE, JACKET, JEANS, BOOT, EARB = 3, 4, 5, 6, 7, 8
    pal = dict(BASE)
    pal.update({FUR: tone((172, 65, 0), (205, 98, 0), (230, 115, 24), (246, 131, 32)), WHITE: WHITE_FUR,
                JACKET: tone((222, 106, 16), (255, 139, 32), (255, 156, 74), (255, 189, 139)),
                JEANS: tone((0, 41, 139), (0, 57, 197), (41, 90, 222), (98, 131, 230)), BOOT: DARK, EARB: BLACK})
    s = (0, 30, -30)[pose]             # the right foot's swing forward
    a = (0, 24, -24)[pose]             # the left hand's
    lean = 5 if pose else 0
    f = Fig()
    shadow(f, 40, 34 if pose else 26)
    for sx in (-1, 1):
        leg(f, sx, 15, 98, JEANS, BOOT, hw=11, hd=12, foot=(0, s * sx), inner=bool(pose))
    body = f.prism('jacket', 'y', ((0, 96, 0), (25, 14)), ((0, 174, lean), (32, 16)), JACKET, L_BODY, ('y-',),
                   flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.mark('stripe', body['z+'], (-30, 30, 140, 152), WHITE, L_BADGE)
    f.mark('stripe', body['z-'], (-30, 30, 140, 152), WHITE, L_BADGE)
    for sx in (-1, 1):
        hz = -a * sx
        x = sx * 38
        inner = 'x-' if sx > 0 else 'x+'
        f.prism('arm', 'y', ((x + sx * 2, 112, hz + lean / 2.0 + 2), (5.5, 7)), ((x, 173, lean), (6.5, 8)), JACKET, L_ARM, ('y-', inner))
        f.prism('glove', 'y', ((x + sx * 2, 96, hz * 1.25 + lean / 2.0 + 4), (5.5, 7)), ((x + sx * 2, 112, hz + lean / 2.0 + 2), (6, 7.5)), BOOT,
                L_HAND, ('y+', 'y-', inner))
    hz0 = lean + 2
    head = f.prism('head', 'y', ((0, 174, hz0), (28, 22)), ((0, 222, hz0), (23, 21)), FUR, L_HEAD, ('y-',),
                   flag={'z+': MF_BACK, 'y+': MF_BACK})
    eyes(f, head['z+'], 12, 203, 213, 10)
    f.mark('cheeks', head['z+'], [(-28, 174.5), (28, 174.5), (26, 196), (12, 202), (-12, 202), (-26, 196)], WHITE, L_MARK, MF_GLOW)
    f.prism('muzzle', 'z', ((0, 187, hz0 + 21), (11, 8.5)), ((0, 188, hz0 + 42), (5.5, 5)), WHITE, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    for sx in (-1, 1):
        f.prism('ear', 'y', ((sx * 14, 221, hz0 - 3), (10, 5)), ((sx * 18, 258, hz0 - 4), (2, 2)), FUR, L_EAR, ('y-', 'y+'), paint={'z-': EARB})
    tx = (-8, -3, -13)[pose]
    f.prism('tail', 'z', ((tx, 84, -52), (14, 14)), ((0, 106, -13), (8, 9)), FUR, L_TAIL, ('z+', 'z-', 'y-'))
    f.prism('tail tip', 'z', ((tx * 1.5, 70, -78), (5, 5)), ((tx, 84, -52), (14, 14)), WHITE, L_TAIL, ('z+', 'y-'))
    return f, pal


SCALE = {W.ROOK: 276, W.PIP: 205, W.NOVA: 252, W.DUSTY: 266, W.QUILL: 220, W.JUNO: 262, W.KESTREL: 250, W.SABLE: 248, W.FOX: 256}
CREW = {W.ROOK: rook, W.PIP: pip, W.NOVA: nova, W.DUSTY: dusty, W.QUILL: quill, W.JUNO: juno, W.KESTREL: kestrel, W.SABLE: sable}
_made, TAGS = {}, {}                   # (TAGS[who][pose]: each face's name, in the order of the parts' faces: for the pictures and the sort check)


def figures():
    if not _made:
        for who in range(W.ROOK, W.FOX + 1):
            built = [fox(p) for p in range(3)] if who == W.FOX else [CREW[who]()]
            TAGS[who] = [[] for _ in built]
            _made[who] = {'scale': SCALE[who], 'palette': built[0][1], 'poses': [b[0].parts(TAGS[who][i]) for i, b in enumerate(built)]}
    return _made


def check(figs=None):
    """What every figure must keep (the renderer's limits and the frame the station draws them in)."""
    figs = figs or figures()
    assert set(figs) == set(range(W.ROOK, W.FOX + 1)), sorted(figs)
    for who, fg in figs.items():
        name = W.NAMES[who]
        assert isinstance(fg['scale'], int) and 160 <= fg['scale'] <= 320, name
        assert len(fg['poses']) == (3 if who == W.FOX else 1), name
        for slot, cols in fg['palette'].items():
            assert 0 < slot < 16 and slot not in (11, 13), '%s: slot %d' % (name, slot)
            assert len(cols) == 4 and all(len(c) == 3 and all(0 <= v <= 255 for v in c) for c in cols), name
        for pose in fg['poses']:
            assert 1 <= len(pose) <= MAX_PARTS, '%s: %d parts' % (name, len(pose))
            nf = sum(len(fs) for vs, fs in pose)
            assert nf <= MAX_FACES, '%s: %d faces' % (name, nf)
            ys = [p[1] for vs, fs in pose for p in vs]
            assert min(ys) == 0 and max(ys) < 320, '%s: y %d..%d' % (name, min(ys), max(ys))
            for vs, fs in pose:
                assert len(vs) <= MAX_V and len(set(vs)) == len(vs), name
                assert all(abs(c) < 400 for p in vs for c in p), name
                for (n, slot, flags, idx, normal) in fs:
                    assert 3 <= n <= 6 and n == len(idx) == len(set(idx)) and all(0 <= i < len(vs) for i in idx), name
                    assert slot in fg['palette'], '%s: slot %d has no colours' % (name, slot)
                    assert not flags & ~(MF_TWO | MF_GLOW | MF_BACK), name
                    assert abs(_dot(normal, normal) - 1) < 1e-6, name
                    pts = [vs[i] for i in idx]
                    assert _dot(_newell(pts), normal) > 0.97, '%s: a normal against its face %s' % (name, pts)
                    c = [sum(p[k] for p in pts) / float(n) for k in range(3)]
                    assert all(abs(_dot((p[0] - c[0], p[1] - c[1], p[2] - c[2]), normal)) < 1.5 for p in pts), '%s: a bent face %s' % (name, pts)
                    for i in range(n):         # convex: every corner turns the same way round the normal
                        p, q, r = pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
                        e1, e2 = (q[0] - p[0], q[1] - p[1], q[2] - p[2]), (r[0] - q[0], r[1] - q[1], r[2] - q[2])
                        cr = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
                        assert _dot(cr, normal) > -3.0, '%s: a face that is not convex %s' % (name, pts)
    return figs


# ---- a look at them, drawn as the game draws them ----
INV_N = [0, 65535, 32768, 21845, 16384, 13107, 10923]     # render.c's inv_n: the middle of a face is (sum of z * this) >> 16
CAM_ROOM = (0, 620, -960, 170, 100)      # a room's camera as stgeo has them (x, y, z, the height and depth it looks at): somebody at z = 0 is 45 pixels tall
CAM_TALK = (0, 470, -640, 200, 0)        # nearer and lower, as in a conversation: 70 pixels
CAM_HIGH = (0, 1100, -1450, 250, 600)    # the old rooms' camera: 30 pixels, from higher up
CAM_LOW = (0, 400, -900, 210, 0)         # a low one
FLOORS = [(131, 131, 131), (49, 49, 49), (0, 24, 74), (172, 148, 115)]


def _faces(fig, pose, x, z, yaw, cam, focal=G.FOCAL, first=0):
    """A figure's faces as model_draw hands them over, in order, those that face the camera only:
    [(key, flags, [(sx, sy) 28.4], rgb at its level, (normal, d) its plane in the camera's frame, on the floor, number)]."""
    px, py, pz, ty, tz = cam
    fy, fz = ty - py, tz - pz
    m = math.hypot(fy, fz)
    fy, fz = fy / m, fz / m
    k = fig['scale'] * G.PSCALE / 65536.0
    t = (yaw & 0xffff) * math.pi / 32768
    cs, sn = math.cos(t), math.sin(t)
    sun = [c / 16384.0 for c in G.SUN]
    sun_m = (sun[0] * cs - sun[2] * sn, sun[1], sun[0] * sn + sun[2] * cs)          # the sun and the camera in the figure's own frame
    c = (px - x, py, pz - z)
    cam_m = ((c[0] * cs - c[2] * sn) / k, c[1] / k, (c[0] * sn + c[2] * cs) / k)
    pal = dict(G.STD)
    pal.update(fig['palette'])
    out = []
    number = first - 1
    for vs, fs in fig['poses'][pose]:
        cv = []
        for q in vs:
            wx, wy, wz = x + (q[0] * cs + q[2] * sn) * k, q[1] * k, z + (-q[0] * sn + q[2] * cs) * k
            dx, dy, dz = wx - px, wy - py, wz - pz
            cv.append((math.floor(dx), math.floor(dy * fz - dz * fy), math.floor(dy * fy + dz * fz)))
        for (n, slot, flags, idx, nr) in fs:
            number += 1
            a = vs[idx[0]]
            if not flags & MF_TWO and nr[0] * (a[0] - cam_m[0]) + nr[1] * (a[1] - cam_m[1]) + nr[2] * (a[2] - cam_m[2]) >= 0:
                continue
            l = _dot(nr, sun_m)
            if flags & MF_TWO and l < 0:
                l = -l
            lv = 3 if flags & MF_GLOW else max(0, min(3, int(math.floor((l + 1) * 2 + 1e-9))))
            pts = [cv[i] for i in idx]
            if min(q[2] for q in pts) < 24:
                continue
            key = max(q[2] for q in pts) if flags & MF_BACK else (sum(q[2] for q in pts) * INV_N[n]) >> 16
            xy = [(1920 + int(math.floor(q[0] * focal * 16.0 / q[2])), 1280 - int(math.floor(q[1] * focal * 16.0 / q[2]))) for q in pts]
            e1 = [pts[1][i] - pts[0][i] for i in range(3)]
            pn = None
            for j in range(2, n):                                   # the face's plane as the camera has it
                e2 = [pts[j][i] - pts[0][i] for i in range(3)]
                cr = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
                if pn is None or _dot(cr, cr) > _dot(pn, pn):
                    pn = cr
            out.append((key, flags, xy, pal[slot][lv], (pn, _dot(pn, pts[0])), max(vs[i][1] for i in idx) <= 3, number))
    return out


def _spans(xy, w, h):
    """The pixels of a convex polygon (28.4 corners) as fill.s sets them: those whose centres are inside. -> (y, x0, x1)"""
    ys = [p[1] for p in xy]
    n = len(xy)
    for y in range(max(0, (min(ys) + 7) >> 4), min(h, (max(ys) + 7) >> 4)):
        yc = y * 16 + 8
        xs = []
        for i in range(n):
            (xa, ya), (xb, yb) = xy[i], xy[(i + 1) % n]
            if (ya <= yc < yb) or (yb <= yc < ya):
                xs.append(xa + (xb - xa) * (yc - ya) / float(yb - ya))
        if len(xs) >= 2:
            x0, x1 = max(0, int(math.ceil(min(xs) / 16.0 - 0.5))), min(w, int(math.ceil(max(xs) / 16.0 - 0.5)))
            if x1 > x0:
                yield y, x0, x1


def _order(faces, phase):
    """The order the buckets come out in: far ones first, and in a bucket the face handed over last first."""
    return sorted(range(len(faces)), key=lambda i: (-((faces[i][0] + phase) >> 5), -i))


def _truth(faces, spans, w, h, focal):
    """Which face is nearest at each pixel (what the buckets' order should come to)."""
    who = [[None] * w for _ in range(h)]
    depth = [[1e30] * w for _ in range(h)]
    for i, f in enumerate(faces):
        pn, pd = f[4]
        for y, x0, x1 in spans[i]:
            for x in range(x0, x1):
                den = pn[0] * (x + 0.5 - w / 2.0) / focal - pn[1] * (y + 0.5 - h / 2.0) / focal + pn[2]
                zz = pd / den if abs(den) > 1e-9 else 1e29
                if f[5]:
                    zz += 1e6              # (the shadow lies on the floor: under everything)
                if zz < depth[y][x]:
                    depth[y][x], who[y][x] = zz, i
    return who


def draw(items, cam, floor=(123, 123, 123), size=(240, 160), phase=0, truth=False, focal=G.FOCAL, shown=None, flat=None):
    """A picture of figures as the game draws them: items [(figure, pose, x, z, yaw)], the camera as a room's. phase moves
    the buckets' edges (0..31: as if everything stood that much farther off). truth: every pixel by its real depth
    instead, which is what the buckets should come to. flat: one colour for all of them (a silhouette). -> rows of rgb"""
    import stpal
    shown = shown or stpal.shown()
    w, h = size
    faces = []
    for it in items:
        faces += _faces(it[0], it[1], it[2], it[3], it[4], cam, focal)
    faces = [f[:2] + ([(q[0] - 1920 + w * 8, q[1] - 1280 + h * 8) for q in f[2]],) + f[3:] for f in faces]
    spans = [list(_spans(f[2], w, h)) for f in faces]
    rgb = [[shown(*floor)] * w for _ in range(h)]
    if truth:
        who = _truth(faces, spans, w, h, focal)
        for y in range(h):
            for x in range(w):
                if who[y][x] is not None:
                    rgb[y][x] = shown(*faces[who[y][x]][3])
        return rgb
    for i in _order(faces, phase):
        if flat and faces[i][5]:
            continue
        col = flat or shown(*faces[i][3])
        for y, x0, x1 in spans[i]:
            rgb[y][x0:x1] = [col] * (x1 - x0)
    return rgb


def _image(rgb, zoom=1):
    from PIL import Image
    img = Image.new('RGB', (len(rgb[0]), len(rgb)))
    img.putdata([c for row in rgb for c in row])
    return img.resize((img.width * zoom, img.height * zoom), 0) if zoom != 1 else img


def _cell(fg, pose, yaw, floor, cw, ch, cam=None, **kw):
    rgb = draw([(fg, pose, 0, 0, yaw)], cam or CAM_ROOM, floor, **kw)
    return _image(rgb).crop((120 - cw // 2, 112 - ch, 120 + cw // 2, 112))


def turn_sheet(who, out, figs=None):
    """One figure from 16 sides as the game draws it at 45 pixels: 1x on four floors, then 4x on a light and a dark one
    (and the pilot's stride)."""
    from PIL import Image
    figs = figs or figures()
    fg = figs[who]
    cw, ch = 44, 80
    rows = []
    for pair in (FLOORS[:2], FLOORS[2:]):
        row = Image.new('RGB', (cw * 32, ch))
        for k, fl in enumerate(pair):
            for i in range(16):
                row.paste(_cell(fg, 0, i * 4096, fl, cw, ch), ((k * 16 + i) * cw, 0))
        rows.append(row)
    for pose, fl in [(0, FLOORS[0]), (0, FLOORS[1])] + [(p, FLOORS[0]) for p in range(1, len(fg['poses']))]:
        for half in range(2):
            row = Image.new('RGB', (cw * 32, ch * 4))
            for i in range(8):
                row.paste(_cell(fg, pose, (half * 8 + i) * 4096, fl, cw, ch).resize((cw * 4, ch * 4), 0), (i * cw * 4, 0))
            rows.append(row)
    sheet = Image.new('RGB', (cw * 32, sum(r.height for r in rows)))
    y = 0
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height
    sheet.save(os.path.join(out, 'turn-%s.png' % W.NAMES[who].lower()))
    return sheet


def big_sheet(who, out, figs=None, yaws=(32768, 40960, 49152, 57344, 0, 8192, 16384, 24576), pose=0):
    """The same figure three times the size (not a size the game shows: for a close look at the shapes)."""
    from PIL import Image
    figs = figs or figures()
    fg = figs[who]
    cw, ch = 150, 240
    sheet = Image.new('RGB', (cw * len(yaws), ch))
    for i, yaw in enumerate(yaws):
        rgb = draw([(fg, pose, 0, 0, yaw)], CAM_ROOM, FLOORS[0], size=(cw, ch), focal=G.FOCAL * 3)
        sheet.paste(_image(rgb), (i * cw, 0))
    sheet.save(os.path.join(out, 'big-%s%s.png' % (W.NAMES[who].lower(), '-%d' % pose if pose else '')))
    return sheet


def lineup(out, figs=None):
    """Everybody side by side as a room shows them (45 pixels for a city person): from in front, from behind and from two
    sides, on a light and a dark floor at 1x, as black shapes, and from in front and behind at 4x."""
    from PIL import Image
    figs = figs or figures()
    w, h = 400, 104
    order = [W.ROOK, W.PIP, W.NOVA, W.DUSTY, W.FOX, W.QUILL, W.JUNO, W.KESTREL, W.SABLE]
    cam = CAM_ROOM[:3] + (CAM_ROOM[3] + 40,) + CAM_ROOM[4:]

    def row(yaw, floor, **kw):
        return _image(draw([(figs[p], 0, (i - 4) * 190, 0, yaw) for i, p in enumerate(order)], cam, floor, size=(w, h), **kw))
    strips = [row(32768, FLOORS[0]), row(32768, FLOORS[1]), row(0, FLOORS[0]), row(0, FLOORS[1]), row(45056, FLOORS[3]), row(20480, FLOORS[2]),
              row(32768, (255, 255, 255), flat=(0, 0, 0), shown=lambda r, g, b: (r, g, b)),
              row(49152, (255, 255, 255), flat=(0, 0, 0), shown=lambda r, g, b: (r, g, b))]
    sheet = Image.new('RGB', (w * 4, h * 2 + h * 4 * 2))
    for i, st in enumerate(strips):
        sheet.paste(st, ((i % 4) * w, (i // 4) * h))
    sheet.paste(strips[0].resize((w * 4, h * 4), 0), (0, h * 2))
    sheet.paste(strips[3].resize((w * 4, h * 4), 0), (0, h * 6))
    sheet.save(os.path.join(out, 'lineup.png'))
    return sheet


def sort_check(figs=None, only=None, verbose=True):
    """How far the buckets' order is from real depth: every figure from 16 sides, by four cameras, with the buckets' edges
    at eight places; counts the pixels that show another colour than the nearest face's. -> {(who, pose): (worst, mean)}"""
    figs = figs or figures()
    views = [(CAM_ROOM, 0), (CAM_ROOM, -500), (CAM_ROOM, 500), (CAM_TALK, 0), (CAM_HIGH, 0), (CAM_LOW, 0)]
    w, h = 240, 160
    res = {}
    for who in sorted(figs):
        if only and who not in only:
            continue
        fg = figs[who]
        for pose in range(len(fg['poses'])):
            tags = TAGS[who][pose]
            pairs, worst, total, n = {}, (0, None), 0, 0
            for vi, (cam, x) in enumerate(views):
                for yaw in range(0, 65536, 4096):
                    faces = _faces(fg, pose, x, 0, yaw, cam)
                    spans = [list(_spans(f[2], w, h)) for f in faces]
                    truth = _truth(faces, spans, w, h, G.FOCAL)
                    for phase in range(0, 32, 4):
                        got = {}
                        for i in _order(faces, phase):
                            for y, x0, x1 in spans[i]:
                                for xx in range(x0, x1):
                                    got[(y, xx)] = i
                        bad = 0
                        for (y, xx), i in got.items():
                            t = truth[y][xx]
                            if t != i and faces[t][3] != faces[i][3]:
                                bad += 1
                                key = (tags[faces[i][6]], tags[faces[t][6]])
                                pairs[key] = pairs.get(key, 0) + 1
                        total += bad
                        n += 1
                        if bad > worst[0]:
                            worst = (bad, (vi, yaw // 4096, phase))
            res[(who, pose)] = (worst[0], total / float(n))
            if verbose:
                print('%-8s pose %d: worst %3d pixels (view %s), mean %.2f' % (W.NAMES[who], pose, worst[0], worst[1], total / float(n)))
                for (a, b), c in sorted(pairs.items(), key=lambda t: -t[1])[:8]:
                    print('      %5d  %s drawn over %s' % (c, a, b))
    return res


if __name__ == '__main__':
    figs = check()
    for who, fg in sorted(figs.items()):
        for i, pose in enumerate(fg['poses']):
            vs = [p for part in pose for p in part[0]]
            k = fg['scale'] * G.PSCALE / 65536.0
            print('%-8s pose %d: scale %3d, %d parts, %3d vertices (%s), %2d faces; in the room %3d wide %3d high %3d deep' % (
                W.NAMES[who], i, fg['scale'], len(pose), len(vs), '+'.join(str(len(p[0])) for p in pose), sum(len(p[1]) for p in pose),
                k * (max(p[0] for p in vs) - min(p[0] for p in vs)), k * max(p[1] for p in vs), k * (max(p[2] for p in vs) - min(p[2] for p in vs))))
    if len(sys.argv) > 1 and sys.argv[1] == 'sort':
        sort_check(figs, [getattr(W, n.upper()) for n in sys.argv[2:]] or None)
    elif len(sys.argv) > 1:
        os.makedirs(sys.argv[1], exist_ok=True)
        lineup(sys.argv[1], figs)
        for who in sorted(figs):
            if len(sys.argv) > 2 and W.NAMES[who].lower() not in sys.argv[2:]:
                continue
            turn_sheet(who, sys.argv[1], figs)
            big_sheet(who, sys.argv[1], figs)
