"""The people aboard Fox Station as models: each crew member and the pilot in their own shape, colours and stance, in the
model format the renderer reads. station.py packs them into st_blob; stationdraw.c draws them (nothing of the city's
pedestrian models is used in the station).

figures() -> {who: {'scale': int, 'palette': {slot: (rgb at level 0, 1, 2, 3)}, 'poses': [[part, ...], ...],
                    'room': [[part, ...], ...]}}
    who       a crew number (stwords.ROOK .. SABLE) or stwords.FOX
    scale     256 = the size of the city's people (the station then draws everybody 1.5 times that); a small crew member less
    palette   the figure's own colour slots at the renderer's four light levels, 8 bits a channel (the build takes the
              nearest colour the screen has: stpal.py). Slots 0, 11 and 13 are never used here: they are the three that
              model_draw can swap for a paint job
    poses     crew: one stance. The pilot: three (standing, and the two halves of his stride). Drawn whole in the
              conversation shot, where the picture stands still and is kept
    room      the same poses, lighter, for the room cameras (the figure 30 to 64 pixels tall, the picture drawn anew while
              the pilot walks): the same person in the same stance, colours and silhouette, and the marks that read at that
              size; what is under about 4 pixels there, and what those cameras never see, left out. At most ROOM_FACES
              faces and ROOM_POINTS points a pose. The game changes from one to the other only where its camera does
              (into the conversation shot and out of it), never while the picture is watched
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
python3 tools/content/stpeople.py sort [names]       counts the pixels the bucket sort gets wrong, over sides and cameras
                                                     (sortall: every side for the crew too, not only those they are seen from)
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
ROOM_FACES, ROOM_POINTS = 40, 100      # a pose of a room version (a face costs the renderer about 3 ticks of 61 us drawn,
                                       # a point about a twentieth of that: about 90 points is the aim)

# layers: a pose's faces are written out in this order, and in a bucket of equal depth the earlier face is drawn over the later
(L_TOP, L_PROP, L_HAND, L_ARM, L_SNOUT, L_MARK, L_EAR, L_CROWN, L_HEAD, L_NECK, L_BADGE, L_TAIL, L_BODY, L_HIP, L_LEG, L_SHOE,
 L_SHADOW) = range(17)

# slots every figure uses the same way (the rest are each figure's own; 0, 11 and 13 stay free)
SHADOW, INK = 1, 2
# every face of a box sorted by its farthest point (a limb beside a body: see Fig)
FAR = {n: MF_BACK for n in ('x+', 'x-', 'y+', 'y-', 'z+', 'z-')}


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

    def hull(self, tag, ra, rb, slot, layer, skip=(), paint=None, flag=None, lay=None, cap=()):
        """A solid between two rings of corners (as many in each, in the same turn round it; ring b may be one point: a
        cone): a face for each side, side i running from corner i to corner i + 1, and an end where cap names it ('a',
        'b'). skip leaves sides out, paint {side or end: slot}, flag {side or end: flags} and lay {side or end: layer}
        change one; normals point out of the solid. -> {side or end: (a point of it, its normal)} for mark()."""
        n = len(ra)
        rb = list(rb) if len(rb) == n else [tuple(rb[0])] * n
        allp = [tuple(p) for p in ra] + [tuple(p) for p in rb]
        c = [sum(p[k] for p in allp) / float(len(allp)) for k in range(3)]
        todo = [(i, [ra[i], ra[(i + 1) % n], rb[(i + 1) % n], rb[i]]) for i in range(n)]
        todo += [(e, list(r)) for e, r in (('a', ra), ('b', rb)) if e in cap]
        planes = {}
        for name, pts in todo:
            pts = [tuple(float(v) for v in p) for i, p in enumerate(pts) if tuple(p) != tuple(pts[i - 1])]
            if len(pts) < 3:
                continue
            fc = [sum(p[k] for p in pts) / float(len(pts)) for k in range(3)]
            out = tuple(fc[k] - c[k] for k in range(3))
            nrm = _newell(pts)
            if _dot(nrm, out) < 0:
                nrm = (-nrm[0], -nrm[1], -nrm[2])
            planes[name] = (pts[0], nrm)
            if name in skip:
                continue
            self.poly('%s %s' % (tag, name), pts, (paint or {}).get(name, slot), (lay or {}).get(name, layer), (flag or {}).get(name, 0),
                      out=out)
        return planes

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


BASE = {SHADOW: flat((32, 32, 32)), INK: flat((16, 16, 16))}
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
    stands foot = (dx, dz) off and the hip top = (dx, dz) off (a stride, a slouch). The leg ends where the body begins (hip)
    and the shoe where the leg does (they share the ring of the ankle). inner: the side toward the other leg too (it shows
    when the legs part)."""
    skip = ('y+', 'y-') + (() if inner else ('x-' if sx > 0 else 'x+',))
    x = sx * xc
    ring = ((x + foot[0], ankle, foot[1]), (hw - 1, hd - 1))
    f.prism('leg', 'y', ring, ((x + top[0], hip, top[1]), (hw, hd)), slot, L_LEG, skip)
    f.prism('shoe', 'y', ((x + foot[0], 0, foot[1] + toe), (hw, hd - 1 + toe)), ring, shoe, L_SHOE, skip)


def eyes(f, plane, x, y0, y1, w, slot=INK, flags=MF_GLOW, lift=1.0):
    for sx in (-1, 1):
        f.mark('eye', plane, (sx * x - w / 2.0, sx * x + w / 2.0, y0, y1), slot, L_MARK, flags, lift)


# ---- the room versions' shapes: fewer faces, closed from every side the room cameras see ----
def tri(x, y, z, hw, hd, back=False):
    """Three corners across an upright limb at height y: two in front and one behind (back: two behind, one in front)."""
    if back:
        return [(x + hw, y, z - hd), (x - hw, y, z - hd), (x, y, z + hd)]
    return [(x - hw, y, z + hd), (x + hw, y, z + hd), (x, y, z - hd)]


def roof(x, y, z, hw, hh):
    """Three corners across something that runs along z (a tail, a snout): two below and one on top. Side 0 is its left
    slope, 1 its right one, 2 the underside, which no room camera sees (they all look down)."""
    return [(x - hw, y - hh, z), (x, y + hh, z), (x + hw, y - hh, z)]


def leg3(f, sx, xc, hip, slot, shoe=None, hw=10, hd=11, ankle=14, toe=6, foot=(0, 0), top=(0, 0)):
    """leg() for the room cameras: three sides, so it is closed from every side with no inner face when the legs part;
    the shoe the same below the ankle, or (shoe None) the leg down to the floor."""
    x = sx * xc
    up = tri(x + top[0], hip, top[1], hw, hd)
    if shoe is None:
        f.hull('leg', tri(x + foot[0], 0, foot[1], hw - 1, hd - 1), up, slot, L_LEG)
        return
    ank = tri(x + foot[0], ankle, foot[1], hw - 1, hd - 1)
    f.hull('leg', ank, up, slot, L_LEG)
    f.hull('shoe', tri(x + foot[0], 0, foot[1] + toe / 2.0, hw, hd - 1 + toe / 2.0), ank, shoe, L_SHOE)


def ear3(f, x, y, z, hw, hd, tip, front, back, layer=L_EAR):
    """A pointed ear of three faces: a base of three corners (two behind, one in front) on the head and a tip; the face
    behind in `back`'s colour, the two in front in `front`'s."""
    f.hull('ear', tri(x, y, z, hw, hd, back=True), [tip], front, layer, paint={0: back})


def ear2(f, x, y, z, hw, tip, front, back, turn=25, layer=L_EAR, shape=None):
    """A thin ear: one triangle (or `shape`, a convex outline (a, b) across it and up) standing on the head at (x, y, z),
    turned out from facing ahead by `turn` degrees (toward its own side), seen from in front in `front`'s colour and from
    behind in `back`'s: two faces on the same corners, of which only one is ever drawn."""
    sx = 1 if x >= 0 else -1
    t = math.radians(turn) * sx
    nrm = (math.sin(t), 0.0, math.cos(t))
    h = (math.cos(t), 0.0, -math.sin(t))
    if shape is None:
        pts = [(x - hw * h[0], y, z - hw * h[2]), (x + hw * h[0], y, z + hw * h[2]), tuple(tip)]
    else:
        pts = [(x + a * h[0], y + b, z + a * h[2]) for a, b in shape]
    f.poly('ear', pts, front, layer, out=nrm)
    f.poly('ear back', pts, back, layer, out=(-nrm[0], -nrm[1], -nrm[2]))


def limb3(f, tag, a, b, wa, wb, slot, layer, front=(0, 0, 1), skip=(), paint=None, flag=None):
    """A limb of three sides from the middle of one end (a) to the other's (b): wa and wb are (half its breadth, half its
    depth) there; side 0 is flat and looks along `front` (as far as the limb lets it), sides 1 and 2 meet in a ridge behind.
    Closed from every side but its ends, in 6 points."""
    d = [b[k] - a[k] for k in range(3)]
    m = math.sqrt(_dot(d, d))
    d = [c / m for c in d]
    u = [front[k] - _dot(front, d) * d[k] for k in range(3)]
    mu = math.sqrt(_dot(u, u))
    u = [c / mu for c in u]
    v = (d[1] * u[2] - d[2] * u[1], d[2] * u[0] - d[0] * u[2], d[0] * u[1] - d[1] * u[0])

    def ring(c, w):
        return [tuple(c[k] + w[1] * u[k] + w[0] * v[k] for k in range(3)), tuple(c[k] + w[1] * u[k] - w[0] * v[k] for k in range(3)),
                tuple(c[k] - w[1] * u[k] for k in range(3))]
    return f.hull(tag, ring(a, wa), ring(b, wb), slot, layer, skip=skip, paint=paint, flag=flag)


def chain3(f, tag, joints, slots, layer):
    """An arm or a leg bent at its joints, for the room cameras: three sides a piece between level rings of three corners
    (two in front, one behind) round each joint (x, y, z, half its breadth, half its depth), the pieces in `slots`' colours
    (one a piece), each joint's ring shared by the pieces on either side of it."""
    rings = [tri(x, y, z, hw, hd) for (x, y, z, hw, hd) in joints]
    for i in range(len(rings) - 1):
        f.hull(tag, rings[i], rings[i + 1], slots[i], layer)


def box4(f, tag, x0, x1, y0, y1, z0, z1, slot, layer, top=None, front=None, flag=None, back=False):
    """A box as the room cameras see one of the crew (from in front, never from behind, always from above): its front, its two
    sides and its top (top and front may take their own colours); back: its back too (somebody seen from every side)."""
    skip = ('y-',) + (() if back else ('z-',))
    paint = {}
    if top is not None:
        paint['y+'] = top
    if front is not None:
        paint['z+'] = front
    return f.box(tag, x0, x1, y0, y1, z0, z1, slot, layer, skip, paint=paint, flag=flag)


def snout(f, x, y, z0, z1, w0, h0, w1, h1, slot, nose=None, layer=L_SNOUT):
    """A muzzle or a beak for the room cameras: two slopes from the face (z0) to its end (z1), the end a nose of its own colour
    (none: the slopes meet in a point)."""
    if nose is None:
        f.hull('snout', roof(x, y, z0, w0, h0), [(x, y - h1, z1)], slot, layer, skip=(2,))
    else:
        f.hull('snout', roof(x, y, z0, w0, h0), roof(x, y, z1, w1, h1), slot, layer, skip=(2,), cap=('b',), paint={'b': nose})


# ---- the crew ----
def rook(room=False):
    """ROOK, commander: a badger of about 55, the biggest aboard. White face, two black stripes over the eyes to small
    white-rimmed ears, grey at the back; a dark navy command coat with brass buttons and shoulder tabs, grey trousers,
    black boots. He stands square, a tin mug of tea held at his chest, the other arm behind his back."""
    WHITE, GREY, NAVY, TROUSER, BOOT, GOLD, TIN, TEA, STRIPE, MUZZLE, IRIS = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15
    pal = dict(BASE)
    pal.update({WHITE: tone((213, 213, 213), (246, 246, 246), (255, 255, 255), (255, 255, 255)),
                GREY: tone((98, 98, 98), (131, 131, 131), (139, 139, 139), (164, 164, 164)),
                NAVY: tone((0, 24, 74), (0, 32, 98), (0, 41, 139), (0, 49, 156)), IRIS: flat((189, 139, 41)),
                TROUSER: tone((74, 74, 74), (98, 98, 98), (115, 115, 115), (139, 139, 139)), BOOT: BLACK, GOLD: BRASS,
                TIN: tone((139, 139, 139), (180, 180, 180), (205, 205, 205), (238, 238, 238)), TEA: flat((148, 82, 8)), STRIPE: BLACK,
                MUZZLE: tone((148, 148, 148), (189, 189, 189), (205, 205, 205), (230, 230, 230))})
    if room:                           # (the room cameras' Rook: see figures())
        f = Fig()
        shadow(f, 58, 36)
        for sx in (-1, 1):             # (the trousers run to the floor: the boots are the dark patch under him)
            leg3(f, sx, 19, 62, TROUSER, hw=13, hd=14)
        f.prism('coat', 'y', ((0, 62, 0), (43, 25)), ((0, 178, 0), (47, 23)), NAVY, L_BODY, ('y-',), flag={'x+': MF_BACK, 'x-': MF_BACK})
        head = f.prism('head', 'y', ((0, 178, 2), (30, 24)), ((0, 232, 0), (26, 22)), WHITE, L_HEAD, ('y-',), paint={'z-': GREY},
                       flag={'z+': MF_BACK, 'y+': MF_BACK})
        for sx in (-1, 1):
            f.mark('stripe', head['z+'], (sx * 15 - 9, sx * 15 + 9, 193, 232), STRIPE, L_MARK, MF_GLOW)
            f.poly('ear', [(sx * 21 - 7, 233, -8), (sx * 21 + 7, 233, -8), (sx * 21 + 7, 247, -8), (sx * 21 - 7, 247, -8)], STRIPE, L_EAR,
                   MF_TWO, out=(0, 0, 1))
        snout(f, 0, 196, 25, 43, 12, 9, 8, 6, MUZZLE, nose=INK)
        limb3(f, 'arm r', (55, 177, 0), (56, 128, 2), (8, 10), (7, 9), NAVY, L_ARM, flag={0: MF_BACK, 1: MF_BACK, 2: MF_BACK})
        limb3(f, 'forearm', (57, 131, 9), (35, 140, 34), (7, 7), (6, 6), NAVY, L_HAND, front=(0, 1, 0))
        f.box('mug', 13, 30, 133, 154, 27, 42, TIN, L_PROP, ('y-', 'z-', 'x-', 'x+'), paint={'y+': TEA})
        limb3(f, 'arm l', (-55, 177, 0), (-54, 126, -14), (8, 10), (7, 9), NAVY, L_ARM, flag={0: MF_BACK, 1: MF_BACK, 2: MF_BACK})
        return f, pal
    f = Fig()
    shadow(f, 58, 36)
    for sx in (-1, 1):
        leg(f, sx, 19, 62, TROUSER, BOOT, hw=13, hd=14, ankle=16)
    coat = f.prism('coat', 'y', ((0, 62, 0), (43, 25)), ((0, 178, 0), (47, 23)), NAVY, L_BODY, ('y-', 'z-', 'z+'), flag=FAR)
    # its front in two: the hem by its middle (so that it covers the tops of his legs), the rest by its farthest point (so
    # that it stays under its buttons)
    f.poly('coat hem', [(-43, 62, 25), (43, 62, 25), (44.5, 104, 24.3), (-44.5, 104, 24.3)], NAVY, L_BODY, out=(0, 0, 1))
    f.poly('coat front', [(-44.5, 104, 24.3), (44.5, 104, 24.3), (47, 178, 23), (-47, 178, 23)], NAVY, L_BODY, MF_BACK, out=(0, 0, 1))
    for sx in (-1, 1):                 # (its back in two halves: the arm behind it then sorts against the half it lies on)
        f.poly('coat back', [(sx * 43, 62, -25), (0, 62, -25), (0, 178, -23), (sx * 47, 178, -23)], NAVY, L_BODY, out=(0, 0, -1))
        for y in (156, 122):
            f.mark('button', coat['z+'], (sx * 9 - 5, sx * 9 + 5, y - 5, y + 5), GOLD, L_BADGE, MF_GLOW)
        f.mark('tab', coat['y+'], (sx * 37 - 9, sx * 37 + 9, -9, 9), GOLD, L_BADGE, MF_GLOW)
    head = f.prism('head', 'y', ((0, 178, 2), (30, 24)), ((0, 232, 0), (26, 22)), WHITE, L_HEAD, ('y-',), paint={'z-': GREY},
                   flag={'z+': MF_BACK, 'y+': MF_BACK})
    for sx in (-1, 1):
        f.mark('eye', head['z+'], (sx * 15 - 4.5, sx * 15 + 4.5, 208, 216), IRIS, L_MARK, MF_GLOW, lift=2)
        f.mark('stripe', head['z+'], (sx * 15 - 9, sx * 15 + 9, 193, 232), STRIPE, L_MARK, MF_GLOW)
        f.mark('stripe', head['y+'], (sx * 15 - 8.5, sx * 15 + 8.5, -22, 22), STRIPE, L_CROWN, MF_GLOW)
        f.box('ear', sx * 21 - 7, sx * 21 + 7, 233, 247, -14, -3, STRIPE, L_EAR, ('y-', 'x-' if sx > 0 else 'x+'), paint={'y+': WHITE})
    f.prism('muzzle', 'z', ((0, 196, 25), (12, 9)), ((0, 195, 43), (8, 6)), MUZZLE, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    # the right arm brings a tin mug of tea to his chest: the elbow at his side, the forearm forward and in
    f.prism('arm r', 'y', ((56, 128, 2), (7, 9)), ((55, 177, 0), (8, 10)), NAVY, L_ARM, ('y-', 'x-'), flag=FAR)
    f.prism('forearm', 'z', ((57, 131, 9), (7, 7)), ((35, 140, 34), (6, 6)), NAVY, L_HAND, ('z-', 'z+', 'y-'))
    f.box('mug', 13, 30, 133, 154, 27, 42, TIN, L_PROP, ('y-', 'z-'), paint={'y+': TEA})
    # the left one is behind his back
    f.prism('arm l', 'y', ((-54, 126, -14), (7, 9)), ((-55, 177, 0), (8, 10)), NAVY, L_ARM, ('y-', 'x+'), flag=FAR)
    f.prism('forearm', 'x', ((-61, 124, -30), (7, 6)), ((-6, 120, -30), (6, 6)), NAVY, L_ARM, ('z+', 'y-'), paint={'x+': MUZZLE})
    return f, pal


def pip(room=False):
    """PIP, mechanic: a field mouse of 17, small and quick. Sandy brown, cream muzzle, big round ears pink inside, welding
    goggles pushed up on the forehead, an oil smudge on one cheek; orange overalls over a white tee, a tool belt too big for
    him. A big spanner over one shoulder, the other hand on the hip."""
    FUR, CREAM, EAR, TEE, OVERALL, BOOT, BELT, TOOL, LENS, GOGGLE, RIM = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15
    pal = dict(BASE)
    pal.update({FUR: tone((172, 115, 74), (205, 139, 90), (222, 156, 106), (230, 164, 115)),
                CREAM: tone((230, 190, 160), (255, 230, 205), (255, 238, 230), (255, 238, 230)),
                EAR: tone((213, 123, 123), (246, 172, 172), (255, 180, 180), (255, 197, 197)),
                TEE: tone((197, 197, 197), (246, 246, 246), (255, 255, 255), (255, 255, 255)),
                OVERALL: tone((172, 65, 0), (222, 100, 16), (238, 123, 24), (255, 156, 74)), BOOT: DARK,
                BELT: tone((74, 57, 32), (98, 74, 41), (123, 82, 49), (148, 106, 65)),
                TOOL: tone((106, 106, 106), (164, 164, 164), (189, 189, 189), (213, 213, 213)),
                LENS: flat((24, 49, 16)), GOGGLE: flat((82, 57, 32)), RIM: flat((205, 172, 57))})
    if room:
        f = Fig()
        shadow(f, 42, 27)
        for sx in (-1, 1):
            leg3(f, sx, 14, 86, OVERALL, hw=11, hd=12)
        f.prism('overalls', 'y', ((0, 86, 0), (27, 16)), ((0, 166, 0), (29, 15)), OVERALL, L_BODY, ('y-',), paint={'y+': TEE},
                flag={'x+': MF_BACK, 'x-': MF_BACK})
        limb3(f, 'arm', (36, 165, 0), (40, 124, -2), (6, 8), (6, 7), TEE, L_ARM)
        f.hull('forearm', roof(40, 130, 4, 6, 6), [(40, 152, 30)], FUR, L_HAND)
        f.poly('spanner', [(36, 150, 30), (44, 150, 30), (61, 216, -18), (43, 216, -18)], TOOL, L_PROP, MF_TWO)
        chain3(f, 'arm', [(-36, 165, 0, 7, 8), (-50, 126, -2, 6, 7), (-33, 100, 6, 6, 7)], (TEE, FUR), L_ARM)
        head = f.prism('head', 'y', ((0, 166, 2), (28, 24)), ((0, 232, 2), (32, 25)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK})
        for sx in (-1, 1):             # (the welding goggles pushed up: brass rims round dark green glass)
            f.mark('glass', head['z+'], (sx * 14 - 5.5, sx * 14 + 5.5, 214.5, 225.5), LENS, L_MARK, MF_GLOW, lift=3)
            f.mark('rim', head['z+'], (sx * 14 - 9.5, sx * 14 + 9.5, 211, 229), RIM, L_MARK, MF_GLOW, lift=2)
        snout(f, 0, 183, 27, 40, 11, 8, 6, 5, CREAM)
        for sx in (-1, 1):             # (big round ears, pink inside)
            cx, cy = sx * 31, 252
            ring = [(cx + 17 * math.cos(a * math.pi / 3), cy + 16 * math.sin(a * math.pi / 3)) for a in range(6)]
            f.poly('ear', [(x, y, -2) for x, y in ring], FUR, L_EAR, MF_TWO, out=(0, 0, 1))
            f.poly('ear pink', [(cx - 8, cy - 9, 0), (cx + 8, cy - 9, 0), (cx + 8, cy + 7, 0), (cx - 8, cy + 7, 0)], EAR, L_MARK, out=(0, 0, 1))
        return f, pal
    f = Fig()
    shadow(f, 42, 27)
    for sx in (-1, 1):
        leg(f, sx, 14, 86, OVERALL, BOOT, hw=11, hd=12)
    body = f.prism('overalls', 'y', ((0, 86, 0), (27, 16)), ((0, 166, 0), (29, 15)), OVERALL, L_BODY, ('y-',), paint={'y+': TEE},
                   flag={'z+': MF_BACK, 'x+': MF_BACK, 'x-': MF_BACK})
    for sx in (-1, 1):                 # (the tee beside the overalls' bib)
        f.mark('tee', body['z+'], [(sx * 15, 165), (sx * 27.5, 165), (sx * 27, 146), (sx * 15, 146)], TEE, L_BADGE)
    with f.turned((0, 90, 0), rz=-7):
        f.box('belt', -30, 30, 84, 96, -18, 18, BELT, L_BADGE, ('y-', 'y+'))
    # the right arm: a big spanner over his shoulder
    f.prism('arm', 'y', ((40, 124, -2), (6, 7)), ((36, 165, 0), (6, 8)), TEE, L_ARM, ('y-', 'x-'))
    f.prism('forearm', 'z', ((40, 130, 5), (6, 6)), ((40, 152, 27), (6, 6)), FUR, L_HAND, ('z-', 'x-'))
    f.prism('spanner', 'y', ((40, 155, 28), (4, 4)), ((52, 216, -18), (9, 5)), TOOL, L_PROP, ('y-',))
    # the left hand on his hip
    f.prism('arm', 'y', ((-50, 126, -2), (6, 7)), ((-36, 165, 0), (6, 8)), TEE, L_ARM, ('y-', 'x+'))
    f.prism('forearm', 'y', ((-33, 100, 6), (6, 7)), ((-50, 126, -2), (6, 7)), FUR, L_ARM, ('y-', 'y+', 'x+'))
    head = f.prism('head', 'y', ((0, 166, 2), (28, 24)), ((0, 232, 2), (32, 25)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK})
    for sx in (-1, 1):                 # (the welding goggles pushed up: brass rims, dark green glass, a leather strap)
        f.mark('glass', head['z+'], (sx * 14 - 5.5, sx * 14 + 5.5, 214.5, 225.5), LENS, L_MARK, MF_GLOW, lift=3)
        f.mark('rim', head['z+'], (sx * 14 - 9.5, sx * 14 + 9.5, 211, 229), RIM, L_MARK, MF_GLOW, lift=2)
    f.mark('strap', head['z+'], (-31, 31, 215, 225), GOGGLE, L_MARK, MF_GLOW)
    eyes(f, head['z+'], 15, 193, 206, 11)
    f.mark('smudge', head['z+'], (-26, -17, 177, 186), GOGGLE, L_MARK)
    f.prism('muzzle', 'z', ((0, 183, 27), (11, 8)), ((0, 184, 40), (6, 5)), CREAM, L_SNOUT, ('z-', 'y-'), paint={'z+': EAR})
    for sx in (-1, 1):                 # (big round ears, pink inside: flat discs that stand on the head)
        cx, cy = sx * 31, 252
        ring = [(cx + 17 * math.cos(a * math.pi / 3), cy + 16 * math.sin(a * math.pi / 3)) for a in range(6)]
        f.poly('ear', [(x, y, -2) for x, y in ring], FUR, L_EAR, MF_TWO, out=(0, 0, 1))
        f.poly('ear pink', [(cx + (x - cx) * 0.62, cy + (y - cy) * 0.62 - 1, 0) for x, y in ring], EAR, L_MARK, out=(0, 0, 1))
    f.prism('tail', 'z', ((-26, 70, -50), (3, 3)), ((0, 90, -15), (4, 4)), EAR, L_TAIL, ('z+', 'z-', 'y-', 'x-'))
    return f, pal


def nova(room=False):
    """NOVA, navigator: a barn owl of about 45, slim and upright. A heart-shaped white face with a golden-brown rim, large
    dark eyes behind thin brass glasses, a small beak, a round tawny head flecked with grey; a long deep-blue coat with a
    star pin, a cream scarf; her wings are her sleeves. A rolled chart under the left arm, the right hand at her glasses."""
    TAWNY, FACE, RIM, COAT, SCARF, SHOE, GOLD, PAPER, BEAK, FLECK = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14
    pal = dict(BASE)
    pal.update({TAWNY: tone((148, 82, 8), (189, 139, 41), (205, 172, 57), (222, 197, 82)), FACE: WHITE_FUR,
                RIM: tone((131, 57, 0), (148, 82, 8), (172, 106, 24), (189, 139, 41)),
                COAT: tone((0, 41, 139), (0, 49, 172), (0, 57, 197), (41, 90, 222)),
                SCARF: tone((205, 180, 156), (255, 238, 230), (255, 255, 222), (255, 255, 255)), SHOE: DARK, GOLD: BRASS,
                PAPER: tone((189, 189, 189), (230, 230, 230), (246, 246, 246), (255, 255, 255)),
                BEAK: tone((205, 139, 90), (230, 164, 115), (238, 172, 123), (255, 205, 172)),
                FLECK: tone((106, 106, 106), (139, 139, 139), (156, 156, 156), (180, 180, 180))})
    if room:
        f = Fig()
        shadow(f, 42, 30)
        for sx in (-1, 1):
            f.hull('shoe', tri(sx * 11, 0, 6, 9, 14), tri(sx * 11, 22, 2, 8, 9), SHOE, L_SHOE)
        f.prism('skirt', 'y', ((0, 22, 0), (31, 22)), ((0, 112, 0), (22, 14)), COAT, L_HIP, ('y-', 'y+'))
        f.prism('coat', 'y', ((0, 112, 0), (22, 14)), ((0, 174, 0), (27, 14)), COAT, L_BODY, ('y-',))
        f.poly('scarf', [(-19, 174, 16), (19, 174, 16), (19, 184, 16), (-19, 184, 16)], SCARF, L_NECK, out=(0, 0, 1))
        limb3(f, 'arm', (-33, 173, 0), (-40, 96, 4), (6, 8), (6, 9), COAT, L_ARM)
        f.hull('chart', roof(-28, 124, -24, 6, 6), [(-28, 122, 38)], PAPER, L_BADGE, skip=(2,))
        limb3(f, 'arm', (33, 173, 0), (37, 134, 6), (6, 8), (6, 7), COAT, L_ARM)
        limb3(f, 'forearm', (36, 134, 19), (32, 206, 22), (5, 6), (5, 5), COAT, L_HAND)
        head = f.prism('head', 'y', ((0, 184, 2), (23, 23)), ((0, 214, 2), (29, 23)), TAWNY, L_HEAD, ('y-', 'y+'), paint={'z+': RIM},
                       flag={'z+': MF_BACK})
        f.prism('crown', 'y', ((0, 214, 2), (29, 23)), ((0, 232, 1), (21, 17)), TAWNY, L_HEAD, ('y-',), paint={'z+': RIM})
        eyes(f, head['z+'], 11, 196, 208, 11, lift=3)
        f.mark('face', head['z+'], [(-24, 213), (-27, 201), (-12, 186.5), (12, 186.5), (27, 201), (24, 213)], FACE, L_MARK, MF_GLOW)
        return f, pal
    f = Fig()
    shadow(f, 42, 30)
    for sx in (-1, 1):
        f.prism('shoe', 'y', ((sx * 11, 0, 8), (9, 16)), ((sx * 11, 22, 2), (8, 9)), SHOE, L_SHOE, ('y+', 'y-', 'x-' if sx > 0 else 'x+'))
    f.prism('skirt', 'y', ((0, 22, 0), (31, 22)), ((0, 112, 0), (22, 14)), COAT, L_HIP, ('y-', 'y+'))
    body = f.prism('coat', 'y', ((0, 112, 0), (22, 14)), ((0, 174, 0), (27, 14)), COAT, L_BODY, ('y-',), flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.mark('pin', body['z+'], (-19, -9, 149, 159), GOLD, L_BADGE, MF_GLOW)
    f.mark('scarf end', body['z+'], (4, 15, 136, 173.5), SCARF, L_BADGE)
    f.mark('scarf end', body['z-'], (-15, -4, 130, 173.5), SCARF, L_BADGE)
    f.box('scarf', -19, 19, 174, 184, -16, 16, SCARF, L_NECK, ('y-', 'y+'))
    # the left arm (her wings are her sleeves) and the rolled chart under it
    f.prism('arm', 'y', ((-40, 112, 4), (6, 9)), ((-33, 173, 0), (6, 8)), COAT, L_ARM, ('y-', 'x+'))
    f.prism('wing tip', 'y', ((-41, 92, 5), (3, 5)), ((-40, 112, 4), (6, 9)), TAWNY, L_ARM, ('y-', 'y+', 'x+'))
    f.prism('chart', 'z', ((-28, 121, -24), (5, 5)), ((-28, 127, 38), (5, 5)), PAPER, L_BADGE, ('x+', 'y-'))
    # the right hand at her glasses
    f.prism('arm', 'y', ((37, 134, 6), (6, 7)), ((33, 173, 0), (6, 8)), COAT, L_ARM, ('y-', 'x-'))
    f.prism('forearm', 'y', ((36, 134, 19), (5, 6)), ((33, 196, 22), (5, 5)), COAT, L_HAND, ('y-', 'y+'))
    f.prism('wing tip', 'y', ((33, 196, 22), (5, 5)), ((31, 212, 23), (3, 4)), TAWNY, L_HAND, ('y-', 'y+'))
    head = f.prism('head', 'y', ((0, 184, 2), (23, 23)), ((0, 214, 2), (29, 23)), TAWNY, L_HEAD, ('y-', 'y+'), paint={'z+': RIM},
                   flag={'z+': MF_BACK, 'z-': MF_BACK})
    crown = f.prism('crown', 'y', ((0, 214, 2), (29, 23)), ((0, 232, 1), (21, 17)), TAWNY, L_HEAD, ('y-',), paint={'z+': RIM}, flag={'y+': MF_BACK})
    eyes(f, head['z+'], 11, 196, 208, 11, lift=3)
    f.mark('glasses', head['z+'], (-26, 26, 200, 204), GOLD, L_MARK, MF_GLOW, lift=2)
    f.mark('notch', head['z+'], [(-6, 213.5), (6, 213.5), (0, 207)], RIM, L_MARK, lift=2)
    f.mark('face', head['z+'], [(-24, 213), (-27, 201), (-12, 186.5), (12, 186.5), (27, 201), (24, 213)], FACE, L_MARK, MF_GLOW)
    for x, z in ((-8, -6), (9, 6)):
        f.mark('fleck', crown['y+'], (x - 5, x + 5, z - 5, z + 5), FLECK, L_CROWN)
    f.prism('beak', 'z', ((0, 191, 26), (4, 6)), ((0, 187, 35), (2, 2)), BEAK, L_SNOUT, ('z-', 'y-', 'z+'))
    return f, pal


def dusty(room=False):
    """DUSTY, driver: a coyote of about 35, lanky and tall. Sandy tan, cream muzzle and throat, big pointed ears (one
    notched), a sticking plaster across the muzzle, goggles on the forehead; a worn brown leather racing jacket with a
    yellow number 7 on the back, a red bandana, faded blue jeans, a bushy tail with a dark tip. A slouch: hands in the
    jacket's pockets, weight on one leg."""
    FUR, CREAM, JACKET, JEANS, BOOT, RED, YELLOW, LENS, TIP, GOGGLE = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14
    pal = dict(BASE)
    pal.update({FUR: tone((131, 106, 74), (172, 148, 115), (189, 164, 139), (205, 180, 156)),
                CREAM: tone((205, 180, 156), (255, 238, 230), (255, 238, 230), (255, 255, 255)),
                JACKET: tone((74, 57, 32), (106, 82, 49), (131, 98, 57), (156, 106, 65)),
                JEANS: tone((74, 115, 222), (98, 131, 230), (131, 156, 230), (156, 180, 238)),
                BOOT: tone((41, 32, 16), (65, 49, 24), (82, 57, 32), (106, 82, 49)),
                RED: tone((172, 0, 0), (213, 0, 0), (230, 0, 0), (255, 41, 41)), YELLOW: flat((255, 238, 90)), LENS: flat((156, 180, 238)),
                TIP: tone((41, 32, 16), (65, 49, 24), (82, 57, 32), (98, 74, 49)), GOGGLE: flat((49, 49, 49))})
    if room:
        f = Fig()
        shadow(f, 44, 30, x=-2, z=3)
        leg3(f, 1, 13, 102, JEANS, top=(4, 2))
        leg3(f, -1, 13, 102, JEANS, foot=(-10, 10), top=(4, 2))
        body = f.prism('jacket', 'y', ((4, 102, 2), (25, 15)), ((0, 180, -5), (31, 15)), JACKET, L_BODY, ('y-',), flag={'z+': MF_BACK})
        f.mark('bandana', body['z+'], [(-17, 187), (17, 187), (17, 181), (0, 163), (-17, 181)], RED, L_BADGE)
        for sx in (-1, 1):             # (the hands are in the jacket's pockets)
            limb3(f, 'arm', (sx * 36, 179, -5), (sx * 35 + 4, 112, 9), (6, 8), (6, 7), JACKET, L_ARM)
        head = f.prism('head', 'y', ((0, 180, 3), (22, 21)), ((0, 233, 3), (23, 22)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK})
        for sx in (-1, 1):
            f.mark('lens', head['z+'], (sx * 10 - 7, sx * 10 + 7, 222, 230), LENS, L_MARK, MF_GLOW, lift=2)
        f.mark('goggles', head['z+'], (-22, 22, 220, 232), GOGGLE, L_MARK, MF_GLOW)
        f.mark('cheeks', head['z+'], [(-22, 187.5), (22, 187.5), (22, 199), (10, 205), (-10, 205), (-22, 199)], CREAM, L_MARK)
        snout(f, 0, 197, 25, 49, 10, 8, 6, 5, CREAM, nose=INK)
        ear2(f, -13, 233, 1, 9, None, CREAM, FUR, turn=20, shape=[(-9, 0), (9, 0), (6, 23), (-6, 23)])      # (the notched one)
        ear2(f, 13, 233, 1, 9, (16, 276, 1), CREAM, FUR, turn=20)
        f.hull('tail tip', roof(8, 72, -50, 12, 12), [(11, 58, -74)], TIP, L_TAIL, skip=(2,))
        f.hull('tail', roof(4, 92, -10, 7, 8), roof(8, 72, -50, 12, 12), FUR, L_TAIL, skip=(2,))
        return f, pal
    f = Fig()
    shadow(f, 44, 30, x=-2, z=3)
    leg(f, 1, 13, 102, JEANS, BOOT, top=(4, 2))
    leg(f, -1, 13, 102, JEANS, BOOT, foot=(-10, 10), top=(4, 2), inner=True)
    body = f.prism('jacket', 'y', ((4, 102, 2), (25, 15)), ((0, 180, -5), (31, 15)), JACKET, L_BODY, ('y-',), flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.mark('seven', body['z-'], (-8, 8, 157, 162), INK, L_BADGE, MF_GLOW, lift=2)
    f.mark('seven', body['z-'], [(3, 158), (8, 158), (0, 138), (-5, 138)], INK, L_BADGE, MF_GLOW, lift=2)
    f.mark('patch', body['z-'], (-14, 14, 134, 166), YELLOW, L_BADGE, MF_GLOW)
    f.mark('patch', body['z+'], (-21, -10, 148, 159), YELLOW, L_BADGE, MF_GLOW)
    f.mark('knot', body['z+'], [(-10, 179.5), (10, 179.5), (0, 163)], RED, L_BADGE)
    f.box('bandana', -17, 17, 180, 187, -21, 12, RED, L_NECK, ('y-', 'y+'))
    for sx in (-1, 1):                 # (the hands are in the jacket's pockets)
        f.prism('arm', 'y', ((sx * 35 + 4, 112, 9), (6, 7)), ((sx * 36, 179, -5), (6, 8)), JACKET, L_ARM, ('y-', 'x-' if sx > 0 else 'x+'))
    head = f.prism('head', 'y', ((0, 187, 3), (22, 21)), ((0, 233, 3), (23, 22)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK})
    for sx in (-1, 1):
        f.mark('lens', head['z+'], (sx * 10 - 7, sx * 10 + 7, 222, 230), LENS, L_MARK, MF_GLOW, lift=2)
    f.mark('goggles', head['z+'], (-22, 22, 220, 232), GOGGLE, L_MARK, MF_GLOW)
    eyes(f, head['z+'], 12, 208, 216, 9)
    f.mark('cheeks', head['z+'], [(-22, 187.5), (22, 187.5), (22, 199), (10, 205), (-10, 205), (-22, 199)], CREAM, L_MARK)
    muzzle = f.prism('muzzle', 'z', ((0, 197, 25), (10, 8)), ((0, 195, 49), (6, 5)), CREAM, L_SNOUT, ('z-', 'y-'), paint={'z+': INK},
                     flag={'y+': MF_BACK})
    f.mark('plaster', muzzle['y+'], (-7.5, 7.5, 31, 38), LENS, L_TOP, MF_GLOW)
    f.prism('ear', 'y', ((-13, 233, 1), (9, 5)), ((-15, 256, 0), (6, 3)), FUR, L_EAR, ('y-',), paint={'z+': CREAM})      # (the notched one)
    f.prism('ear', 'y', ((13, 233, 1), (9, 5)), ((16, 276, 0), (2, 2)), FUR, L_EAR, ('y-', 'y+'), paint={'z+': CREAM})
    f.prism('tail tip', 'z', ((11, 58, -74), (4, 4)), ((8, 72, -50), (12, 12)), TIP, L_TAIL, ('z+', 'y-'))
    f.prism('tail', 'z', ((8, 72, -50), (12, 12)), ((4, 92, -10), (7, 8)), FUR, L_TAIL, ('z+', 'z-', 'y-'))
    return f, pal


def quill(room=False):
    """QUILL, archivist: a hedgehog of about 65, short and round. A cream face with a pointed snout and half-moon spectacles
    low on it, in a mantle of brown-grey spines that stands up in a spiky crest and runs down his back; a dark green
    waistcoat over a cream shirt, a burgundy bow tie, a watch chain. The station's ledger, a thick brown book, clasped to
    his chest with both arms."""
    FACE, SPINE, FIN, VEST, SHIRT, TROUSER, SHOE, TIE, GOLD, BOOK, PAGES = 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 15
    pal = dict(BASE)
    pal.update({FACE: tone((205, 180, 156), (255, 230, 205), (255, 238, 230), (255, 238, 230)),
                SPINE: tone((98, 74, 57), (131, 106, 90), (148, 123, 106), (180, 156, 131)),
                FIN: tone((98, 74, 57), (131, 106, 90), (156, 131, 106), (180, 156, 131)),
                VEST: tone((24, 49, 16), (41, 82, 32), (57, 115, 49), (65, 131, 57)),
                SHIRT: tone((205, 180, 156), (255, 255, 222), (255, 255, 222), (255, 255, 255)),
                TROUSER: tone((65, 65, 65), (90, 90, 90), (106, 106, 106), (131, 131, 131)), SHOE: BLACK, TIE: flat((139, 32, 32)),
                GOLD: flat((222, 197, 82)), BOOK: tone((98, 74, 41), (123, 82, 49), (139, 98, 57), (172, 123, 74)), PAGES: flat((255, 255, 222))})
    if room:
        f = Fig()
        shadow(f, 54, 42, z=-6)
        for sx in (-1, 1):
            leg3(f, sx, 15, 64, TROUSER, hw=11, hd=12)
        f.prism('belly', 'y', ((0, 64, 2), (34, 26)), ((0, 112, 4), (42, 32)), VEST, L_HIP, ('y-', 'y+'))
        f.prism('waistcoat', 'y', ((0, 112, 4), (42, 32)), ((0, 166, 0), (30, 22)), VEST, L_BODY, ('y-',), paint={'z-': SPINE})   # (his spines run down his back)
        f.box('ledger', -20, 20, 110, 152, 36, 46, BOOK, L_BADGE, ('y-', 'z-', 'x-', 'x+'), paint={'y+': PAGES})     # (its front, its pages on top)
        for sx in (-1, 1):             # (both arms round the ledger)
            limb3(f, 'arm', (sx * 37, 165, 0), (sx * 45, 124, 37), (7, 8), (6, 8), SHIRT, L_ARM)
            f.poly('forearm', [(sx * 51, 121, 56), (sx * 6, 133, 56), (sx * 6, 143, 56), (sx * 51, 131, 56)], SHIRT, L_HAND, out=(0, 0, 1))
        head = f.prism('head', 'y', ((0, 166, 0), (26, 24)), ((0, 224, -2), (22, 22)), SPINE, L_HEAD, ('y-',), paint={'z+': FACE},
                       flag={'z+': MF_BACK})
        f.mark('fringe', head['z+'], [(-22.5, 223.5), (22.5, 223.5), (23, 213), (0, 207), (-23, 213)], SPINE, L_MARK)
        eyes(f, head['z+'], 11, 194, 202, 8)
        f.mark('spectacles', head['z+'], (-18, 18, 186, 191), GOLD, L_MARK, MF_GLOW)
        snout(f, 0, 178, 23, 46, 10, 9, 3, 3, FACE)
        for x0, y0, x1, y1, xt, yt in ((-7, 224, 7, 224, 0, 251), (-21, 224, -10, 224, -27, 246), (10, 224, 21, 224, 27, 246)):
            f.poly('spike', [(x0, y0, -4), (xt, yt, -4), (x1, y1, -4)], FIN, L_EAR, MF_TWO)       # (the crest)
        return f, pal
    f = Fig()
    shadow(f, 54, 42, z=-6)
    for sx in (-1, 1):
        leg(f, sx, 15, 64, TROUSER, SHOE, hw=11, hd=12, ankle=12, toe=5)
    belly = f.prism('belly', 'y', ((0, 64, 2), (34, 26)), ((0, 112, 4), (42, 32)), VEST, L_HIP, ('y-', 'y+'), flag={'z+': MF_BACK})
    body = f.prism('waistcoat', 'y', ((0, 112, 4), (42, 32)), ((0, 166, 0), (30, 22)), VEST, L_BODY, ('y-',),
                   flag={'z+': MF_BACK, 'z-': MF_BACK, 'y+': MF_BACK})
    f.box('ledger', -20, 20, 110, 152, 36, 46, BOOK, L_BADGE, ('y-', 'z-'), paint={'y+': PAGES})     # (before the marks it hides)
    f.mark('chain', belly['z+'], [(-24, 105), (-24, 98), (10, 88), (10, 95)], GOLD, L_BADGE, MF_GLOW)
    f.mark('bow tie', body['z+'], (-10, 10, 154, 165), TIE, L_BADGE, MF_GLOW, lift=2)
    f.mark('shirt', body['z+'], [(-14, 165.5), (14, 165.5), (6, 146), (-6, 146)], SHIRT, L_BADGE)
    f.mark('spines', body['z-'], [(-26, 165.5), (26, 165.5), (32, 130), (0, 112), (-32, 130)], SPINE, L_BADGE)   # (they run down his back)
    for sx in (-1, 1):                 # (both arms round the ledger)
        inner = 'x-' if sx > 0 else 'x+'
        f.prism('arm', 'y', ((sx * 45, 124, 37), (6, 8)), ((sx * 37, 165, 0), (7, 8)), SHIRT, L_ARM, ('y-', inner), flag=FAR)
        f.prism('forearm', 'x', ((sx * 51, 126, 51), (6, 5)), ((sx * 6, 138, 51), (5, 5)), SHIRT, L_HAND, ('y-', 'z-', inner))
    # the head: a cream face in a big round mass of spines (the sides, the top and the back of the head), a pointed snout
    head = f.prism('head', 'y', ((0, 166, 0), (26, 24)), ((0, 224, -2), (22, 22)), SPINE, L_HEAD, ('y-',), paint={'z+': FACE},
                   flag={'z+': MF_BACK})
    f.mark('fringe', head['z+'], [(-22.5, 223.5), (22.5, 223.5), (23, 213), (0, 207), (-23, 213)], SPINE, L_MARK)
    for sx in (-1, 1):
        f.mark('brow', head['z+'], [(sx * 4, 208), (sx * 17, 211), (sx * 18, 206), (sx * 5, 203.5)], PAGES, L_MARK, MF_GLOW, lift=2)
    eyes(f, head['z+'], 11, 194, 202, 7)
    f.mark('spectacles', head['z+'], (-18, 18, 186, 191), GOLD, L_MARK, MF_GLOW)
    f.prism('snout', 'z', ((0, 178, 23), (10, 9)), ((0, 176, 46), (3, 3)), FACE, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    # spikes: a ring round the head as seen from in front or behind, a crest along the top and down the back as seen from
    # the side (flat, two-sided; each stands on the head's or the back's surface, so that no part of one is inside them)
    for x0, y0, x1, y1, xt, yt in ((-7, 224, 7, 224, 0, 251), (-21, 224, -10, 224, -27, 246), (10, 224, 21, 224, 27, 246),
                                   (-23.9, 196, -22.6, 214, -47, 213), (22.6, 214, 23.9, 196, 47, 213)):
        f.poly('spike', [(x0, y0, -4), (xt, yt, -4), (x1, y1, -4)], FIN, L_EAR, MF_TWO)
    for y0, z0, yt, zt, y1, z1 in ((224, -10, 245, -31, 224, -22), (218, -24, 222, -47, 198, -24), (192, -24, 188, -49, 170, -24),
                                   (160, -22.7, 152, -48, 134, -25.6)):
        f.poly('crest', [(0, y0, z0), (0, yt, zt), (0, y1, z1)], FIN, L_TAIL, MF_TWO)
    return f, pal


def juno(room=False):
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
    if room:
        f = Fig()
        shadow(f, 40, 26)
        for sx in (-1, 1):
            leg3(f, sx, 14, 100, SLACKS)
        f.prism('jumper', 'y', ((0, 100, 0), (26, 15)), ((0, 176, 0), (30, 15)), JUMPER, L_BODY, ('y-',))
        chain3(f, 'arm', [(-37, 175, 0, 7, 8), (-38, 136, 0, 6, 7), (-39, 100, 3, 5, 6)], (JUMPER, FUR), L_ARM)
        limb3(f, 'arm', (30, 167, 0), (58, 156, 2), (8, 7), (7, 7), JUMPER, L_ARM, front=(0, 1, 0))
        limb3(f, 'forearm', (53, 160, 2), (37, 205, 5), (5, 7), (5, 6), FUR, L_HAND)
        head = f.prism('head', 'y', ((0, 176, 2), (24, 21)), ((0, 226, 2), (25, 22)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK, 'y+': MF_BACK,
                                                                                                                'x+': MF_BACK})
        eyes(f, head['z+'], 11, 202, 213, 10)
        f.mark('cheeks', head['z+'], [(-24, 176.5), (24, 176.5), (24, 193), (10, 200), (-10, 200), (-24, 193)], CREAM, L_MARK)
        snout(f, 0, 188, 24, 37, 10, 8, 6, 5, CREAM)
        f.mark('headband', head['y+'], (-25, 25, 3, 11), SET, L_CROWN, MF_GLOW)
        f.mark('earpiece', head['x+'], (194, 212, -5, 9), SET, L_EAR, MF_GLOW, lift=4)     # (the headset's earpiece, on her right: y, then z)
        for x0, x1, top, tx, tip in ((-12, -14, 282, -15, 306), (12, 15, 274, 31, 288)):     # (the right one bent at the tip)
            sx = 1 if x0 > 0 else -1
            f.poly('ear', [(x0 - 9, 226, -4), (x0 + 9, 226, -4), (x1 + 9, top, -7), (x1 - 9, top, -7)], FUR, L_EAR, MF_TWO)
            f.poly('ear tip', [(x1 - 9, top, -7), (x1 + 9, top, -7), (tx + 3 * sx, tip, -7), (tx - 3 * sx, tip, -7)] if x0 > 0 else
                   [(x1 - 9, top, -7), (x1 + 9, top, -7), (tx + 4, tip, -8), (tx - 4, tip, -8)], TIP, L_EAR, MF_TWO)
        return f, pal
    f = Fig()
    shadow(f, 40, 26)
    for sx in (-1, 1):
        leg(f, sx, 14, 100, SLACKS, SHOE)
    f.prism('jumper', 'y', ((0, 100, 0), (26, 15)), ((0, 176, 0), (30, 15)), JUMPER, L_BODY, ('y-',))
    # the left arm hangs, its sleeve rolled to the elbow
    f.prism('arm', 'y', ((-38, 136, 0), (6, 7)), ((-37, 175, 0), (7, 8)), JUMPER, L_ARM, ('y-', 'x+'))
    f.prism('forearm', 'y', ((-39, 100, 3), (5, 6)), ((-38, 136, 0), (6, 7)), FUR, L_ARM, ('y-', 'y+', 'x+'))
    # the right hand at the headset's earpiece: the elbow out, the forearm up
    f.prism('arm', 'x', ((30, 167, 0), (7, 8)), ((58, 156, 2), (7, 7)), JUMPER, L_ARM, ('x-', 'y-'))
    f.prism('forearm', 'y', ((53, 166, 2), (5, 7)), ((37, 205, 5), (5, 6)), FUR, L_HAND, ('y-',))
    head = f.prism('head', 'y', ((0, 176, 2), (24, 21)), ((0, 226, 2), (25, 22)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK, 'y+': MF_BACK})
    eyes(f, head['z+'], 11, 202, 213, 10)
    f.mark('cheeks', head['z+'], [(-24, 176.5), (24, 176.5), (24, 193), (10, 200), (-10, 200), (-24, 193)], CREAM, L_MARK)
    f.prism('muzzle', 'z', ((0, 188, 24), (10, 8)), ((0, 188, 37), (6, 5)), CREAM, L_SNOUT, ('z-', 'y-'), paint={'z+': TIP})
    f.mark('headband', head['y+'], (-25, 25, 3, 11), SET, L_CROWN, MF_GLOW)
    f.box('earpiece', 25, 32, 194, 212, -5, 9, SET, L_EAR, ('y-', 'x-', 'z-'))
    f.prism('ear tip', 'y', ((-14, 282, -7), (9, 4)), ((-15, 306, -8), (4, 3)), TIP, L_EAR, ('y-', 'y+'))
    ear = f.prism('ear', 'y', ((-12, 226, -4), (9, 4)), ((-14, 282, -7), (9, 4)), FUR, L_EAR, ('y-', 'y+'), flag={'z+': MF_BACK})
    f.mark('ear pink', ear['z+'], [(-16, 230), (-8, 230), (-9.5, 278), (-15.5, 278)], INNER, L_MARK)
    f.prism('ear tip', 'y', ((15, 274, -7), (9, 4)), ((31, 288, -6), (3, 3)), TIP, L_EAR, ('y-', 'y+'))             # (the bent one)
    ear = f.prism('ear', 'y', ((12, 226, -4), (9, 4)), ((15, 274, -7), (9, 4)), FUR, L_EAR, ('y-', 'y+'), flag={'z+': MF_BACK})
    f.mark('ear pink', ear['z+'], [(8, 230), (16, 230), (16.5, 270), (11.5, 270)], INNER, L_MARK)
    f.box('tail', -8, 8, 86, 100, -25, -11, CREAM, L_TAIL, ('y-', 'z+', 'x+', 'x-'))
    return f, pal


def kestrel(room=False):
    """KESTREL, pilot: a kestrel of about 28, slim, compact and very upright. A slate crown and nape, a cream face with the
    falcon's dark stripe under each eye, a hooked beak yellow at the base; a black flight suit with rust-orange shoulder
    panels and a high collar, and on the chest a darker square where a patch was taken off; a long grey tail with a dark
    end. Her helmet under one arm, the other hand on the hip, chin up."""
    SLATE, FACE, SUIT, RUST, BOOT, HELMET, BEAK, VISOR, RING = 3, 4, 5, 6, 7, 8, 9, 10, 12
    pal = dict(BASE)
    pal.update({SLATE: tone((82, 82, 82), (115, 115, 115), (139, 139, 139), (189, 197, 246)), FACE: CREAM_FUR,
                SUIT: tone((32, 32, 32), (57, 57, 57), (74, 74, 74), (98, 98, 98)),
                RUST: tone((148, 49, 0), (180, 74, 0), (197, 82, 0), (213, 106, 8)), BOOT: BLACK,
                HELMET: tone((180, 180, 180), (222, 222, 222), (238, 238, 238), (255, 255, 255)),
                BEAK: tone((205, 172, 57), (255, 238, 90), (255, 238, 90), (255, 255, 131)), VISOR: flat((0, 24, 74)),
                RING: flat((255, 238, 90))})
    if room:
        f = Fig()
        shadow(f, 42, 27, x=-6)
        for sx in (-1, 1):
            leg3(f, sx, 13, 98, SUIT)
        body = f.prism('suit', 'y', ((0, 98, 0), (24, 14)), ((0, 176, 0), (29, 14)), SUIT, L_BODY, ('y-',), paint={'y+': RUST},
                       flag={'z+': MF_BACK})
        f.mark('panel', body['z+'], [(-27.5, 158), (27.5, 158), (28.5, 175.5), (-28.5, 175.5)], RUST, L_BADGE)
        limb3(f, 'arm', (-35, 175, 0), (-46, 136, 4), (6, 8), (6, 7), SUIT, L_ARM, paint={0: SUIT})
        helmet = f.box('helmet', -61, -31, 104, 134, -10, 22, HELMET, L_TAIL, ('y-', 'x+'), flag={'z+': MF_BACK})
        f.mark('visor', helmet['z+'], (-57, -35, 112, 126), VISOR, L_BADGE, MF_GLOW)
        chain3(f, 'arm', [(35, 175, 0, 7, 8), (50, 136, -3, 6, 7), (32, 106, 5, 6, 7)], (SUIT, SUIT), L_ARM)
        head = f.prism('head', 'y', ((0, 176, 3), (21, 20)), ((0, 230, -1), (21, 20)), SLATE, L_HEAD, ('y-',), flag={'z+': MF_BACK})
        f.mark('face', head['z+'], [(-20.5, 186.5), (20.5, 186.5), (20.5, 203), (11, 207), (-11, 207), (-20.5, 203)], FACE, L_MARK)
        for sx in (-1, 1):
            f.mark('stripe', head['z+'], [(sx * 6, 214), (sx * 15, 214), (sx * 13, 191), (sx * 9, 191)], INK, L_MARK, MF_GLOW, lift=2)
        snout(f, 0, 200, 23, 40, 7, 7, 3, 3, BEAK, nose=INK)
        return f, pal
    f = Fig()
    shadow(f, 42, 27, x=-6)
    for sx in (-1, 1):
        leg(f, sx, 13, 98, SUIT, BOOT, ankle=20, toe=5)
    body = f.prism('suit', 'y', ((0, 98, 0), (24, 14)), ((0, 176, 0), (29, 14)), SUIT, L_BODY, ('y-',), paint={'y+': RUST},
                   flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.mark('patch', body['z+'], (-19, -8, 140, 151), INK, L_BADGE, MF_GLOW)
    for side in ('z+', 'z-'):
        f.mark('panel', body[side], [(-27.5, 158), (27.5, 158), (28.5, 175.5), (-28.5, 175.5)], RUST, L_BADGE)
    f.box('collar', -14, 14, 176, 186, -12, 12, SUIT, L_NECK, ('y-', 'y+'))
    # the left arm, her helmet under it
    arm = f.prism('arm', 'y', ((-46, 136, 4), (6, 7)), ((-35, 175, 0), (6, 8)), SUIT, L_ARM, ('y-', 'x+'), paint={'y+': RUST}, flag={'x-': MF_BACK})
    f.mark('panel', arm['x-'], (158, 174.5, -6, 7), RUST, L_HAND)
    helmet = f.prism('helmet', 'y', ((-46, 104, 6), (15, 17)), ((-46, 134, 6), (13, 15)), HELMET, L_TAIL, ('y-', 'x+'),
                     flag={'z+': MF_BACK, 'y+': MF_BACK})
    f.mark('visor', helmet['z+'], (-57, -35, 112, 126), VISOR, L_BADGE, MF_GLOW)
    f.mark('stripe', helmet['y+'], (-50, -42, -8, 20), RUST, L_BADGE, MF_GLOW)
    # the right hand on her hip
    arm = f.prism('arm', 'y', ((50, 136, -3), (6, 7)), ((35, 175, 0), (6, 8)), SUIT, L_ARM, ('y-', 'x-'), paint={'y+': RUST}, flag={'x+': MF_BACK})
    f.mark('panel', arm['x+'], (158, 174.5, -7, 6), RUST, L_HAND)
    f.prism('forearm', 'y', ((32, 106, 5), (6, 7)), ((50, 136, -3), (6, 7)), SUIT, L_ARM, ('y-', 'y+', 'x-'))
    # the head, chin up
    head = f.prism('head', 'y', ((0, 186, 3), (21, 20)), ((0, 230, -1), (21, 20)), SLATE, L_HEAD, ('y-',),
                   flag={'z+': MF_BACK, 'x+': MF_BACK, 'x-': MF_BACK})
    eyes(f, head['z+'], 11, 208, 215, 7, lift=3)
    for sx in (-1, 1):
        f.mark('ring', head['z+'], (sx * 11 - 5.5, sx * 11 + 5.5, 205.5, 217.5), RING, L_MARK, MF_GLOW, lift=2)
        f.mark('stripe', head['z+'], [(sx * 7, 206), (sx * 14, 206), (sx * 13, 191), (sx * 9, 191)], INK, L_MARK, MF_GLOW, lift=2)
        f.mark('cheek', head['x+' if sx > 0 else 'x-'], [(186.5, 4), (205, 2), (205, 19), (186.5, 22)], FACE, L_MARK)
    f.mark('face', head['z+'], [(-20.5, 186.5), (20.5, 186.5), (20.5, 203), (11, 207), (-11, 207), (-20.5, 203)], FACE, L_MARK)
    f.prism('beak', 'z', ((0, 200, 23), (7, 7)), ((0, 191, 40), (3, 3)), BEAK, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    f.prism('tail', 'y', ((0, 40, -45), (13, 4)), ((0, 98, -15), (8, 4)), SLATE, L_TAIL, ('y+', 'y-'))
    return f, pal


def sable(room=False):
    """SABLE, ground liaison: a sable of about 30, sleek, of medium height. Dark chocolate fur, a pale golden throat,
    rounded ears with pale rims; a belted cream trench coat, a burgundy silk scarf, dark trousers, a brown satchel strap
    across the chest, a long thick dark tail. One hand on the hip, the other holding a folder."""
    FUR, FACE, THROAT, COAT, SCARF, DARKS, STRAP, FOLDER = 3, 4, 5, 6, 7, 8, 9, 10
    pal = dict(BASE)
    pal.update({FUR: tone((65, 49, 24), (98, 74, 49), (123, 82, 49), (139, 98, 57)),
                FACE: tone((106, 82, 49), (139, 98, 57), (148, 106, 65), (172, 123, 74)),
                THROAT: tone((222, 197, 82), (255, 255, 156), (255, 255, 156), (255, 255, 189)),
                COAT: tone((205, 180, 156), (255, 230, 205), (255, 238, 230), (255, 238, 230)),
                SCARF: tone((98, 8, 8), (139, 32, 32), (164, 57, 57), (172, 65, 65)),
                DARKS: tone((24, 24, 24), (49, 49, 49), (65, 65, 65), (82, 82, 82)),
                STRAP: tone((98, 74, 41), (131, 98, 57), (148, 106, 65), (172, 123, 74)),
                FOLDER: tone((0, 41, 139), (41, 90, 222), (74, 115, 222), (131, 156, 230))})
    if room:
        f = Fig()
        shadow(f, 42, 30, z=-6)
        for sx in (-1, 1):             # (dark trousers and shoes: all the long coat leaves to see)
            f.hull('boot', tri(sx * 12, 0, 4, 10, 14), tri(sx * 12, 54, 0, 9, 10), DARKS, L_LEG)
        f.prism('skirt', 'y', ((0, 54, 0), (30, 20)), ((0, 114, 0), (21, 14)), COAT, L_HIP, ('y-', 'y+'))
        f.prism('coat', 'y', ((0, 114, 0), (21, 14)), ((0, 176, 0), (29, 14)), COAT, L_BODY, ('y-',))
        limb3(f, 'arm', (36, 175, 0), (38, 134, 2), (6, 8), (6, 7), COAT, L_ARM)
        f.poly('forearm', [(32, 140, 6), (44, 140, 6), (39, 146, 27), (27, 146, 27)], COAT, L_HAND, MF_TWO)      # (flat: under the arm, behind the folder)
        f.poly('folder', [(14, 122, 32), (38, 122, 32), (38, 156, 32), (14, 156, 32)], FOLDER, L_PROP, out=(0, 0, 1))
        # the hand on her hip: the upper arm a solid, the forearm flat (two-sided), from the elbow's front edge to the hand's
        f.hull('arm', tri(-36, 175, 0, 7, 8), tri(-51, 136, -3, 6, 7), COAT, L_ARM)
        f.poly('forearm', [(-57, 136, 4), (-45, 136, 4), (-25, 108, 12), (-37, 108, 12)], COAT, L_ARM, MF_TWO)
        head = f.prism('head', 'y', ((0, 176, 2), (23, 20)), ((0, 229, 2), (24, 21)), FUR, L_HEAD, ('y-',), paint={'z+': FACE},
                       flag={'z+': MF_BACK})
        eyes(f, head['z+'], 11, 208, 216, 9)
        f.mark('scarf', head['z+'], (-18, 18, 176.5, 185), SCARF, L_MARK)
        f.mark('throat', head['z+'], [(-18, 185.5), (18, 185.5), (9, 197), (-9, 197)], THROAT, L_MARK)
        snout(f, 0, 200, 23, 36, 9, 7, 5, 4, FACE)
        for sx in (-1, 1):             # (rounded ears with pale rims)
            f.poly('ear', [(sx * 15 - 9, 229, 4), (sx * 15 + 9, 229, 4), (sx * 17 + 6, 243, 4), (sx * 17 - 6, 243, 4)], COAT, L_EAR, MF_TWO,
                   out=(0, 0, 1))
        f.hull('tail', roof(0, 86, -17, 13, 13), [(-10, 38, -92)], FUR, L_TAIL, skip=(2,))
        return f, pal
    f = Fig()
    shadow(f, 42, 30, z=-6)
    for sx in (-1, 1):                 # (dark trousers and shoes: all the long coat leaves to see)
        f.prism('boot', 'y', ((sx * 12, 0, 4), (10, 14)), ((sx * 12, 54, 0), (9, 10)), DARKS, L_LEG, ('y+', 'y-', 'x-' if sx > 0 else 'x+'))
    f.prism('skirt', 'y', ((0, 54, 0), (30, 20)), ((0, 114, 0), (21, 14)), COAT, L_HIP, ('y-', 'y+'))
    body = f.prism('coat', 'y', ((0, 114, 0), (21, 14)), ((0, 176, 0), (29, 14)), COAT, L_BODY, ('y-',), flag={'z+': MF_BACK, 'z-': MF_BACK})
    f.box('belt', -23, 23, 108, 119, -16, 16, STRAP, L_BADGE, ('y-', 'y+'))
    f.mark('scarf end', body['z+'], (4, 15, 142, 175.5), SCARF, L_BADGE)
    for side in ('z+', 'z-'):
        f.mark('strap', body[side], [(-25, 175.5), (-17, 175.5), (20, 120), (12, 120)], STRAP, L_BADGE)
    f.box('scarf', -17, 17, 176, 185, -15, 15, SCARF, L_NECK, ('y-', 'y+'))
    # the right hand holds a folder
    f.prism('arm', 'y', ((38, 134, 2), (6, 7)), ((36, 175, 0), (6, 8)), COAT, L_ARM, ('y-', 'x-'))
    f.prism('forearm', 'z', ((38, 139, 9), (6, 5)), ((33, 143, 27), (5, 5)), COAT, L_HAND, ('z-', 'y-', 'z+'))
    f.box('folder', 14, 38, 122, 156, 27, 32, FOLDER, L_PROP, ('y-', 'z-', 'x-'))
    # the left one on her hip
    f.prism('arm', 'y', ((-51, 136, -3), (6, 7)), ((-36, 175, 0), (6, 8)), COAT, L_ARM, ('y-', 'x+'))
    f.prism('forearm', 'y', ((-31, 108, 5), (6, 7)), ((-51, 136, -3), (6, 7)), COAT, L_ARM, ('y-', 'y+', 'x+'))
    head = f.prism('head', 'y', ((0, 185, 2), (23, 20)), ((0, 229, 2), (24, 21)), FUR, L_HEAD, ('y-',), paint={'z+': FACE}, flag={'z+': MF_BACK})
    eyes(f, head['z+'], 11, 208, 216, 9)
    f.mark('throat', head['z+'], [(-18, 185.5), (18, 185.5), (9, 197), (-9, 197)], THROAT, L_MARK)
    f.prism('muzzle', 'z', ((0, 200, 23), (9, 7)), ((0, 200, 36), (5, 4)), FACE, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    for sx in (-1, 1):
        f.prism('ear', 'y', ((sx * 15, 229, 0), (9, 4)), ((sx * 17, 243, 0), (6, 4)), FUR, L_EAR, ('y-', 'x-' if sx > 0 else 'x+'),
                paint={'y+': COAT, 'z+': COAT})
    f.prism('tail', 'z', ((-9, 40, -88), (3, 3)), ((-5, 58, -56), (12, 12)), FUR, L_TAIL, ('z+', 'z-', 'y-'))
    f.prism('tail', 'z', ((-5, 58, -56), (12, 12)), ((0, 84, -17), (10, 10)), FUR, L_TAIL, ('z+', 'z-', 'y-'))
    return f, pal


# ---- the pilot ----
def fox(pose=0, room=False):
    """FOX, the pilot: a red fox of about 25, athletic. Orange stunt jacket with a white stripe and a dark collar, blue
    jeans, dark boots, driving gloves; pointed ears with black backs, a white muzzle, cheeks and chest, a bushy white-tipped
    tail. Pose 0 stands, 1 and 2 are the two halves of his stride.
    room: the room cameras' Fox (38 faces): the jacket, its stripe front and back, the white face and muzzle, the ears with
    their black backs and the white-tipped tail as they are; the legs, ears, tail and snout of three-sided pieces, the
    shoulders one top over jacket and arms; no collar (the head sits on the jacket), gloves (the sleeves run to the hands),
    boots (the jeans run to the floor, onto the dark patch under him), eyes, nose or chest (each a pixel or two there)."""
    FUR, WHITE, JACKET, JEANS, BOOT, EARB = 3, 4, 5, 6, 7, 8
    pal = dict(BASE)
    pal.update({FUR: tone((180, 74, 0), (213, 100, 8), (230, 115, 24), (246, 131, 32)),
                WHITE: tone((213, 213, 213), (246, 246, 246), (255, 255, 255), (255, 255, 255)),
                JACKET: tone((230, 115, 24), (255, 139, 32), (255, 156, 74), (255, 189, 139)),
                JEANS: tone((0, 41, 139), (0, 57, 197), (41, 90, 222), (98, 131, 230)),
                BOOT: tone((32, 24, 8), (41, 32, 16), (65, 49, 24), (82, 57, 32)), EARB: BLACK})
    s = (0, 30, -30)[pose]             # the right foot's swing forward
    a = (0, 24, -24)[pose]             # the left hand's
    lean = 3 if pose else 0
    hz0 = 2 + (4 if pose else 0)       # (striding, the head leads)
    tx = (-8, -2, -14)[pose]
    f = Fig()
    shadow(f, 40, 38 if pose else 26)
    if room:
        for sx in (-1, 1):             # (the jeans run to the floor: the boots are the dark patch under him)
            leg3(f, sx, 15, 96, JEANS, hw=11, hd=12, foot=(0, s * sx))
        body = f.prism('jacket', 'y', ((0, 96, 0), (25, 15)), ((0, 172, lean), (32, 15)), JACKET, L_BODY, ('y-', 'y+'),
                       flag={'z+': MF_BACK, 'z-': MF_BACK})
        # one top over the jacket and both shoulders (the arms are as deep as the jacket up there: no tops of their own)
        f.poly('shoulders', [(-46, 172, lean - 15), (46, 172, lean - 15), (46, 172, lean + 15), (-46, 172, lean + 15)], JACKET, L_BODY,
               out=(0, 1, 0))
        for side in ('z+', 'z-'):
            f.mark('stripe', body[side], (-28.5, 28.5, 138, 150), WHITE, L_BADGE)
        for sx in (-1, 1):             # (the sleeves run to the hands)
            hz = -a * sx
            f.hull('arm', tri(sx * 41, 96, hz * 1.25 + 4, 6, 7), tri(sx * 39, 172, lean, 7, 15), JACKET, L_ARM)
        head = f.prism('head', 'y', ((0, 172, hz0), (28, 22)), ((0, 228, hz0), (23, 21)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK})
        eyes(f, head['z+'], 12, 207, 217, 10)
        f.mark('cheeks', head['z+'], [(-28, 172.5), (28, 172.5), (26, 200), (12, 206), (-12, 206), (-26, 200)], WHITE, L_MARK, MF_GLOW)
        f.hull('muzzle', roof(0, 191, hz0 + 22, 11, 8), roof(0, 192, hz0 + 45, 5, 4), WHITE, L_SNOUT, skip=(2,), cap=('b',),
               paint={'b': INK})
        for sx in (-1, 1):
            ear2(f, sx * 14, 228, hz0 - 3, 10, (sx * 18, 266, hz0 - 4), FUR, EARB)
        f.hull('tail tip', roof(tx, 84, -54, 16, 15), roof(tx * 1.5, 71, -80, 7, 6), WHITE, L_TAIL, skip=(2,), cap=('b',))
        f.hull('tail', roof(0, 106, -16, 8, 9), roof(tx, 84, -54, 16, 15), FUR, L_TAIL, skip=(2,))
        return f, pal
    for sx in (-1, 1):
        leg(f, sx, 15, 96, JEANS, BOOT, hw=11, hd=12, foot=(0, s * sx), inner=bool(pose))
    body = f.prism('jacket', 'y', ((0, 96, 0), (25, 15)), ((0, 172, lean), (32, 15)), JACKET, L_BODY, ('y-',), flag={'z+': MF_BACK, 'z-': MF_BACK})
    for side in ('z+', 'z-'):
        f.mark('stripe', body[side], (-28.5, 28.5, 138, 150), WHITE, L_BADGE)
    f.mark('chest', body['z+'], [(-11, 171.5), (11, 171.5), (0, 153)], WHITE, L_BADGE)
    f.box('collar', -16, 16, 172, 180, lean - 13, lean + 13, BOOT, L_NECK, ('y-', 'y+'))
    for sx in (-1, 1):
        hz = -a * sx
        inner = 'x-' if sx > 0 else 'x+'
        wrist = ((sx * 41, 112, hz + 2), (6, 7))
        f.prism('arm', 'y', wrist, ((sx * 39, 171, lean), (7, 8)), JACKET, L_ARM, ('y-', inner))
        f.prism('glove', 'y', ((sx * 41, 96, hz * 1.25 + 4), (6, 7)), wrist, BOOT, L_HAND, ('y+', 'y-', inner))
    head = f.prism('head', 'y', ((0, 180, hz0), (28, 22)), ((0, 228, hz0), (23, 21)), FUR, L_HEAD, ('y-',), flag={'z+': MF_BACK})
    eyes(f, head['z+'], 12, 207, 217, 10)
    f.mark('cheeks', head['z+'], [(-28, 180.5), (28, 180.5), (26, 200), (12, 206), (-12, 206), (-26, 200)], WHITE, L_MARK, MF_GLOW)
    f.prism('muzzle', 'z', ((0, 191, hz0 + 23), (11, 8)), ((0, 192, hz0 + 45), (6, 5)), WHITE, L_SNOUT, ('z-', 'y-'), paint={'z+': INK})
    for sx in (-1, 1):
        f.prism('ear', 'y', ((sx * 14, 228, hz0 - 3), (10, 5)), ((sx * 18, 266, hz0 - 4), (2, 2)), FUR, L_EAR, ('y-', 'y+'), paint={'z-': EARB})
    f.prism('tail tip', 'z', ((tx * 1.5, 70, -80), (5, 5)), ((tx, 84, -54), (14, 14)), WHITE, L_TAIL, ('z+', 'y-'))
    f.prism('tail', 'z', ((tx, 84, -54), (14, 14)), ((0, 106, -16), (8, 9)), FUR, L_TAIL, ('z+', 'z-', 'y-'))
    return f, pal


def city_attack():
    """City-only action pose: preserve the standing Fox's head, body, tail,
    legs and palette. Extend one arm and raise the other defensively.
    The shoulders remain fixed; the dark end caps represent the gloves.
    """
    f, pal = fox(0, room=True)
    f.faces = [face for face in f.faces if not face[-1].startswith('arm ')]
    for sx in (-1, 1):
        y, z = (138, 80) if sx > 0 else (120, 32)
        f.hull('action sleeve', tri(sx * 39, y, z, 7, 15),
               tri(sx * 39, 172, 0, 7, 15), 5, L_ARM,
               cap=('a',), paint={'a': 7})
    parts = f.parts()
    assert 1 <= len(parts) <= MAX_PARTS
    assert sum(len(fs) for vs, fs in parts) <= ROOM_FACES
    assert sum(len(vs) for vs, fs in parts) <= ROOM_POINTS
    return parts, pal


SCALE = {W.ROOK: 276, W.PIP: 205, W.NOVA: 252, W.DUSTY: 266, W.QUILL: 220, W.JUNO: 262, W.KESTREL: 250, W.SABLE: 248, W.FOX: 256}
CREW = {W.ROOK: rook, W.PIP: pip, W.NOVA: nova, W.DUSTY: dusty, W.QUILL: quill, W.JUNO: juno, W.KESTREL: kestrel, W.SABLE: sable}
_made, TAGS, ROOM_TAGS = {}, {}, {}     # (TAGS[who][pose]: each face's name, in the order of the parts' faces: for the pictures and
                                       # the sort check; ROOM_TAGS the same for the room versions)


def figures():
    if not _made:
        for who in range(W.ROOK, W.FOX + 1):
            def make(room):
                return [fox(p, room) for p in range(3)] if who == W.FOX else [CREW[who](room)]
            full, light = make(False), make(True)
            assert all(b[1] == full[0][1] for b in full + light), '%s: one palette for every pose' % W.NAMES[who]
            TAGS[who], ROOM_TAGS[who] = [[] for _ in full], [[] for _ in light]
            _made[who] = {'scale': SCALE[who], 'palette': full[0][1], 'poses': [b[0].parts(TAGS[who][i]) for i, b in enumerate(full)],
                          'room': [b[0].parts(ROOM_TAGS[who][i]) for i, b in enumerate(light)]}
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
        assert len(fg['room']) == len(fg['poses']), '%s: a room version of every pose' % name
        for key, k, pose in [('poses', k, p) for k, p in enumerate(fg['poses'])] + [('room', k, p) for k, p in enumerate(fg['room'])]:
            where = '%s %s %d' % (name, key, k)
            assert 1 <= len(pose) <= MAX_PARTS, '%s: %d parts' % (where, len(pose))
            nf = sum(len(fs) for vs, fs in pose)
            assert nf <= (ROOM_FACES if key == 'room' else MAX_FACES), '%s: %d faces' % (where, nf)
            assert key != 'room' or sum(len(vs) for vs, fs in pose) <= ROOM_POINTS, '%s: %d points' % (where, sum(len(vs) for vs, fs in pose))
            ys = [p[1] for vs, fs in pose for p in vs]
            assert min(ys) == 0 and max(ys) < 320, '%s: y %d..%d' % (where, min(ys), max(ys))
            if key == 'room':                  # (the same height and breadth as the whole figure: only the detail goes)
                whole = [p for vs, fs in fg['poses'][k] for p in vs]
                for i in range(3):
                    lo, hi = min(p[i] for p in whole), max(p[i] for p in whole)
                    got = [p[i] for vs, fs in pose for p in vs]
                    assert lo - 4 <= min(got) and max(got) <= hi + 4 and (i == 2 or (min(got) <= lo + 12 and max(got) >= hi - 12)), \
                        '%s: %s %d..%d, the whole figure %d..%d' % (where, 'xyz'[i], min(got), max(got), lo, hi)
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


def sort_check(figs=None, only=None, verbose=True, sides=None):
    """How far the buckets' order is from real depth: every figure from the sides it is seen from (the crew stand with the
    pilot's walk in front of them, so they turn no further than to face along the room; the pilot is seen from every side;
    sides='all' for all 16 for everybody), by six cameras, with the buckets' edges at eight places; counts the pixels that
    show another colour than the nearest face's. -> {(who, pose): (worst, mean)}"""
    figs = figs or figures()
    views = [(CAM_ROOM, 0), (CAM_ROOM, -500), (CAM_ROOM, 500), (CAM_TALK, 0), (CAM_HIGH, 0), (CAM_LOW, 0)]
    w, h = 240, 160
    res = {}
    for who in sorted(figs):
        if only and who not in only:
            continue
        fg = figs[who]
        yaws = range(0, 65536, 4096) if sides == 'all' or who == W.FOX else range(16384, 49153, 4096)
        for pose in range(len(fg['poses'])):
            tags = TAGS[who][pose]
            pairs, worst, total, n = {}, (0, None), 0, 0
            for vi, (cam, x) in enumerate(views):
                for yaw in yaws:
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
    if len(sys.argv) > 1 and sys.argv[1] in ('sort', 'sortall'):
        sort_check(figs, [getattr(W, n.upper()) for n in sys.argv[2:]] or None, sides='all' if sys.argv[1] == 'sortall' else None)
    elif len(sys.argv) > 1:
        os.makedirs(sys.argv[1], exist_ok=True)
        lineup(sys.argv[1], figs)
        for who in sorted(figs):
            if len(sys.argv) > 2 and W.NAMES[who].lower() not in sys.argv[2:]:
                continue
            turn_sheet(who, sys.argv[1], figs)
            big_sheet(who, sys.argv[1], figs)
