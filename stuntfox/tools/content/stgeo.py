"""Fox Station's rooms as meshes: the walls, floor and props of each room in the model format the renderer reads
(MVert, MFace, one normal a face), the walker's boxes, the camera nodes, the places to use, the windows on space and each
room's own colours. station.py packs them; this file also draws a room the way the game does, for a look at home:

    python3 tools/content/stgeo.py                     the table of the rooms (faces, parts, boxes, the pilot's size)
    python3 tools/content/stgeo.py all OUT             pictures of every room (or one, by its name) in the folder OUT
    python3 tools/content/stgeo.py audit [room]        the slow checks: the painter's order against a depth buffer, the cost
    STATION_PALETTE=<json> ...                         in the colours the screen will really use (stpal.py)

Room frame: x to the right, y up, z away from the camera, in units (a cell of the city is 1024; a person aboard stands 354
high). Every camera looks along +z (no yaw), so the D-pad means the same on every screen. A room is a stage seen from its
open front: the pilot walks a shallow band of floor at the front (so he stays 40 to 64 pixels tall), the furniture stands
in a line behind it with the crew in the gaps, and the back wall with its windows closes the picture.

What the renderer does, and what the rooms are built round (render.c, model.c):
  - painter's order by depth, in buckets of 32 units: far buckets first; inside one bucket the polygon handed over EARLIEST
    is drawn LAST. A polygon's depth is the mean of its corners (after the view has cut it), or with MF_BACK its farthest
    corner. Depth has no x in it (no yaw). So: a mark lying on a surface is handed over before the surface (O_MARK before
    O_SHELL, and both MF_BACK), and it always wins; faces that things stand in front of are MF_BACK.
  - the room's parts are drawn in order, then the crew, then the pilot (stationdraw.c).
  - a face is lit by the way it faces (level): tops 3; faces toward +x and the left wall 2; fronts, the back wall, faces
    toward -x and the right wall 1; undersides 0; MF_GLOW always 3. A room's scheme gives every slot (0..15) a colour at
    each level, so "level" is a second way to pick a colour.
  - before the polygons the picture is cleared in two colours (Room.ceil_c above row 80, Room.floor_c below): the floor is
    only built where it shows above row 80, and no room has a ceiling polygon.
What a room costs (measured walking in the game): each polygon in view about 0.15..0.2 ms, and a tall one more (the
renderer pays by the row); a window's sky by its rows and the runs in them (stars are cheap, the night side's lights dear);
pixels hardly count. So every room keeps to about 45 room polygons in view wherever the pilot stands (where the walls
need none, the clear is their colour: shell), the hub fewer and flat. The people cost more than the room does.
Limits: 56 vertices a part (the renderer's per-model stack), MAX_PARTS parts and MAX_F faces a room, MAX_BOX boxes.
"""
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stwords as W                    # noqa: E402  (the conditions, the crew's numbers and the things to look at)
import stsky as SKY                    # noqa: E402  (where the moon and the far light are)

# the 16 slots by the city's names (palette.h): only numbers here, a room's scheme says what colour each is
M_ROAD, M_KERB, M_GRASS, M_PLAZA, M_CONCRETE, M_GLASS, M_BRICK, M_TEAL, M_CREAM, M_STEEL = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
M_SKY, M_CAR, M_ACCENT, M_SHIP, M_GLOW, M_STUNT = 0, 11, 12, 13, 14, 15
MF_TWO, MF_GLOW, MF_IN, MF_BACK = 1, 2, 4, 8
MAX_V, MAX_F, MAX_BOX, MAX_PARTS = 56, 150, 12, 8
STRIP = 8000                           # the widest a wall, a floor or a stripe is drawn in one piece (every piece in view costs
                                       # the game about as much as a small prop: walls and floors are one piece each)
H = 1300                               # ceiling height where a room does not say

# what the walker does (station.c): how near he comes to things, and how far he reaches
BODY, WALL, CREWR, TALKR, STEP = 130, 140, 200, 330, 22
FOX_H = 354                            # the pilot's height (236 at the station's 1.5)

G, B = MF_GLOW, MF_BACK                # (short, for a face's entry: (slot, G))
MEAN = 0x100                           # (a face's entry only: sort it by its middle, not by its farthest corner; see Mesh.group)
UP, DOWN, FRONT, AWAY, LEFT, RIGHT = (0, 1, 0), (0, -1, 0), (0, 0, -1), (0, 0, 1), (-1, 0, 0), (1, 0, 0)
O_TOP, O_MARK, O_PROP, O_SHELL = 0, 1, 2, 3    # the order parts are handed over in: a mark on a mark, a mark, a thing, the walls
LAYER = 6                              # a patch on the back wall stands this far off what it lies on


def _sf(e):
    """(slot, flags) of a face's entry: a slot, or (slot, flags)."""
    return e if isinstance(e, tuple) else (e, 0)


def _normal(pts, away_from=None, toward=(0, 0.35, -1)):
    """The unit normal of a flat polygon, turned away from a point (a solid's middle) or toward a direction (the camera's)."""
    nx = ny = nz = 0.0
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    k = math.sqrt(nx * nx + ny * ny + nz * nz)
    assert k > 0, ('no area', pts)
    n = (nx / k, ny / k, nz / k)
    c = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
    if away_from is not None:
        d = sum(n[i] * (c[i] - away_from[i]) for i in range(3))
    else:
        d = sum(n[i] * toward[i] for i in range(3))
    if d < 0:
        n = (-n[0], -n[1], -n[2])
    assert all(abs(sum(n[i] * (p[i] - c[i]) for i in range(3))) < 3 for p in pts), ('not flat', pts)
    return tuple(round(v, 5) + 0.0 for v in n)


class Mesh:
    """A room's polygons. They are gathered as groups (faces that share their points: a box, a strip of wall), each with the
    order it is handed to the renderer in, and packed into parts of at most 56 points, points shared inside a part."""
    def __init__(self, name):
        self.name = name
        self.boxes = []                    # (x0, z0, x1, z1): where the walker cannot go
        self.groups = []                   # (order, [points], [faces with indices into the points])
        self._parts = None
        self.hz, self.cuts = 0, []         # the back wall's depth and the heights its bands meet at (back_wall)

    @property
    def parts(self):
        """[(vertices, faces)]: a face is (n, slot, flags, [indices into the part's vertices], normal)."""
        if self._parts is None:
            parts, vs, fs, at = [], None, None, None
            for order, pts, faces in sorted(self.groups, key=lambda g: g[0]):       # (stable: as built, inside one order)
                if vs is None or len(set(vs) | set(pts)) > MAX_V:
                    vs, fs, at = [], [], {}
                    parts.append((vs, fs))
                for p in pts:
                    if p not in at:
                        at[p] = len(vs)
                        vs.append(p)
                fs.extend((n, slot, flags, [at[pts[i]] for i in idx], normal) for (n, slot, flags, idx, normal) in faces)
            self._parts = parts or [([], [])]
        return self._parts

    @property
    def v(self):
        return [p for part in self.parts for p in part[0]]

    @property
    def f(self):
        return [f for part in self.parts for f in part[1]]

    def group(self, pts, faces, order=O_PROP):
        """Faces on their own points. A face is sorted by its farthest corner (MF_BACK): what stands on it or before it has
        a nearer farthest corner and is drawn over it. That holds for a row of furniture seen from either side as long as
        the pieces are equally deep (a flank is then never drawn over the neighbour that hides it), and where two faces
        fall in one bucket the one built first wins: build the nearer thing first. A face flagged MEAN is sorted by its
        middle (the hub's piers' flanks: they stand before the doors on the wall behind them)."""
        pts = [tuple(int(round(c)) for c in p) for p in pts]
        assert len(set(pts)) <= MAX_V, 'a group of %d points' % len(set(pts))
        out = []
        for (n, slot, flags, idx, normal) in faces:
            assert 3 <= n <= 6 and n == len(idx) and 0 <= slot < 16, (n, slot)
            assert len({pts[i] for i in idx}) == n, ('a corner twice', [pts[i] for i in idx])
            out.append((n, slot, flags & ~MEAN & ~MF_BACK if flags & MEAN else flags | MF_BACK, idx, normal))
        self.groups.append((order, pts, out))
        self._parts = None

    def block(self, x0, z0, x1, z1):
        """A box the walker cannot enter (he keeps BODY clear of it)."""
        assert x0 < x1 and z0 < z1
        self.boxes.append((int(x0), int(z0), int(x1), int(z1)))

    # ---- the primitives ----
    def poly(self, pts, slot, normal=None, flags=0, order=O_PROP, toward=(0, 0.35, -1)):
        """One flat face of 3 to 6 corners; its normal is worked out (turned toward the camera) if not given."""
        self.group(pts, [(len(pts), slot, flags, list(range(len(pts))), normal or _normal(pts, toward=toward))], order)

    def quad(self, pts, slot, normal, flags=0, order=O_PROP):
        """A four-cornered face; one wider than STRIP goes in strips along x."""
        xs = [p[0] for p in pts]
        w = max(xs) - min(xs)
        if len(pts) != 4 or w <= STRIP:
            self.poly(pts, slot, normal, flags, order)
            return
        if abs(pts[1][0] - pts[0][0]) + abs(pts[3][0] - pts[2][0]) > abs(pts[3][0] - pts[0][0]) + abs(pts[2][0] - pts[1][0]):
            pts = [pts[1], pts[2], pts[3], pts[0]]             # (so that p0->p3 and p1->p2 are the edges that run along x)
        n = int(-(-w // STRIP))
        lerp = lambda p, q, k: tuple(p[i] + (q[i] - p[i]) * k / n for i in range(3))
        ps = [p for k in range(n + 1) for p in (lerp(pts[0], pts[3], k), lerp(pts[1], pts[2], k))]
        self.group(ps, [(4, slot, flags, [2 * k, 2 * k + 1, 2 * k + 3, 2 * k + 2], normal) for k in range(n)], order)

    def hull(self, a, b, sides, cap_a=None, cap_b=None, order=O_PROP):
        """A solid between two flat polygons a and b of the same number of corners (a prism, a tapered one, a wedge): a face
        for each edge (sides: one entry for all, or a list, None for a face left out) and the two ends. An entry is a slot
        or (slot, flags). Normals point away from the solid's middle."""
        n = len(a)
        assert n == len(b)
        pts = [tuple(p) for p in a] + [tuple(p) for p in b]
        c = [sum(p[i] for p in pts) / len(pts) for i in range(3)]
        if not isinstance(sides, list):
            sides = [sides] * n
        assert len(sides) == n
        faces = []
        for i, e in enumerate(sides):
            if e is None:
                continue
            j = (i + 1) % n
            idx = [i, j, n + j, n + i]
            if pts[idx[0]] == pts[idx[3]]:                     # (a wedge's edge: three corners)
                idx = idx[:3]
            elif pts[idx[1]] == pts[idx[2]]:
                idx = [idx[0], idx[1], idx[3]]
            slot, fl = _sf(e)
            faces.append((len(idx), slot, fl, idx, _normal([pts[k] for k in idx], away_from=c)))
        for e, idx in ((cap_a, list(range(n))), (cap_b, list(range(n, 2 * n)))):
            if e is not None:
                assert n <= 6
                slot, fl = _sf(e)
                faces.append((n, slot, fl, idx, _normal([pts[k] for k in idx], away_from=c)))
        used = sorted({i for f in faces for i in f[3]})
        at = {}
        for i in used:                                         # (a wedge's doubled corner is one point)
            at.setdefault(pts[i], len(at))
        ps = sorted(at, key=at.get)
        self.group(ps, [(k, s, fl, [at[pts[i]] for i in idx], nrm) for (k, s, fl, idx, nrm) in faces], order)

    def box(self, x0, x1, y0, y1, z0, z1, top=None, front=None, left=None, right=None, bottom=None, back=None, side=None,
            order=O_PROP):
        """An upright box: only the faces named are made (front looks at the camera, left toward -x, right toward +x;
        side: both). An entry is a slot or (slot, flags)."""
        if side is not None:
            left = side if left is None else left
            right = side if right is None else right
        p = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        faces = []
        for e, idx, nrm in ((top, [3, 2, 6, 7], UP), (front, [0, 1, 2, 3], FRONT), (left, [0, 3, 7, 4], LEFT),
                            (right, [1, 5, 6, 2], RIGHT), (bottom, [0, 4, 5, 1], DOWN), (back, [5, 4, 7, 6], AWAY)):
            if e is not None:
                slot, fl = _sf(e)
                faces.append((4, slot, fl, idx, nrm))
        used = sorted({i for f in faces for i in f[3]})
        at = {i: k for k, i in enumerate(used)}
        self.group([p[i] for i in used], [(n, s, fl, [at[i] for i in idx], nrm) for (n, s, fl, idx, nrm) in faces], order)

    def xprism(self, profile, x0, x1, sides, left=None, right=None, order=O_PROP):
        """A shape drawn in the side view, profile [(z, y), ...], and pushed from x0 to x1 (a console with a sloping desk,
        a bench): a face for each of the profile's edges, and the two ends."""
        self.hull([(x0, y, z) for (z, y) in profile], [(x1, y, z) for (z, y) in profile], sides, left, right, order)

    def zprism(self, profile, z0, z1, sides, front=None, back=None, order=O_PROP):
        """A shape drawn in the front view, profile [(x, y), ...], and pushed from z0 (near) to z1."""
        self.hull([(x, y, z0) for (x, y) in profile], [(x, y, z1) for (x, y) in profile], sides, front, back, order)

    def yprism(self, profile, y0, y1, sides, bottom=None, top=None, taper=1.0, order=O_PROP):
        """A shape drawn in the plan, profile [(x, z), ...], and raised from y0 to y1 (a column, a pot, a plinth); taper:
        the top is this much the size of the bottom, about its middle."""
        cx = sum(p[0] for p in profile) / len(profile)
        cz = sum(p[1] for p in profile) / len(profile)
        self.hull([(x, y0, z) for (x, z) in profile], [(cx + (x - cx) * taper, y1, cz + (z - cz) * taper) for (x, z) in profile],
                  sides, bottom, top, order)

    # ---- flat things on the walls and the floor ----
    def wall_mark(self, x0, x1, y0, y1, z, slot, flags=0, order=O_MARK):
        """A flat patch facing the camera (a screen, a poster, a panel's line) at depth z."""
        self.quad([(x0, y0, z), (x0, y1, z), (x1, y1, z), (x1, y0, z)], slot, FRONT, MF_BACK | flags, order)

    def floor_mark(self, x0, x1, z0, z1, slot, flags=0, order=O_MARK, y=1):
        """A flat patch on the floor (a rug, a pad, a stripe)."""
        self.quad([(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)], slot, UP, MF_BACK | flags, order)

    def side_mark(self, x, z0, z1, y0, y1, slot, flags=0, order=O_MARK):
        """A flat patch on a side wall: at x < 0 it faces +x (the left wall), else -x."""
        self.quad([(x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)], slot, RIGHT if x < 0 else LEFT, MF_BACK | flags, order)

    def on_wall(self, x0, x1, y0, y1, slot, flags=0, layer=1):
        """A flat patch on the back wall (a door, a board, a screen, a frame's bar): layer 1 lies on the wall, layer 2 on a
        patch of layer 1, and so on. A patch is sorted by its lowest edge, so it must not start lower than what it lies on:
        the wall's bands are cut where they meet, and a patch that crosses such a line is cut there too."""
        z = self.hz - LAYER * layer
        ys = [y0] + [y for y in self.cuts if y0 < y < y1] + [y1]
        for ya, yb in zip(ys, ys[1:]):
            self.quad([(x0, ya, z), (x0, yb, z), (x1, yb, z), (x1, ya, z)], slot, FRONT, flags, O_PROP - layer)

    def frame(self, x0, x1, y0, y1, z, t, slot, flags=0, order=O_MARK, sill=None):
        """A frame of width t round the opening x0..x1, y0..y1 (a window's, a door's, a picture's), facing the camera.
        sill: the bottom bar's own width (0: none, a door)."""
        s = t if sill is None else sill
        ps = [(x0 - t, y0 - s, z), (x1 + t, y0 - s, z), (x1 + t, y1 + t, z), (x0 - t, y1 + t, z), (x0, y0, z), (x1, y0, z), (x1, y1, z),
              (x0, y1, z)]
        fs = [(4, slot, MF_BACK | flags, idx, FRONT) for idx in ([0, 4, 7, 3], [1, 2, 6, 5], [3, 7, 6, 2])]
        if s:
            fs.append((4, slot, MF_BACK | flags, [0, 1, 5, 4], FRONT))
        else:
            ps[0], ps[1] = (x0 - t, y0, z), (x1 + t, y0, z)
        self.group(ps, fs, order)

    # ---- the walls ----
    def back_wall(self, hx, hz, bands, windows=(), flags=0):
        """The back wall z = hz from -hx to hx in bands [(y0, y1, slot), ...], left open at each window (x0, y0, x1, y1;
        they do not overlap in x). A band is cut in columns at a window's sides (the wall beside it, under it, over it), so
        that no cut runs across the wall but where two bands meet."""
        self.hz, self.cuts = hz, sorted({b[0] for b in bands[1:]})
        for (ya, yb, slot) in bands:
            x = -hx
            piece = lambda x0, x1, y0, y1: x1 > x0 and y1 > y0 and self.quad(
                [(x0, y0, hz), (x0, y1, hz), (x1, y1, hz), (x1, y0, hz)], slot, FRONT, MF_IN | flags, O_SHELL)
            for (a, y0, b, y1) in sorted(w for w in windows if w[1] < yb and ya < w[3]):
                piece(x, a, ya, yb)
                piece(a, b, ya, min(yb, y0))
                piece(a, b, max(ya, y1), yb)
                x = b
            piece(x, hx, ya, yb)

    def side_walls(self, hx, z0, hz, bands, flags=0):
        """The left and right walls from z0 (toward the camera: behind it, so that the view never sees round their ends) to
        CORNER behind the back wall. A side wall that ended exactly at hz shared the corner's line with the ends of the back
        wall's bands, which are cut at other heights: the same line cut into pixels twice, and here and there a pixel of the
        clear between the two (a dot of the upper wall's colour on the panelling; beside a window, of the sky)."""
        zb = hz + CORNER
        for (ya, yb, slot) in bands:
            self.quad([(-hx, ya, z0), (-hx, yb, z0), (-hx, yb, zb), (-hx, ya, zb)], slot, RIGHT, MF_BACK | MF_IN | flags, O_SHELL)
            self.quad([(hx, ya, zb), (hx, yb, zb), (hx, yb, z0), (hx, ya, z0)], slot, LEFT, MF_BACK | MF_IN | flags, O_SHELL)

    def floor(self, hx, z0, hz, slot, flags=0):
        """The floor from z0 back to the wall (nearer than z0 the clear's lower half is the floor: Room.floor_c)."""
        self.quad([(-hx, 0, z0), (-hx, 0, hz), (hx, 0, hz), (hx, 0, z0)], slot, UP, MF_BACK | MF_IN | flags, O_SHELL)


class Room:
    def __init__(self, name, hx, hz, title):
        self.name, self.title = name, title
        self.hx, self.hz = hx, hz
        self.mesh = Mesh(name)
        self.cams = []      # (px, py, pz, ty, tz, x0, x1, z0, z1, follow)
        self.uses = []      # (kind, arg, x, z, r, sx, sz, label, ly, flags); a U_LOOK's arg is its key in stwords.LOOKS
        self.crew = []      # (crew, x, z, yaw, cond)
        self.ceil_c, self.floor_c = (M_ROAD, 0), (M_ROAD, 1)     # (slot, level) of the clear behind the polygons: the picture's top half and its bottom half
        self.zmin = ZMIN
        self.top = H        # the ceiling's height (above it the clear's upper colour shows)
        self.scheme = 'std' # the room's colours: a key of SCHEMES
        self.windows = []   # (x0, y0, x1, y1): holes in the back wall (z = hz) where the sky shows
        self.sky = (0, 0)   # the part of the sky (stsky.py) its windows show: the screen's pixel (x, y) shows the sky's (x + ox, y + oy)
        self.ship = None    # (x, y, z, yaw, scale): the pilot's own Arwing stands here, in its paint (scale 256 = its size in the city)

    def cam(self, px, py, pz, ty, tz, x0, x1, z0, z1, follow=0):
        """A camera node: at (px, py, pz), looking at height ty, depth tz; it holds the walker while he is inside x0..x1,
        z0..z1. follow (0..256): the camera's x goes this share of the way with the walker's distance from the region's middle."""
        self.cams.append((px, py, pz, ty, tz, x0, x1, z0, z1, follow))

    def use(self, kind, arg, x, z, r, label='', ly=700, sx=0, sz=0, flags=0):
        self.uses.append((kind, arg, int(x), int(z), r, int(sx), int(sz), label, ly, flags))

    def term(self, t, x, z, label, r=240, ly=560):
        """A terminal: A inside the square of half-side r round (x, z) opens it; its name hangs at height ly."""
        self.use(U_TERM, t, x, z, r, label=label, ly=ly)

    def look(self, key, x, z, r=240, ly=420):
        """Something to look at (stwords.LOOKS[key]): A within r of (x, z) reads it; a small mark hangs at height ly (0: none)."""
        assert key in W.LOOKS, key
        self.uses.append((U_LOOK, key, int(x), int(z), r, 0, 0, W.LOOKS[key][0], ly, 0))

    def window(self, x0, y0, x1, y1):
        """A hole in the back wall where the sky shows. Call before the back wall is built (Mesh.back_wall takes room.windows)."""
        self.windows.append((x0, y0, x1, y1))

    def person(self, crew, x, z, yaw=32768, cond=0):
        """A crew member stands here while cond holds (a stwords condition: 0 always). Two places for one crew member need
        conditions that never hold together. yaw: 0 faces away from the camera (+z), 32768 faces it."""
        self.crew.append((crew, int(x), int(z), yaw & 0xffff, cond))


# use kinds (station.h U_*)
U_DOOR, U_TALK, U_TERM, U_PAD, U_LOOK = 1, 2, 3, 4, 5
# terminals (station.h T_*)
(T_NONE, T_BRIEF, T_CONTRACT, T_TRAVEL, T_SHOP, T_PAINT, T_MAP, T_TROPHY, T_COMMS, T_MSGS, T_RECAP, T_LOG, T_QUICK, T_EVA,
 T_FILES) = range(15)
# rooms (station.h R_*)
HANGAR, HUB, OPS, WORKSHOP, NAV, LOUNGE, TROPHY, COMMS, QUARTERS, DECK = range(10)
CREW = {'ROOK': 1, 'PIP': 2, 'NOVA': 3, 'DUSTY': 4, 'QUILL': 5, 'JUNO': 6, 'KESTREL': 7, 'SABLE': 8}

# ---- colours ----
BASE = [(11, 17, 28), (7, 7, 10), (19, 19, 18), (6, 17, 7), (21, 17, 12), (20, 20, 21), (8, 15, 25), (23, 10, 8), (5, 21, 20),
        (27, 25, 18), (12, 13, 17), (5, 10, 29), (31, 27, 4), (28, 28, 29), (31, 14, 3), (31, 6, 11)]     # the city's materials, 5 bits a channel


def ramp(rgb, lo=0.44, hi=1.0):
    """Four shades of one colour (8 bits a channel), dark to light: the renderer's light levels 0..3."""
    return tuple(tuple(min(255, int(round(c * (lo + (hi - lo) * k / 3)))) for c in rgb) for k in range(4))


STD = {m: ramp(tuple(c * 255 // 31 for c in BASE[m])) for m in range(16)}
# a scheme: {slot: (level 0, level 1, level 2, level 3)}, each an (r, g, b) of 8 bits; slots left out are STD's. The build
# takes the nearest colour Payback's palette has (greys, browns, tans, reds, pinks, peach, oranges, yellows, greens, blues,
# navy; no cyan or teal, and purple only as a few hard magentas), so pick from those families.
SCHEMES = {'std': STD}


def scheme(name, **slots):
    """SCHEMES[name] = STD with these slots replaced: scheme('ops', s1=ramp((40, 50, 80)), s5=((...), (...), (...), (...)))."""
    SCHEMES[name] = dict(STD)
    SCHEMES[name].update({int(k[1:]): tuple(tuple(c) for c in v) for k, v in slots.items()})
    return name


class Slots:
    """A scheme by names: c = Slots('ops', wall=(40, 50, 80), lamp=(four colours, levels 0..3), ...); c.wall is the slot's
    number. A colour is one (r, g, b), shaded by ramp, or four of them (the levels 0..3 chosen one by one)."""
    def __init__(self, name, **named):
        assert len(named) <= 16, '%s: %d colours' % (name, len(named))
        self.name = name
        self.names = list(named)
        slots = {}
        for i, (k, v) in enumerate(named.items()):
            setattr(self, k, i)
            slots[i] = tuple(tuple(c) for c in v) if isinstance(v[0], (tuple, list)) else ramp(v)
            assert len(slots[i]) == 4
        SCHEMES[name] = dict(STD)
        SCHEMES[name].update(slots)


ZMIN = -500                          # the stage's (a room may set its own)


# ---- the stage every room but the hub is built on ----
# The camera stands at CAM, a little above head height, and looks slightly down. The pilot walks the lane ZF..ZB (59 pixels
# tall at its front, 45 at its back); the furniture's fronts stand on FL and the crew just before that line, in the gaps
# (41 pixels); the way out is a notch in the front edge, between two kerbs, with lamps along it.
CAM_Y, CAM_Z, LOOK_Y, LOOK_Z = 520, -1100, 240, 0
ZF = -420                            # the lane's front
FL = -40                             # the furniture's fronts
ZB = FL - BODY                       # the lane's back
ZC = FL - 20                         # where the crew stand
UZ = FL - 90                         # where a thing on the furniture line is used from (its square's middle)
NOTCH = 96                           # the notch's half width (the pilot's middle)
RUG = FL - 75                        # a rug in the lane ends here: behind the pilot's heels at the lane's back, before the crew's toes
OUT = ZF - 44                        # he is through the way out once he is nearer than this
SIDE_Z0 = -700                       # the side walls start here (nearer, no picture ever shows them)
CORNER = 12                          # ... and end this far behind the back wall (a pixel and a half: Mesh.side_walls)


def follow_for(hx, depth=790, edge=85):
    """The follow (a multiple of 4) that keeps a pilot at a side wall about `edge` pixels from the picture's middle while
    he is `depth` from the camera (the lane's front)."""
    return max(0, min(252, 4 * int(math.ceil(64 * (1 - edge * depth / FOCAL / (hx - WALL))))))


def stage(name, title, hx, hz, top=H):
    r = Room(name, hx, hz, title)
    r.zmin, r.top = ZMIN, top
    r.cam(0, CAM_Y, CAM_Z, LOOK_Y, LOOK_Z, -hx, hx, -2000, hz, follow_for(hx))
    return r


RAIL = 40                            # the rail over the dado: a window that stands on it has it for a sill


def shell(r, wall, panel, skirt, dado=340, rail=None, margin=(260, 90), side=None):
    """The walls. On the back wall a skirting and the panelling up to the dado; above the dado the wall is the clear's own
    upper colour (Room.ceil_c is set to the wall's: no polygon, nothing to pay), but round each window, where a surround of
    wall (margin: its width beside the hole and over and under it) hides the slack of the sky's box (stationdraw.c's
    windows() fills the box round the hole's corners, grown to whole words across, and a row over and two under). The
    side walls in one piece each (in the panelling's colour, or side's); a rail or a strip of light over the dado (RAIL high: a window standing on it needs no
    sill and nothing under it). (Every polygon in view costs the game about the same, whatever its size: windows that go
    up past the picture's top and stand on the rail cost their two sides of surround and their frame's two jambs.)"""
    m = r.mesh
    m.back_wall(r.hx, r.hz, [(0, 40, skirt), (40, dado, panel)], r.windows)
    m.cuts = sorted(set(m.cuts) | {dado})               # (a patch that crosses the dado is cut there: Mesh.on_wall)
    r.ceil_c = (wall, 1)                                 # (the back wall faces the camera: light level 1)
    rail_top = dado + (RAIL if rail is not None else 0)
    for (x0, y0, x1, y1) in r.windows:
        if y1 <= dado or margin is None:              # (None: the window's frame is wide enough to hide the slack itself)
            continue
        mx, my = margin
        a, b, lo, hi = max(-r.hx, x0 - mx), min(r.hx, x1 + mx), dado, min(r.top, y1 + my)
        under = (x0, x1, lo, y0) if y0 > rail_top else (0, 0, 0, 0)
        for (u0, u1, v0, v1) in ((a, x0, lo, hi), (x1, b, lo, hi), under, (x0, x1, min(hi, y1), hi)):
            if u1 > u0 and v1 > v0:
                m.quad([(u0, v0, r.hz), (u0, v1, r.hz), (u1, v1, r.hz), (u1, v0, r.hz)], wall, FRONT, MF_IN, O_SHELL)
    m.side_walls(r.hx, SIDE_Z0, r.hz, [(0, r.top, panel if side is None else side)])
    if rail is not None:
        slot, fl = _sf(rail)
        x = -r.hx
        for (a, y0, b, y1) in sorted(w for w in r.windows if w[1] < rail_top) + [(r.hx, 0, r.hx, 0)]:
            if a > x:
                m.on_wall(x, a, dado, rail_top, slot, fl)
            x = b


def window_frame(r, slot, t=24, mullions=(), bars=(), top=True, sill=True, which=-1, flags=0):
    """The frame round a window (bars of width t on the wall beside the hole) and its mullions across the glass. A window
    that goes up past the picture needs no top (top=False); one that stands on the rail needs no sill (sill=False)."""
    x0, y0, x1, y1 = r.windows[which]
    m = r.mesh
    if sill:
        m.on_wall(x0 - t, x1 + t, y0 - t, y0, slot, flags)
    if top:
        m.on_wall(x0 - t, x1 + t, y1, y1 + t, slot, flags)
    m.on_wall(x0 - t, x0, y0, y1, slot, flags)
    m.on_wall(x1, x1 + t, y0, y1, slot, flags)
    for x in mullions:
        m.on_wall(x - t // 3, x + t // 3, y0, y1, slot, flags)
    for y in bars:
        m.on_wall(x0, x1, y - t // 3, y + t // 3, slot, flags)


def aim(r, sky_xy, at=(0.5, 0.5), which=0, walker_x=0):
    """The Room.sky that shows the sky picture's point sky_xy at the share `at` (across, down) of a window (the part of it
    on the screen) as the camera shows it while the pilot stands at walker_x. (The sky stands still on the screen: the
    window slides over it as the camera follows the pilot.)"""
    x0, y0, x1, y1 = r.windows[which]
    cam = cam_at(r.cams[0], (walker_x, 0, 0))
    pts = [screen(project(q, cam)) for q in ((x0, y0, r.hz), (x0, y1, r.hz), (x1, y1, r.hz), (x1, y0, r.hz))]
    sx0, sx1 = max(0, min(p[0] for p in pts)), min(240, max(p[0] for p in pts))
    sy0, sy1 = max(0, min(p[1] for p in pts)), min(160, max(p[1] for p in pts))
    a = (sx0 + (sx1 - sx0) * at[0], sy0 + (sy1 - sy0) * at[1])
    return max(0, min(240, int(round(sky_xy[0] - a[0])))), max(0, min(SKY.H - 1, int(round(sky_xy[1] - a[1]))))


def front(r, apron, lamp, label='HUB', to=HUB):
    """The room's front edge: the kerbs (the pilot keeps to the lane), a dark apron under the 2D's bottom line, and the way
    out: the notch between the kerbs, a lit mat in it (nothing lies where the pilot's feet can be), the trigger, and where
    one arrives from `to` (well clear of it)."""
    m = r.mesh
    m.block(-r.hx - 200, OUT - 600, -NOTCH - BODY, ZF - BODY)
    m.block(NOTCH + BODY, OUT - 600, r.hx + 200, ZF - BODY)
    a = NOTCH + 60
    m.floor_mark(-r.hx, r.hx, -760, ZF - 60, apron)
    m.floor_mark(-a, a, -760, OUT - 70, lamp, G, O_TOP)
    r.use(U_DOOR, to, 0, OUT - 100, 100, label=label, ly=40, sx=0, sz=-300)


def furniture(r):
    """The pilot's side of the furniture line: he cannot pass it anywhere."""
    r.mesh.block(-r.hx - 200, FL, r.hx + 200, r.hz + 200)


D = 170                              # how deep the furniture on the line is: all of it the same (Mesh.group says why)


def console(m, x0, x1, body, top, screen, z0=FL, h1=330, h2=470, d1=110, d=D, strip=None, flat=False):
    """A desk console: an upright front (a lit strip across it if asked), a lit screen sloping up to the back (flat: up to
    d1, then a narrow top: one face more)."""
    if strip is not None:
        m.wall_mark(x0 + 24, x1 - 24, 150, 172, z0 - 4, strip, G)
    if flat:
        prof = [(z0, 0), (z0, h1), (z0 + d1, h2), (z0 + d, h2), (z0 + d, 0)]
        m.xprism(prof, x0, x1, [body, (screen, G), top, None, None], body, body)
    else:
        prof = [(z0, 0), (z0, h1), (z0 + d, h2), (z0 + d, 0)]
        m.xprism(prof, x0, x1, [body, (screen, G), None, None], body, body)


def tube(m, p, q, w, slot, cap=None):
    """A square bar from p to q, w thick (a leg, a rail, a telescope)."""
    d = [q[i] - p[i] for i in range(3)]
    k = math.sqrt(sum(v * v for v in d))
    d = [v / k for v in d]
    a = (d[2], 0.0, -d[0]) if abs(d[0]) + abs(d[2]) > 1e-6 else (1.0, 0.0, 0.0)
    k = math.sqrt(sum(v * v for v in a))
    a = [v / k for v in a]
    b = (d[1] * a[2] - d[2] * a[1], d[2] * a[0] - d[0] * a[2], d[0] * a[1] - d[1] * a[0])
    ring = lambda c: [tuple(int(round(c[i] + (sa * a[i] + sb * b[i]) * w / 2)) for i in range(3))
                      for sa, sb in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    m.hull(ring(p), ring(q), slot, cap, cap)


def ngon(cx, cz, rad, n=6, turn=0.5):
    """The plan of a pot, an urn, a drum: n corners round (cx, cz), one edge or one corner toward the camera."""
    return [(cx + rad * math.cos((i + turn) * 2 * math.pi / n), cz + rad * math.sin((i + turn) * 2 * math.pi / n)) for i in range(n)]


def build_rooms():
    rooms = {}
    for k, f in ((HUB, hub), (OPS, ops), (WORKSHOP, workshop), (NAV, nav), (LOUNGE, lounge), (TROPHY, trophy), (COMMS, comms),
                 (QUARTERS, quarters), (DECK, deck)):
        rooms[k] = f()
    return rooms


LAMP = (255, 238, 90)                # the lamps of every way out
MOON, GATE = SKY.MOON_AT, SKY.GATE_AT    # where the sky's picture has the moon and the far light (aim)
# the rooms' own colours, as the hub's doors wear them
DOOR_C = {OPS: (189, 197, 246), WORKSHOP: (255, 131, 0), NAV: (41, 90, 222), LOUNGE: (205, 49, 49), TROPHY: (255, 213, 65),
          COMMS: (65, 205, 65), QUARTERS: (238, 156, 148)}


def hub():
    """The hub, a tall concourse: seven doors in the bays between its piers, each in its room's colour, one long window
    over them all (the world turning below, its night side and the city's lights at the east end), the hangar's door in the
    west end and the lift in the east end, and Sable's bay in the middle: her console, her desk. (The hub is the dearest
    room to draw: tall polygons cost the renderer by their rows. The piers are flat and stop under the window, which runs
    on unbroken over them.)"""
    c = Slots('hub', pier=(213, 213, 205), wall=(98, 107, 140), floor=(156, 156, 156), dark=(49, 49, 57), ops=DOOR_C[OPS],
              shop=DOOR_C[WORKSHOP], nav=DOOR_C[NAV], rest=DOOR_C[LOUNGE], hall=DOOR_C[TROPHY], comms=DOOR_C[COMMS],
              bunks=DOOR_C[QUARTERS], cream=(255, 255, 222), wood=(164, 115, 74), green=(41, 131, 49), screen=(98, 131, 230),
              steel=(131, 139, 164))
    hx, hz, top = 2460, 160, 1000
    py, pz, ty = 450, -1100, 295          # the camera: lower and more level than the rooms', for the height of the hall
    zf, pier = -360, 20                   # the lane's front; the piers' fronts
    zb = pier - BODY                      # the lane's back
    r = Room('HUB', hx, hz, 'FOX STATION')
    r.zmin, r.top, r.scheme = zf, top, c.name
    r.ceil_c, r.floor_c = (c.wall, 0), (c.floor, 3)
    r.window(-2260, 700, 2260, top)
    r.sky = (240, 196)
    m = r.mesh
    m.back_wall(hx, hz, [(0, 700, c.wall)], r.windows)
    m.on_wall(-hx, hx, 690, 716, c.steel)                 # (the window's sill: it covers the sky box's two rows of slack)
    m.side_walls(hx, SIDE_Z0, hz, [(0, top, c.pier)])
    # three cameras that go along with him: the middle one and one for each end, which lead a little more
    r.cam(0, py, pz, ty, 0, -800, 800, -2000, hz, 208)
    r.cam(-1337, py, pz, ty, 0, -hx, -800, -2000, hz, 212)
    r.cam(1337, py, pz, ty, 0, 800, hx, -2000, hz, 212)
    m.floor_mark(-hx, hx, -760, zf - 60, c.dark)
    # what stands before the piers is built before them (Mesh.group): Sable's console, her desk (seals, sweets, the bell),
    # the lockers, the fern, a bench under the windows
    console(m, -120, 100, c.dark, c.steel, c.screen, z0=-60, d=110)     # (shallow: its screen's far edge sorts before the pier)
    m.box(520, 700, 0, 250, -60, 10, top=c.wood, front=c.dark, side=c.dark)
    m.wall_mark(545, 580, 250, 290, -40, c.hall)
    m.wall_mark(600, 630, 250, 266, -45, c.cream)
    m.wall_mark(650, 680, 250, 300, -40, c.bunks)
    for x in (-1834, -1766):
        m.wall_mark(x - 5, x + 5, 20, 510, -64, c.dark)
    m.box(-1900, -1700, 0, 520, -60, pier, top=c.steel, front=c.steel, side=c.steel)
    m.yprism(ngon(-1240, -20, 52, 4), 0, 110, c.wood, None, c.dark, taper=1.25)
    for (dx, dy, dz) in ((-120, 250, 10), (110, 270, 20), (-20, 340, -40)):
        m.poly([(-1240 - dz * 0.3, 105, -20 - dx * 0.2), (-1240 + dz * 0.3, 105, -20 + dx * 0.2), (-1240 + dx, 105 + dy, -20 + dz)],
               c.green, None, MF_TWO)
    m.box(1720, 1880, 0, 120, -60, pier, top=c.wood, front=c.dark, side=c.dark)
    # the piers: flat, up to the window's sill
    for (x0, x1) in ((-2460, -2260), (-1900, -1700), (-1340, -1140), (-780, -580), (-220, -140), (700, 780), (1140, 1340),
                     (1700, 1900), (2260, 2460)):
        m.wall_mark(x0, x1, 0, 700, pier, c.pier, 0, O_PROP)
    # the doors: a dark leaf, a lit frame and a mat in the room's colour
    doors = ((-2080, OPS, c.ops, 'OPS'), (-1520, WORKSHOP, c.shop, 'SHOP'), (-960, NAV, c.nav, 'NAV'), (-400, LOUNGE, c.rest, 'REST'),
             (960, TROPHY, c.hall, 'HALL'), (1520, COMMS, c.comms, 'COMMS'), (2080, QUARTERS, c.bunks, 'BUNKS'))
    for (x, to, col, label) in doors:           # (the lit frame is one panel, the leaf drawn over it: two polygons, not four)
        m.wall_mark(x - 150, x + 150, 0, 570, hz - LAYER, col, G)
        m.wall_mark(x - 120, x + 120, 0, 540, hz - 2 * LAYER, c.dark, 0, O_TOP)
        r.use(U_DOOR, to, x, zb + 60 + 52, 52, label=label, ly=620, sx=x, sz=-230)
    # the ends: the hangar's door (west) and the lift (east), each with its mat
    for (sx, to, col, label) in ((-1, HANGAR, c.hall, 'HANGAR'), (1, DECK, c.ops, 'DECK')):
        x = sx * (hx - LAYER)
        m.side_mark(x, -340, -100, 0, 600, c.dark)
        m.side_mark(x, -370, -340, 0, 630, col, G)
        m.side_mark(x, -100, -70, 0, 630, col, G)
        m.side_mark(x, -340, -100, 600, 630, col, G)
        m.floor_mark(min(sx * hx, sx * (hx - 240)), max(sx * hx, sx * (hx - 240)), -340, pier, col)
        r.use(U_DOOR, to, sx * hx, -220, 180, label=label, ly=700, sx=sx * (hx - 440), sz=-230)
    # Sable's bay: a dark panel with the station's mark behind her
    m.on_wall(40, 540, 0, 690, c.dark)
    m.poly([(290 + 90 * math.cos(i * math.pi / 3), 600 + 90 * math.sin(i * math.pi / 3), hz - 2 * LAYER) for i in range(6)],
           c.shop, FRONT, G, O_TOP)
    r.person(W.SABLE, 290, -40)
    r.term(T_FILES, -10, -170, 'CREW FILES', r=124, ly=700)        # (over the doors' names: REST's ran into it)
    r.look('hub_desk', 640, -170, r=100, ly=380)
    # on the piers: the directory (a line in each room's colour) and the roster
    r.look('hub_lockers', -1800, -170, r=100, ly=600)
    r.look('hub_plant', -1240, -170, r=100, ly=440)
    m.wall_mark(-760, -600, 330, 640, pier - 4, c.dark)
    for i, col in enumerate((c.ops, c.shop, c.nav, c.rest, c.hall, c.comms, c.bunks)):
        m.wall_mark(-740, -620, 590 - 38 * i, 612 - 38 * i, pier - 8, col, G, O_TOP)
    r.look('hub_sign', -680, -90, r=100, ly=700)
    m.wall_mark(1170, 1310, 300, 580, pier - 4, c.cream, G)
    for i in range(3):
        m.wall_mark(1190, 1290 - 20 * (i % 2), 520 - 70 * i, 532 - 70 * i, pier - 8, c.dark, 0, O_TOP)
    r.look('hub_roster', 1240, -90, r=100, ly=640)
    r.look('hub_window', 1800, -170, r=100, ly=700)           # (under the row of the room's name and the credits, as every mark)
    # where he cannot go: the piers, each with what stands before it
    for (x0, x1, z0) in ((-hx - 200, -2260, pier), (-1900, -1700, -60), (-1340, -1140, -80), (-780, -580, pier), (-220, 130, -60),
                         (130, 450, pier), (450, 780, -60), (1140, 1340, pier), (1700, 1900, -60), (2260, hx + 200, pier)):
        m.block(x0, z0, x1, hz + 200)
    return r


def ops():
    """Ops, the command room: navy over steel panelling, the wall map with its red pins over a clear stretch of floor,
    the lit briefing table, the tea urn, the commander's chair, a tall window on the far light."""
    c = Slots('ops', wall=(0, 38, 118), panel=(170, 170, 180), floor=(74, 82, 106), dark=(41, 41, 49), lamp=LAMP,
              glass=(189, 197, 246), screen=(74, 115, 222), paper=(255, 246, 205), land=(205, 172, 115), red=(230, 0, 0),
              brass=(205, 172, 57), frame=(120, 120, 130), chair=(139, 32, 32), rail=(131, 156, 230), body=(49, 57, 90))
    hx, hz = 1500, 600
    r = stage('OPS', 'OPS', hx, hz)
    r.scheme = c.name
    r.floor_c = (c.floor, 3)
    r.window(450, 340 + RAIL, 1010, H)
    r.sky = aim(r, GATE, (0.3, 0.55))
    shell(r, c.wall, c.panel, c.dark, rail=(c.rail, G))
    window_frame(r, c.frame, t=28, mullions=(730,), top=False, sill=False)
    front(r, c.dark, c.lamp)
    furniture(r)
    m = r.mesh
    # the wall map: its frame, the paper, the land, a pin for every core taken
    m.on_wall(-364, 324, 406, 904, c.frame)
    m.on_wall(-340, 300, 430, 880, c.paper, G, 2)
    for (x, y, w, h) in ((-300, 600, 230, 230), (-30, 470, 180, 310), (180, 560, 100, 250)):
        m.on_wall(x, x + w, y, y + h, c.land, G, 3)
    for (x, y) in ((-200, 700), (30, 660), (90, 520), (220, 740)):
        m.on_wall(x, x + 30, y, y + 30, c.red, G, 4)
    # the furniture line, west to east: the contracts console, the tea table and its urn, (the map's clear floor),
    # the lit briefing table with its alarm light and brass plate, the commander's chair, the travel console
    console(m, -1160, -920, c.body, c.panel, c.screen)
    m.box(-850, -670, 0, 280, FL, FL + D, top=c.panel, front=c.body, side=c.body)
    m.yprism(ngon(-760, FL + 75, 60, 4), 280, 450, c.brass, None, c.dark, taper=0.62)
    m.box(330, 650, 0, 270, FL, FL + D, top=(c.glass, G), front=c.dark, side=c.dark)
    m.box(400, 440, 270, 300, FL + 60, FL + 100, top=(c.red, G), front=(c.red, G))
    m.floor_mark(520, 600, FL + 80, FL + 150, c.brass, 0, O_MARK, y=271)
    m.box(730, 870, 0, 170, FL + 10, FL + D - 30, top=c.chair, front=c.chair, side=c.chair)
    m.box(730, 870, 170, 480, FL + D - 30, FL + D, top=c.chair, front=c.chair, side=c.chair)
    console(m, 930, 1170, c.body, c.panel, c.screen)
    r.person(W.ROOK, -420, ZC, cond=W.NOT(W.FF))
    r.term(T_CONTRACT, -1040, UZ, 'CONTRACTS', r=124, ly=600)
    r.term(T_TRAVEL, 1050, UZ, 'TRAVEL', r=124, ly=600)
    r.term(T_BRIEF, 490, UZ, 'BRIEFING', r=160, ly=370)             # (on the panelling under the strip of light: over it the planet and the map's paper pass behind the name)
    r.look('ops_tea', -760, UZ, r=100, ly=520)
    r.look('ops_chair', 800, UZ, r=100, ly=580)
    r.look('ops_wall', 40, UZ, r=140, ly=670)
    return r


def workshop():
    """The workshop, the biggest room: warm tan over grey, the pilot's own Arwing on its service stand behind the hazard
    stripes, Pip's bench and tool board, his pit pass in its frame, the paint console; Dusty's place before the ship."""
    c = Slots('workshop', wall=(213, 172, 123), panel=(172, 172, 172), floor=(140, 131, 115), dark=(57, 49, 41), lamp=LAMP,
              orange=(255, 131, 0), yellow=(255, 213, 65), black=(41, 41, 41), red=(197, 49, 24), amber=(255, 180, 65),
              paper=(255, 246, 205), board=(123, 123, 123), steel=(197, 197, 197), blue=(74, 115, 222), frame=(110, 90, 70))
    hx, hz = 1700, 1020
    r = stage('WORKSHOP', 'WORKSHOP', hx, hz)
    r.scheme = c.name
    r.floor_c = (c.floor, 3)
    r.window(-1060, 340 + RAIL, -300, H)
    r.sky = aim(r, (112, 150), (0.5, 0.62))
    shell(r, c.wall, c.panel, c.dark, rail=c.orange)
    window_frame(r, c.frame, t=28, mullions=(-680,), top=False, sill=False)
    front(r, c.dark, c.lamp)
    furniture(r)
    m = r.mesh
    console(m, -1350, -1130, c.dark, c.steel, c.amber)
    # Pip's bench and the board over it: an outline painted under every tool, and three of them empty
    for (x, y, w, h, col) in ((-1065, 470, 36, 140, c.paper), (-1010, 540, 90, 44, c.red), (-1000, 400, 70, 34, c.paper),
                              (-900, 450, 34, 150, c.paper)):
        m.wall_mark(x, x + w, y, y + h, FL + D - 24, col, G if col == c.paper else 0)
    m.box(-1090, -830, 0, 260, FL, FL + D - 20, top=c.steel, front=c.frame, side=c.frame)
    m.wall_mark(-1090, -830, 260, 660, FL + D - 20, c.board, 0, O_PROP)
    # the pillar with the pit pass on it (the photo of a much smaller Pip)
    m.wall_mark(-130, -10, 380, 550, FL - 4, c.paper, G)
    m.wall_mark(-110, -55, 450, 530, FL - 8, c.orange, 0, O_TOP)
    m.box(-170, 30, 0, 640, FL, FL + D, front=c.steel, side=c.steel)
    # the paint drums by the paint console, the console
    m.yprism(ngon(1040, FL + 85, 62), 0, 220, c.orange, None, c.dark)
    console(m, 1140, 1360, c.dark, c.steel, c.blue)
    # the service stand behind the line, its hazard stripes, the ship turned three quarters to the room
    for i in range(3):
        x = 150 + 280 * i
        m.poly([(x, 0, -4), (x + 60, 60, -4), (x + 160, 60, -4), (x + 100, 0, -4)], c.black, FRONT, 0, O_MARK)
    m.box(60, 960, 0, 60, 0, hz - 40, top=c.board, front=c.yellow, side=c.yellow)
    r.ship = (520, 60 + 85 * 320 // 256, 390, 40768, 320)
    r.person(W.PIP, -500, ZC)
    r.person(W.DUSTY, 800, ZC, cond=W.CUR(6))
    r.term(T_SHOP, -1240, UZ, 'UPGRADES', r=120, ly=600)
    r.term(T_PAINT, 1250, UZ, 'PAINT', r=112, ly=600)
    r.look('ws_bench', -960, UZ, r=100, ly=670)               # (720 put its mark in the room's name)
    r.look('ws_pass', -70, UZ, r=100, ly=640)
    r.look('ws_arwing', 350, UZ, r=140, ly=330)
    return r


def nav():
    """Nav: dark and blue, the glowing chart table and its globe of light, star charts and paper charts, the brass harbour
    lamp before the tall window (the moon in it)."""
    c = Slots('nav', wall=(0, 32, 98), panel=(74, 90, 140), floor=(57, 65, 90), dark=(24, 28, 49), lamp=LAMP,
              glow=(213, 222, 255), paper=(255, 246, 205), brass=(205, 172, 57), blue=(74, 115, 222), wood=(98, 65, 49),
              frame=(131, 139, 164), red=(197, 49, 24))
    hx, hz = 1400, 600
    r = stage('NAV', 'NAV', hx, hz)
    r.scheme = c.name
    r.floor_c = (c.floor, 3)
    r.window(600, 340 + RAIL, 960, H)
    r.sky = aim(r, MOON, (0.5, 0.36), walker_x=700)
    shell(r, c.wall, c.panel, c.dark, rail=(c.blue, G))
    window_frame(r, c.frame, t=28, bars=(690,), top=False, sill=False)
    front(r, c.dark, c.lamp)
    furniture(r)
    m = r.mesh
    # the paper charts over the chart desk
    console(m, -940, -700, c.wood, c.wood, c.paper, h1=280, h2=400, d1=130)
    for (x, y, w, h) in ((-1040, 500, 200, 260), (-800, 420, 170, 190)):
        m.on_wall(x, x + w, y, y + h, c.paper, G)
    for (x, y, w, h) in ((-1010, 640, 130, 8), (-770, 520, 110, 8)):
        m.on_wall(x, x + w, y, y + h, c.blue, 0, 2)
    # the star chart on the wall, the chart table under it and its globe of light
    m.on_wall(-110, 470, 400, 880, c.dark)
    for (x, y, s) in ((-40, 800, 16), (60, 700, 24), (300, 640, 24), (120, 520, 16), (400, 790, 16)):
        m.on_wall(x, x + s, y, y + s, c.glow, G, 2)
    m.poly([(240 + 95 * math.cos(i * math.pi / 3), 400 + 95 * math.sin(i * math.pi / 3), FL + 100) for i in range(6)], c.blue, FRONT,
           G | MF_TWO)
    m.box(20, 460, 0, 250, FL, FL + D + 30, top=(c.glow, G), front=c.panel, side=c.panel)
    # the harbour lamp on its stand, before the window; a case of chart rolls
    m.yprism(ngon(780, FL + 60, 40, 4, 0), 300, 400, (c.lamp, G), None, None)
    m.yprism(ngon(780, FL + 60, 50, 4, 0), 400, 450, c.brass, None, c.brass, taper=0.3)
    m.box(730, 830, 0, 300, FL, FL + D, top=c.wood, front=c.wood, side=c.wood)
    for i, col in enumerate((c.paper, c.blue, c.paper)):
        m.wall_mark(985 + 50 * i, 1020 + 50 * i, 250, 390, FL - 4, col)
    m.box(950, 1170, 0, 420, FL, FL + D, top=c.wood, front=c.wood, side=c.wood)
    # the lit chart board behind Nova
    m.wall_mark(-470, -400, 200, 330, 126, c.blue)
    m.wall_mark(-360, -330, 240, 270, 126, c.red, G)
    m.box(-530, -250, 60, 560, 130, 150, top=c.frame, front=(c.glow, G), side=c.frame)
    r.person(W.NOVA, -390, ZC)
    r.term(T_MAP, 240, UZ, 'HOLO MAP', r=180, ly=560)
    r.look('nav_charts', -820, UZ, r=112, ly=560)
    r.look('nav_lamp', 780, UZ, r=100, ly=540)
    return r


def lounge():
    """The lounge: warm red over tan, the long window with the world filling half of it, the couch under the rally plate,
    the bet board, the snack shelf, a lamp."""
    c = Slots('lounge', wall=(180, 60, 49), panel=(222, 189, 148), floor=(131, 90, 65), dark=(65, 41, 33), lamp=LAMP,
              leather=(49, 98, 65), cream=(255, 246, 205), rug=(139, 32, 32), yellow=(255, 213, 65), black=(33, 33, 33),
              green=(24, 82, 41), wood=(110, 74, 49), amber=(255, 180, 65), red=(230, 0, 0), frame=(82, 57, 41))
    hx, hz = 1500, 700
    r = stage('LOUNGE', 'LOUNGE', hx, hz)
    r.scheme = c.name
    r.floor_c = (c.floor, 3)
    r.window(-580, 340 + RAIL, 290, 880)
    r.sky = aim(r, (150, 147), (0.5, 0.5))
    shell(r, c.wall, c.panel, c.dark, rail=c.frame)
    window_frame(r, c.frame, mullions=(-290, 0), sill=False)
    front(r, c.dark, c.lamp)
    furniture(r)
    m = r.mesh
    m.floor_mark(300, 940, -390, RUG, c.rug)
    m.on_wall(90, 124, 440, 462, c.cream)                    # (the nose print on the glass, at Pip's height)
    console(m, -1160, -920, c.dark, c.wood, c.amber)
    # the bet board
    for i in range(3):
        m.wall_mark(-810, -690 + 16 * (i % 2), 540 - 110 * i, 554 - 110 * i, FL + 16, c.cream, G)
    m.box(-830, -650, 0, 640, FL + 20, FL + 40, top=c.wood, front=c.green, side=c.wood)
    # the lamp, the couch (a cushioned seat, a high back), the plate over it (number seven) and the note under the plate
    m.yprism(ngon(320, FL + 68, 60, 4), 430, 520, (c.yellow, G), None, None, taper=0.5)
    m.wall_mark(312, 328, 0, 430, FL + 68, c.frame, 0, O_PROP)
    zs = FL + D - 60                                         # (the back's front: the seat and the arms end there)
    m.box(390, 440, 0, 240, FL, zs, top=c.leather, front=c.leather, left=c.leather)
    m.box(800, 850, 0, 240, FL, zs, top=c.leather, front=c.leather, right=c.leather, left=c.leather)
    m.box(440, 800, 0, 150, FL, zs, top=c.cream, front=c.leather)
    m.box(390, 850, 0, 360, zs, FL + D, top=c.leather, front=c.leather, side=c.leather)
    m.on_wall(520, 720, 480, 620, c.yellow, G)
    m.on_wall(590, 660, 580, 598, c.black, 0, 2)
    m.poly([(636, 580, hz - 2 * LAYER), (660, 580, hz - 2 * LAYER), (618, 500, hz - 2 * LAYER), (594, 500, hz - 2 * LAYER)], c.black,
           FRONT, 0, O_TOP)
    m.on_wall(600, 650, 438, 466, c.cream, G)
    # the snack shelf: one half full, the other empty
    for y in (180, 360):
        m.wall_mark(880, 1080, y, y + 16, FL - 4, c.wood)
    for (x, y, w, h, col) in ((895, 376, 30, 70, c.red), (935, 376, 34, 50, c.yellow)):
        m.wall_mark(x, x + w, y, y + h, FL - 4, col, G if col == c.yellow else 0)
    m.box(880, 1080, 0, 560, FL, FL + D, top=c.wood, front=c.dark, side=c.wood)
    r.person(W.DUSTY, -380, ZC, cond=W.NOT(W.CUR(6)))
    r.term(T_RECAP, -1040, UZ, 'RECAP', r=124, ly=600)
    r.look('lounge_bets', -740, UZ, r=100, ly=670)
    r.look('lounge_window', 60, UZ, r=120, ly=640)
    r.look('lounge_plate', 620, UZ, r=140, ly=640)            # (over the plate's top from the right end too, not over its 7)
    r.look('lounge_snacks', 980, UZ, r=112, ly=640)
    return r


def trophy():
    """The trophy hall: cream stone and gold light, the ledger on its lectern, a row of plinths (the first one waits), the
    medals' case, the stone from Real Park. (The wall's cream is one the screen's palette has among its tans at the back
    wall's light: a yellower cream came out an olive grey there, over tan panelling and beside tan side walls.)"""
    c = Slots('trophy', wall=(255, 225, 190), panel=(205, 180, 131), floor=(180, 164, 131), dark=(90, 74, 57), lamp=LAMP,
              gold=(255, 213, 65), hang=(123, 24, 24), red=(164, 41, 41), stone=(148, 148, 139), wood=(123, 82, 57),
              paper=(255, 255, 238), glass=(213, 222, 255), black=(41, 41, 41))
    hx, hz = 1200, 600
    r = stage('TROPHIES', 'TROPHY HALL', hx, hz)
    r.scheme = c.name
    r.floor_c = (c.floor, 3)
    shell(r, c.wall, c.panel, c.dark, rail=(c.gold, G))
    front(r, c.dark, c.lamp)
    furniture(r)
    m = r.mesh
    m.floor_mark(-1060, 1060, -330, RUG, c.red)
    # gold light on the wall, and the hanging behind Quill
    for x in (-900, -200, 860):
        m.on_wall(x - 14, x + 14, 480, 860, c.gold, G)
    m.on_wall(-680, -360, 420, 800, c.hang)
    m.on_wall(-690, -350, 800, 822, c.gold, G)
    # the lectern and the ledger
    console(m, -960, -840, c.wood, c.wood, c.paper, h1=300, h2=400, d1=130)
    # the plinths: the first holds a card, the others a cup, the medals' board, a cup
    m.wall_mark(-90, -30, 280, 322, FL + 70, c.paper, G)
    for x in (150, 690):
        m.yprism(ngon(x, FL + 80, 28, 4), 280, 380, (c.gold, G), None, (c.gold, G), taper=1.6)
    for (x, y) in ((488, 340), (520, 350)):
        m.wall_mark(x, x + 18, y, y + 18, FL + 66, c.gold, G)
    m.wall_mark(470, 550, 280, 400, FL + 70, c.hang)
    for x in (-60, 150, 510, 690):
        m.yprism(ngon(x, FL + 80, 100, 4), 0, 280, c.panel, None, c.wall, taper=0.82)
    m.box(250, 410, 0, 300, FL, FL + D - 20, top=(c.glass, G), front=c.wood, side=c.wood)
    # the relic on its base, with its label
    m.wall_mark(850, 910, 14, 46, FL - 4, c.paper, G)
    m.yprism(ngon(880, FL + 85, 70, 5, 0.25), 60, 430, c.stone, None, c.stone, taper=0.55)
    m.box(790, 970, 0, 60, FL, FL + D, top=c.wood, front=c.wood, side=c.wood)
    r.person(W.QUILL, -520, ZC)
    r.term(T_TROPHY, 330, UZ, 'MEDALS', r=112, ly=460)
    r.look('hall_ledger', -900, UZ, r=100, ly=520)
    r.look('hall_first', -60, UZ, r=100, ly=440)
    r.look('hall_relic', 880, UZ, r=112, ly=540)
    return r


def comms():
    """Comms: dark green-grey, banks of green and amber screens, the two consoles, the board of birthday cards, the old
    radio with its taped dial, the brass bell from the El."""
    # (the floor an olive grey: a plain grey one is drawn in the very grey of Juno's slacks, and she stood on nothing)
    c = Slots('comms', wall=(41, 57, 49), panel=(82, 90, 82), floor=(123, 131, 106), dark=(33, 41, 33), lamp=LAMP,
              green=(65, 205, 65), amber=(255, 180, 65), brass=(205, 172, 57), cork=(172, 131, 82), paper=(255, 255, 238),
              red=(205, 49, 49), pink=(238, 156, 148), blue=(98, 131, 230), steel=(148, 148, 148), body=(57, 65, 57))
    hx, hz = 1500, 600
    r = stage('COMMS', 'COMMS', hx, hz)
    r.scheme = c.name
    r.floor_c = (c.floor, 3)
    shell(r, c.wall, c.panel, c.dark, rail=(c.green, G))
    front(r, c.dark, c.lamp)
    furniture(r)
    m = r.mesh
    # the bank of screens on the wall
    for (x, y, w, h, col) in ((-560, 640, 200, 160, c.green), (-330, 640, 200, 160, c.amber), (-80, 470, 300, 330, c.green),
                              (260, 640, 200, 160, c.green), (490, 640, 200, 160, c.amber)):
        m.on_wall(x, x + w, y, y + h, col, G)
    # the board of cards, by month
    for i, col in enumerate((c.paper, c.pink, c.blue, c.amber, c.paper, c.red)):
        x, y = -1080 + 62 * (i % 3), 500 - 140 * (i // 3)
        m.wall_mark(x, x + 42, y, y + 70, FL + D - 24, col, G if col == c.paper else 0)
    m.box(-1100, -900, 0, 200, FL, FL + D - 20, top=c.steel, front=c.body, side=c.body)
    m.box(-1100, -900, 200, 620, FL + D - 20, FL + D, top=c.cork, front=c.cork, side=c.cork)
    console(m, -820, -580, c.body, c.steel, c.green)
    console(m, 150, 510, c.body, c.steel, c.amber, h1=340, h2=500, d1=120)
    # the old radio, a cabinet on the floor: one dial taped in place
    m.wall_mark(672, 728, 357, 373, FL - 8, c.paper, G, O_TOP)
    m.poly([(700 + 34 * math.cos(i * math.pi / 3), 365 + 34 * math.sin(i * math.pi / 3), FL - 4) for i in range(6)], c.dark, FRONT,
           0, O_MARK)
    m.box(630, 770, 0, 430, FL, FL + D, top=c.steel, front=c.steel, side=c.body)
    # the bell, hung from its arm
    m.yprism(ngon(975, FL + 70, 62), 360, 500, c.brass, c.dark, c.brass, taper=0.35)
    m.box(950, 1060, 500, 520, FL + 60, FL + 80, top=c.steel, front=c.steel, side=c.steel)
    m.box(1040, 1060, 0, 500, FL + 60, FL + 80, front=c.steel, side=c.steel)
    r.person(W.JUNO, -260, ZC)
    r.term(T_MSGS, -700, UZ, 'MESSAGES', r=124, ly=600)
    r.term(T_COMMS, 330, UZ, 'COMMS', r=160, ly=460)                # (on the dark wall under the screens: cream on their amber did not read)
    r.look('comms_cards', -1000, UZ, r=112, ly=670)
    r.look('comms_dial', 700, UZ, r=100, ly=520)
    r.look('comms_bell', 1000, UZ, r=112, ly=600)
    return r


def quarters():
    """Kestrel's quarters: small and neat under a low ceiling, the log console, the desk of lap sheets, the shelf (the
    scarf at the back of it), the porthole, the bunk made tight. (The panelling's grey is near enough neutral to stay a grey
    at every light: a warmer one came out khaki on the left wall, beside the grey of the back wall.)"""
    c = Slots('quarters', wall=(213, 205, 189), panel=(180, 176, 170), floor=(139, 123, 106), dark=(74, 65, 57), lamp=LAMP,
              blanket=(139, 32, 32), sheet=(255, 255, 238), wood=(164, 115, 74), steel=(148, 148, 148), screen=(98, 131, 230),
              black=(24, 24, 24), blue=(41, 90, 222), yellow=(255, 213, 65))
    hx, hz = 1100, 530
    r = stage('QUARTERS', 'QUARTERS', hx, hz, top=1100)
    r.scheme = c.name
    r.floor_c = (c.floor, 3)
    r.window(20, 500, 260, 740)
    r.sky = aim(r, (150, 150), (0.5, 0.55), walker_x=140)
    shell(r, c.wall, c.panel, c.dark, rail=c.wood, margin=None)
    # the porthole: a square hole, its corners filled, in a steel plate wide enough to hide the sky box's slack (6 pixels)
    window_frame(r, c.steel, t=68)
    x0, y0, x1, y1 = r.windows[0]
    for (cx, cy, sx, sy) in ((x0, y0, 1, 1), (x1, y0, -1, 1), (x1, y1, -1, -1), (x0, y1, 1, -1)):
        r.mesh.poly([(cx, cy, hz - LAYER), (cx + 70 * sx, cy, hz - LAYER), (cx, cy + 70 * sy, hz - LAYER)], c.steel, FRONT, 0, O_MARK)
    front(r, c.dark, c.lamp)
    furniture(r)
    m = r.mesh
    console(m, -770, -550, c.dark, c.steel, c.screen, h1=300, h2=420, strip=c.yellow)
    # the desk of lap sheets
    for (x, z, w) in ((-510, FL + 20, 60), (-440, FL + 50, 60), (-400, FL + 10, 50)):
        m.floor_mark(x, x + w, z, z + 80, c.sheet, G, O_MARK, y=261)
    m.box(-530, -330, 0, 260, FL, FL + D, top=c.wood, front=c.wood, side=c.wood)
    # the shelf: books, and the scarf folded small at the back
    for y in (230, 460):
        m.wall_mark(-320, -140, y, y + 16, FL - 4, c.wood)
    for (x, y, w, h, col) in ((-305, 476, 26, 120, c.blue), (-275, 476, 22, 100, c.blanket), (-248, 476, 28, 130, c.yellow),
                              (-200, 246, 46, 26, c.black), (-300, 246, 60, 90, c.steel)):
        m.wall_mark(x, x + w, y, y + h, FL - 4, col)
    m.box(-320, -140, 0, 700, FL, FL + D, top=c.wood, front=c.dark, side=c.wood)
    # the bunk
    m.box(780, 860, 170, 205, FL + 30, FL + 200, top=c.sheet, front=c.sheet, side=c.sheet)
    m.box(430, 860, 110, 170, FL, FL + 230, top=c.blanket, front=c.sheet, side=c.sheet)
    m.box(430, 860, 0, 110, FL, FL + 230, front=c.wood, side=c.wood)
    m.box(860, 880, 0, 330, FL, FL + 230, top=c.wood, front=c.wood, side=c.wood)
    r.person(W.KESTREL, 140, ZC)
    r.term(T_LOG, -660, UZ, "KESTREL'S LOG", r=100, ly=560)        # (as its screen is headed)
    r.look('q_laps', -430, UZ, r=100, ly=400)
    r.look('q_scarf', -230, UZ, r=100, ly=670)                # (760 was over the picture's top: its mark never showed)
    r.look('q_bunk', 640, UZ, r=112, ly=330)
    return r


def deck():
    """The observation deck: one window from wall to wall on the world, the moon and the far light; dark, lit from the
    glass; the rail, the bench, the telescope set low."""
    c = Slots('deck', wall=(41, 49, 74), panel=(49, 57, 82), floor=(57, 65, 90), dark=(24, 28, 41), lamp=LAMP,
              rail=(164, 164, 172), brass=(205, 172, 57), bench=(123, 74, 49), light=(98, 115, 172), paper=(255, 246, 205),
              frame=(82, 90, 115), dent=(82, 49, 33))
    hx, hz = 1200, 300
    r = stage('DECK', 'OBSERVATION DECK', hx, hz, top=1100)
    r.scheme = c.name
    r.ceil_c, r.floor_c = (c.dark, 0), (c.floor, 2)
    r.window(-1140, 150, 1140, 1100)
    r.sky = (130, 100)                                       # (the moon at the screen's x 170, clear of the credits on the top row)
    shell(r, c.wall, c.panel, c.dark, dado=150)
    window_frame(r, c.frame, t=24, mullions=(-570, 0, 570), top=False)
    front(r, c.dark, c.lamp)
    furniture(r)
    m = r.mesh
    # the light the glass throws on the floor
    for x in (-855, -285, 285, 855):
        m.poly([(x - 250, 1, hz - 20), (x + 250, 1, hz - 20), (x + 310, 1, 20), (x - 310, 1, 20)], c.light, UP, G, O_MARK)
    m.on_wall(450, 494, 430, 480, c.paper, G)                # (Nova's note on the glass)
    # the bench with its two dents
    for x in (-900, -760):
        m.floor_mark(x, x + 70, FL + 40, FL + 90, c.dent, 0, O_MARK, y=121)
    m.box(-960, -640, 0, 120, FL, FL + 120, top=c.bench, front=c.dark, side=c.dark)
    # the telescope, low on its post, turned down at the city
    tube(m, (750, 318, FL - 8), (772, 310, FL + 10), 30, c.dark, c.dark)
    tube(m, (772, 310, FL + 10), (1000, 222, FL + 170), 58, c.brass, c.brass)
    m.box(872, 896, 0, 236, FL + 84, FL + 108, front=c.frame, side=c.frame)
    # the rail
    for x in (-1100, -660, -220, 220, 660, 1100):
        m.wall_mark(x - 10, x + 10, 0, 290, 200, c.rail, 0, O_PROP)
    m.box(-1150, 1150, 290, 312, 196, 220, top=c.rail, front=c.rail)
    r.person(W.ROOK, -330, ZC, cond=W.FF)
    r.look('deck_bench', -800, UZ, r=120, ly=260)
    r.look('deck_rail', 130, UZ, r=120, ly=420)
    r.look('deck_light', 470, UZ, r=100, ly=0)               # (no mark: the light is in the sky, which stands still while
                                                             # the camera follows; a mark in front of the glass would point wide)
    r.look('deck_scope', 860, UZ, r=120, ly=420)
    return r


# ---- a look at a room, as the game draws it ----
SUN = (6553, 13107, 7372)
FOCAL = 136
NEAR = 24
PSCALE = 384                         # stationdraw.c: everybody aboard is drawn 1.5 times the size of the city's people
HYST = 256                           # station.c: a camera node holds its walker this far outside its own region
INK, HI, HELP, TITLE, DIM = (222, 206, 148), (255, 222, 33), (99, 107, 140), (255, 115, 25), (62, 67, 88)   # the 2D's colours, near enough


def level(normal, glow=False, two=False):
    """The light level (0..3) the renderer gives a face (model.c's model_draw)."""
    if glow:
        return 3
    n = [int(round(c * 16384)) for c in normal]
    l = (n[0] * SUN[0] + n[1] * SUN[1] + n[2] * SUN[2]) >> 14
    if two and l < 0:
        l = -l
    return max(0, min(3, (l + 16384) >> 13))


def project(p, cam):
    """A point in the camera's frame (x right, y up, z ahead): the camera at cam[0:3] looks at height cam[3], depth cam[4]."""
    px, py, pz, ty, tz = cam[:5]
    fy, fz = ty - py, tz - pz
    n = math.sqrt(fy * fy + fz * fz)
    fy, fz = fy / n, fz / n
    d = (p[0] - px, p[1] - py, p[2] - pz)
    return d[0], d[1] * fz - d[2] * fy, d[1] * fy + d[2] * fz


def screen(c):
    return 120 + FOCAL * c[0] / c[2], 80 - FOCAL * c[1] / c[2]


_PLANES = (lambda v: v[2] - NEAR, lambda v: v[2] * 121 - v[0] * FOCAL, lambda v: v[2] * 121 + v[0] * FOCAL,
           lambda v: v[2] * 81 - v[1] * FOCAL, lambda v: v[2] * 81 + v[1] * FOCAL)


def clip_view(poly):
    """A polygon in the camera's frame cut to the view as render.c's poly() cuts it (near, right, left, top, bottom);
    [] when nothing of it is in view."""
    codes = [sum((pl(v) < 0) << k for k, pl in enumerate(_PLANES)) for v in poly]
    every, some = 31, 0
    for c in codes:
        every &= c
        some |= c
    if every:
        return []
    for k, pl in enumerate(_PLANES):
        if not some >> k & 1:
            continue
        out = []
        for i, a in enumerate(poly):
            b = poly[(i + 1) % len(poly)]
            da, db = pl(a), pl(b)
            if da >= 0:
                out.append(a)
            if (da >= 0) != (db >= 0):
                t = da / (da - db)
                out.append(tuple(a[j] + (b[j] - a[j]) * t for j in range(3)))
        poly = out
        if len(poly) < 3:
            return []
    return poly


def node_for(room, x, z, cur=None):
    """The camera node the game picks for a walker at (x, z) (station.c's want_node): his own while he is within its region
    and HYST more, else the first that holds him, else the nearest by x."""
    inside = lambda c, pad: c[5] - pad <= x <= c[6] + pad and c[7] - pad <= z <= c[8] + pad
    if cur is not None and inside(room.cams[cur], HYST):
        return cur
    best, bd = 0, 1 << 30
    for i, c in enumerate(room.cams):
        if inside(c, 0):
            return i
        d = c[5] - x if x < c[5] else x - c[6] if x > c[6] else 0
        if d < bd:
            best, bd = i, d
    return best


def cam_at(cam, walker=None):
    """The camera as it stands for a walker at (x, z): its node's place, gone `follow` of the way along x with him."""
    px = cam[0]
    if walker and cam[9]:
        px += int((walker[0] - (cam[5] + cam[6]) / 2) * cam[9] / 256)
    return (px,) + tuple(cam[1:5])


def holds(cond, now):
    """Does a condition hold in the story state `now` (a set of the conditions that are true; 0 always is)?"""
    if cond & 0x80:
        return not holds(cond & 0x7f, now)
    return cond == 0 or cond in now


def near(room, x, z, now=()):
    """What A would use from (x, z), as station.c picks it: ('crew', i), ('use', i) or None. The crew first, then the
    terminals, then the things to look at, each in the room's order."""
    for i, (who, cx, cz, yaw, cond) in enumerate(room.crew):
        if holds(cond, now) and (x - cx) ** 2 + (z - cz) ** 2 < TALKR ** 2:
            return 'crew', i
    for kind in (U_TERM, U_LOOK):
        for i, u in enumerate(room.uses):
            if u[0] == kind and abs(x - u[2]) < u[4] // 4 * 4 and abs(z - u[3]) < u[4] // 4 * 4:
                return 'use', i
    return None


def _arwing():
    """The Arwing's model, read from src/models.c (the workshop's picture shows the real one): (vertices, faces)."""
    import re
    try:
        src = open(os.path.join(HERE, '..', '..', 'src', 'models.c')).read()
        vt = re.search(r'arwing_v\[\]\s*=\s*\{(.*?)\};', src, re.S).group(1)
        ft = re.search(r'arwing_f\[\]\s*=\s*\{(.*?)\};', src, re.S).group(1)
        vs = [tuple(int(c) for c in m) for m in re.findall(r'\{\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\}', vt)]
        names = {'M_SHIP': M_SHIP, 'M_STEEL': M_STEEL, 'M_GLOW': M_GLOW, 'M_GLASS': M_GLASS, 'M_CAR': M_CAR, 'M_ACCENT': M_ACCENT,
                 'M_ROAD': M_ROAD, 'M_STUNT': M_STUNT, 'M_CREAM': M_CREAM, 'M_CONCRETE': M_CONCRETE}
        flag = {'MF_TWO': MF_TWO, 'MF_GLOW': MF_GLOW, 'MF_BACK': MF_BACK, '0': 0}
        raw = []
        for m in re.finditer(r'F([3-6])\(\s*(\w+)\s*,([^,]*),([^)]*)\)', ft):
            fl = sum(flag[t.strip()] for t in m.group(3).split('|'))
            raw.append((int(m.group(1)), names[m.group(2)], fl, [int(t) for t in m.group(4).split(',')]))
        assert vs and raw and all(i < len(vs) for f in raw for i in f[3])
    except Exception:                                            # (no source, or not as expected: a plain wedge of its size)
        vs = [(0, 0, 400), (-330, -30, -170), (330, -30, -170), (0, 125, -250), (0, -85, -200)]
        raw = [(3, M_SHIP, MF_TWO, [0, 1, 3]), (3, M_SHIP, MF_TWO, [0, 3, 2]), (3, M_STEEL, MF_TWO, [0, 1, 4]), (3, M_STEEL, MF_TWO, [0, 4, 2])]
    solid = [vs[i] for f in raw if not f[2] & MF_TWO for i in f[3]] or vs
    c = [sum(p[k] for p in solid) / len(solid) for k in range(3)]
    return vs, [(n, mat, fl, idx, _normal([vs[i] for i in idx[:3]], away_from=c)) for (n, mat, fl, idx) in raw]


class Frame:
    """One picture's polygons, taken in as model_draw and r_poly take them (turned-away faces dropped, cut to the view, a
    depth bucket each) and drawn as render.c draws them, or with a depth buffer (what a perfect sort would show)."""
    def __init__(self, cam):
        px, py, pz, ty, tz = cam[:5]
        fy, fz = ty - py, tz - pz
        k = math.hypot(fy, fz)
        self.at, self.fy, self.fz = (px, py, pz), fy / k, fz / k
        self.polys = []                    # (bucket, [(sx, sy)], rgb, (a, b, c) of 1/z over the screen, who)
        self.info = []                     # for each of them: (who, slot, flags, its middle in the room, its normal)

    def to_cam(self, p):
        d = (p[0] - self.at[0], p[1] - self.at[1], p[2] - self.at[2])
        return d[0], d[1] * self.fz - d[2] * self.fy, d[1] * self.fy + d[2] * self.fz

    def add(self, vs, fs, colour, who=0):
        """Faces of a model in the room's frame; colour(slot, level) -> (r, g, b); who: a number kept with each polygon."""
        for (n, slot, flags, idx, normal) in fs:
            v0 = vs[idx[0]]
            if not flags & MF_TWO and sum(normal[i] * (v0[i] - self.at[i]) for i in range(3)) >= 0:
                continue                                   # (seen from behind: culled, as model_draw does)
            cs = [self.to_cam(vs[i]) for i in idx]
            pts = clip_view(cs)
            if len(pts) < 3:
                continue
            zs = [q[2] for q in pts]
            key = int(max(zs)) if flags & MF_BACK else int(sum(zs) / len(zs))
            a, b, c = cs[0], cs[1], cs[2]
            e1, e2 = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
            m = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
            d = m[0] * a[0] + m[1] * a[1] + m[2] * a[2]
            plane = None if abs(d) < 1e-9 else (m[0] / (FOCAL * d), -m[1] / (FOCAL * d), (-120 * m[0] + 80 * m[1]) / (FOCAL * d) + m[2] / d)
            xy = [(120 + FOCAL * q[0] / q[2], 80 - FOCAL * q[1] / q[2]) for q in pts]     # (the fill keeps to the screen)
            self.polys.append((max(0, min(1023, key >> 5)), xy, colour(slot, level(normal, flags & MF_GLOW, flags & MF_TWO)), plane, who))
            self.info.append((who, slot, flags, tuple(round(sum(vs[i][k] for i in idx) / len(idx)) for k in range(3)), normal))

    @staticmethod
    def _spans(np, xy):
        """The rows a polygon covers and its left and right edge on each (a pixel is set when its middle is inside: fill.s)."""
        ys = [p[1] for p in xy]
        y0, y1 = max(0, math.ceil(min(ys) - 0.5)), min(160, math.ceil(max(ys) - 0.5))
        if y1 <= y0:
            return None
        yc = np.arange(y0, y1) + 0.5
        xl, xr = np.full(len(yc), 1e9), np.full(len(yc), -1e9)
        for i, a in enumerate(xy):
            b = xy[(i + 1) % len(xy)]
            if a[1] == b[1]:
                continue
            m = (yc >= min(a[1], b[1])) & (yc < max(a[1], b[1]))
            x = a[0] + (yc - a[1]) * ((b[0] - a[0]) / (b[1] - a[1]))
            xl, xr = np.where(m, np.minimum(xl, x), xl), np.where(m, np.maximum(xr, x), xr)
        cols = np.arange(240)[None, :]
        return y0, y1, (cols >= np.ceil(xl - 0.5)[:, None]) & (cols < np.ceil(xr - 0.5)[:, None])

    def paint(self, img, who=None, ids=None):
        """Draw into img (a 160 x 240 x 3 array) in the painter's order; -> the pixels filled (the cost of the frame).
        who, ids: arrays that take, for every pixel, whose polygon shows there and which."""
        import numpy as np
        fill = 0
        order = sorted(range(len(self.polys)), key=lambda i: (-self.polys[i][0], -i))
        for i in order:
            s = self._spans(np, self.polys[i][1])
            if s:
                y0, y1, mask = s
                img[y0:y1][mask] = self.polys[i][2]
                if who is not None:
                    who[y0:y1][mask] = self.polys[i][4]
                if ids is not None:
                    ids[y0:y1][mask] = i
                fill += int(mask.sum())
        return fill

    def depth(self, img, who=None, ids=None):
        """Draw into img with a depth buffer: what the picture should be. Polygons in one plane: the earlier wins."""
        import numpy as np
        zb = np.zeros((160, 240))
        cx, cy = np.arange(240)[None, :] + 0.5, None
        for i, (bucket, xy, rgb, plane, w) in enumerate(self.polys):
            s = self._spans(np, xy)
            if not s or plane is None:
                continue
            y0, y1, mask = s
            cy = np.arange(y0, y1)[:, None] + 0.5
            iz = plane[0] * cx + plane[1] * cy + plane[2]
            mask &= iz > zb[y0:y1] * (1 + 1e-7)
            zb[y0:y1][mask] = iz[mask]
            img[y0:y1][mask] = rgb
            if who is not None:
                who[y0:y1][mask] = w
            if ids is not None:
                ids[y0:y1][mask] = i


_SKY = {}
_FIGS = []
_FONT = []


def _text(img, x, y, s, rgb, shadow=(18, 18, 26)):
    """A line in the game's own letters (tools/mkassets.py), as draw2d.c's d_text puts it: 6 pixels a letter, a shadow."""
    if not _FONT:
        sys.path.insert(0, os.path.dirname(HERE))
        try:
            import mkassets
            _FONT.append(mkassets.FONT)
        except Exception:
            _FONT.append({})
    for ch in s:
        for ry, row in enumerate(_FONT[0].get(ch, [])):
            for rx, bit in enumerate(row):
                if bit == '1':
                    for (px, py, c) in ((x + rx + 1, y + ry + 1, shadow), (x + rx, y + ry, rgb)):
                        if 0 <= px < 240 and 0 <= py < 160 and (c is rgb or tuple(img[py][px]) != tuple(rgb)):
                            img[py][px] = c
        x += 6


NAME_UP = 56                         # stationdraw.c's: a name hangs this far over the top of its figure


def name_height(fig):
    """How high a crew member's name hangs (stationdraw.c's name_y): over the figure's radius, which is measured from its
    feet (the packer's: every pose, the room versions too)."""
    rad = max(int(math.sqrt(x * x + y * y + z * z)) + 1
              for pose in list(fig['poses']) + list(fig.get('room') or ()) for vs, fs in pose for (x, y, z) in vs)
    return (rad * (fig['scale'] * PSCALE >> 8) >> 8) + NAME_UP


def _tag(img, frame, w, s, rgb):
    """A name over a place (stationdraw.c's tag)."""
    c = frame.to_cam(w)
    if c[2] < 300 or not s:
        return
    x, y = int(120 + FOCAL * c[0] / c[2]), int(80 - FOCAL * c[1] / c[2])
    if x < 8 or x > 232:
        return
    x -= len(s) * 3
    _text(img, max(2, min(238 - len(s) * 6, x)), y - 4, s, rgb)


def render(room, cam_i=None, walker=None, now=(), panel=False, sky_map=None, shown=None, labels=True, hud=False, mode='paint',
           cam=None, talk=None):
    """The room as the game draws it -> (a 160 x 240 x 3 array, facts). cam_i: a camera node (None: the one the game picks
    for the walker); walker (x, z, yaw[, pose]); now: the story's conditions that hold; mode 'paint' (the game's order) or
    'depth' (a perfect sort); cam: a camera (px, py, pz, ty, tz) of one's own; talk: the crew member spoken to (the panel)."""
    import numpy as np
    import stpal
    import stpeople
    import stsky
    shown = shown or stpal.shown()
    colors = SCHEMES[room.scheme]
    if cam is None:
        if cam_i is None:
            cam_i = node_for(room, walker[0], walker[1]) if walker else 0
        cam = cam_at(room.cams[cam_i], walker)
    img = np.zeros((160, 240, 3), dtype=np.uint8)
    img[:80] = shown(*colors[room.ceil_c[0]][room.ceil_c[1]])
    img[80:] = shown(*colors[room.floor_c[0]][room.floor_c[1]])
    fr = Frame(cam)
    facts = {'cam': cam, 'node': cam_i, 'sky': 0, 'sky_out': 0}
    if room.windows:
        key = (sky_map, id(shown))
        if key not in _SKY:
            _SKY[key] = np.asarray(stsky.image(sky_map, shown).convert('RGB'))
        sky = _SKY[key]
        for (x0, y0, x1, y1) in room.windows:
            cs = [fr.to_cam(q) for q in ((x0, y0, room.hz), (x0, y1, room.hz), (x1, y1, room.hz), (x1, y0, room.hz))]
            if min(c[2] for c in cs) < NEAR:
                continue
            pts = [screen(c) for c in cs]
            bx0, bx1 = max(0, int(math.floor(min(q[0] for q in pts))) & ~3), min(240, (int(math.floor(max(q[0] for q in pts))) + 4) & ~3)
            by0, by1 = max(0, int(math.floor(min(q[1] for q in pts)))), min(160, int(math.floor(max(q[1] for q in pts))) + 1)
            if bx1 > bx0 and by1 > by0:
                ox, oy = room.sky
                box = np.zeros((by1 - by0, bx1 - bx0, 3), dtype=np.uint8)
                box[:] = sky[0][0] if 0 else shown(*stsky.COLORS[stsky.SPACE])
                sx0, sx1, sy0, sy1 = max(0, bx0 + ox), min(sky.shape[1], bx1 + ox), max(0, by0 + oy), min(sky.shape[0], by1 + oy)
                if sx1 > sx0 and sy1 > sy0:
                    box[sy0 - by0 - oy:sy1 - by0 - oy, sx0 - bx0 - ox:sx1 - bx0 - ox] = sky[sy0:sy1, sx0:sx1]
                facts['sky_out'] += (bx1 - bx0) * (by1 - by0) - max(0, sx1 - sx0) * max(0, sy1 - sy0)
                img[by0:by1, bx0:bx1] = box
                facts['sky'] += (bx1 - bx0) * (by1 - by0)
    room_c = lambda slot, lv: shown(*colors[slot][lv])
    for vs, fs in room.mesh.parts:
        fr.add(vs, fs, room_c, 0)
    if room.ship:
        x, y, z, yaw, scale = room.ship
        vs, fs = _arwing()
        t = yaw * math.pi / 32768
        cs, sn, k = math.cos(t), math.sin(t), scale / 256
        turn = lambda q: (q[0] * cs + q[2] * sn, q[1], -q[0] * sn + q[2] * cs)
        fr.add([(x + q[0] * k, y + q[1] * k, z + q[2] * k) for q in map(turn, vs)],
               [(n, mat, flags, idx, turn(normal)) for (n, mat, flags, idx, normal) in fs], lambda slot, lv: shown(*STD[slot][lv]), 99)
    facts['room_polys'] = len(fr.polys)
    if not _FIGS:
        _FIGS.append(stpeople.figures())
    figs = _FIGS[0]

    def figure(who, x, z, yaw, pose=0):
        f = figs[who]
        k = f['scale'] * PSCALE / 65536
        t = yaw * math.pi / 32768
        cs, sn = math.cos(t), math.sin(t)
        turn = lambda q: (q[0] * cs + q[2] * sn, q[1], -q[0] * sn + q[2] * cs)
        pal = dict(STD)
        pal.update(f['palette'])
        for vs, fs in f['poses'][pose % len(f['poses'])]:
            fr.add([(x + q[0] * k, q[1] * k, z + q[2] * k) for q in map(turn, vs)],
                   [(n, mat, flags, idx, turn(normal)) for (n, mat, flags, idx, normal) in fs], lambda slot, lv: shown(*pal[slot][lv]), who)

    for (who, x, z, yaw, cond) in room.crew:
        if holds(cond, now):
            if walker and ((walker[0] - x) ** 2 + (walker[1] - z) ** 2 < 500 ** 2 or talk == who):     # (near the pilot they turn to him)
                yaw = (int(math.atan2(walker[0] - x, walker[1] - z) * 32768 / math.pi) + 0x800) & 0xf000
            figure(who, x, z, yaw)
    if walker:
        figure(W.FOX, walker[0], walker[1], walker[2] if len(walker) > 2 else 0, walker[3] if len(walker) > 3 else 0)
    who, ids = np.zeros((160, 240), dtype=np.int16), np.full((160, 240), -1, dtype=np.int16)
    if mode == 'depth':
        fr.depth(img, who, ids)
    else:
        facts['fill'] = fr.paint(img, who, ids)
    facts['polys'], facts['who'], facts['ids'], facts['frame'] = len(fr.polys), who, ids, fr
    if labels:
        sel = near(room, walker[0], walker[1], now) if walker else None
        for i, u in enumerate(room.uses):
            on = sel == ('use', i)
            if u[0] == U_LOOK:
                if u[8] > 0:            # (in reach a mark below the pilot's ears goes up over them, as stationdraw.c draws it)
                    _tag(img, fr, (u[2], max(u[8], 420) if on else u[8], u[3]), '?', shown(*(HI if on else DIM)))
            elif u[8] >= 300:
                _tag(img, fr, (u[2], u[8], u[3]), u[7], shown(*(HI if on else INK)))
        for i, (c, x, z, yaw, cond) in enumerate(room.crew):
            if holds(cond, now):
                _tag(img, fr, (x, name_height(figs[c]), z), W.NAMES[c], shown(*(HI if sel == ('crew', i) else HELP)))
        if hud:
            _text(img, 8, 6, room.title, shown(*TITLE))
            _text(img, 234 - 6 * 6, 6, 'CR 300', shown(*HELP))
            if sel and not panel:
                t = 'A: TALK TO ' + W.NAMES[room.crew[sel[1]][0]] if sel[0] == 'crew' else \
                    ('A: LOOK AT ' if room.uses[sel[1]][0] == U_LOOK else 'A: ') + room.uses[sel[1]][7]
                img[126:137, 4:200] = (16, 16, 22)
                _text(img, 8, 128, t, shown(*HI))
            if not panel:
                _text(img, 8, 142, 'L: MENU   B: BACK   R: RUN', shown(*HELP))
    if panel:
        img[104:158, 2:238] = (16, 16, 22)
        img[104, 2:238] = img[157, 2:238] = (60, 60, 72)
        img[107:155, 5:53] = (40, 40, 52)
        if talk:
            try:
                import stfaces
                face = stfaces.portraits()[talk]['talk'][0]
                img[107:155, 5:53] = [[shown(*px) for px in row] for row in face]
            except Exception:
                pass
            _text(img, 58, 108, W.NAMES[talk], shown(*HI))
            for k in range(3):
                _text(img, 58, 120 + 10 * k, 'THE WORDS GO HERE, 29 LETTERS'[:29], shown(*INK))
    return img, facts


def view(room, cam_i=0, walker=None, now=(), panel=False, sky_map=None, shown=None, **more):
    """The room as the game draws it, a 240 x 160 PIL picture: from camera node cam_i (None: the walker's own), with the
    crew whose conditions hold in `now`, the pilot at walker (x, z, yaw) if given, the sky in its windows, and the dialogue
    panel's place if asked. (render() has more: the game's order against a depth buffer, the cost.)"""
    from PIL import Image
    return Image.fromarray(render(room, cam_i, walker, now, panel, sky_map, shown, **more)[0], 'RGB')


# ---- the walker's ground: where he can go, what he can use from there, and whether the camera keeps it all in view ----
def story(room, full=True):
    """A story state for a room: the conditions under which the most of its crew is there (full), or the fewest."""
    now = set()
    for (who, x, z, yaw, cond) in room.crew:
        if cond and bool(cond & 0x80) != full:
            now.add(cond & 0x7f)
    return now


def free_at(room, x, z, now=()):
    """station.c's free_at: can the walker's middle be at (x, z)?"""
    if x < -room.hx + WALL or x > room.hx - WALL or z < room.zmin or z > room.hz - WALL:
        return False
    for (x0, z0, x1, z1) in room.mesh.boxes:
        if x0 - BODY < x < x1 + BODY and z0 - BODY < z < z1 + BODY:
            return False
    for (who, cx, cz, yaw, cond) in room.crew:
        if holds(cond, now) and (x - cx) ** 2 + (z - cz) ** 2 < CREWR ** 2:
            return False
    return True


def in_door(room, x, z):
    """The door whose square (x, z) is in (its index in room.uses), or None."""
    for i, u in enumerate(room.uses):
        if u[0] == U_DOOR and abs(x - u[2]) < u[4] // 4 * 4 and abs(z - u[3]) < u[4] // 4 * 4:
            return i
    return None


def ground(room, now=()):
    """Where the walker can get to on foot from the places he arrives at: ({(x, z)} on a grid of STEP, {door index: cells})."""
    snap = lambda v: int(round(v / STEP)) * STEP
    todo = [(snap(u[5]), snap(u[6])) for u in room.uses if u[0] == U_DOOR]
    seen, doors = set(), {}
    while todo:
        c = todo.pop()
        if c in seen or not free_at(room, c[0], c[1], now):
            continue
        d = in_door(room, c[0], c[1])
        if d is not None:
            doors.setdefault(d, set()).add(c)
            continue                                         # (he is through it: no walking on from there)
        seen.add(c)
        todo.extend(((c[0] + STEP, c[1]), (c[0] - STEP, c[1]), (c[0], c[1] + STEP), (c[0], c[1] - STEP)))
    return seen, doors


def audit(room):
    """The room from the walker's side -> (facts, [what is wrong]). Facts: the pilot's height on the screen at the front,
    the middle and the back of his ground, the ground's size, what each thing's reach is worth in cells."""
    bad = []
    full = story(room)
    cells, doors = ground(room, full)
    facts = {'cells': len(cells)}
    if not cells:
        return facts, ['%s: no ground' % room.name]
    for u in room.uses:                                           # one piece: every arrival is on it
        if u[0] == U_DOOR:
            a = (int(round(u[5] / STEP)) * STEP, int(round(u[6] / STEP)) * STEP)
            if a not in cells:
                bad.append('%s: arriving from %s at (%d, %d) is not on the ground' % (room.name, u[7], u[5], u[6]))
    for i, u in enumerate(room.uses):
        if u[0] == U_DOOR and i not in doors:
            bad.append('%s: door %s cannot be walked into' % (room.name, u[7]))
    # what A does, cell by cell
    count = {}
    for (x, z) in cells:
        s = near(room, x, z, full)
        if s:
            count[s] = count.get(s, 0) + 1
    few = 6
    for i, (who, x, z, yaw, cond) in enumerate(room.crew):
        if count.get(('crew', i), 0) < few:
            bad.append('%s: %s can hardly be spoken to (%d cells)' % (room.name, W.NAMES[who], count.get(('crew', i), 0)))
    for i, u in enumerate(room.uses):
        if u[0] in (U_TERM, U_LOOK) and count.get(('use', i), 0) < few:
            bad.append('%s: %s can hardly be used (%d cells)' % (room.name, u[7], count.get(('use', i), 0)))
    facts['reach'] = {(W.NAMES[room.crew[k[1]][0]] if k[0] == 'crew' else room.uses[k[1]][7]): n for k, n in count.items()}
    # the camera: he is in the picture wherever he stands, and so is the name of what he can use
    hs = {}
    for (x, z) in cells:
        nodes = [i for i, c in enumerate(room.cams) if c[5] - HYST <= x <= c[6] + HYST and c[7] - HYST <= z <= c[8] + HYST]
        nodes = nodes or [node_for(room, x, z)]
        for i in nodes:
            cam = cam_at(room.cams[i], (x, z))
            feet, head = project((x, 0, z), cam), project((x, FOX_H, z), cam)
            if feet[2] < 200:
                bad.append('%s: the camera is on top of him at (%d, %d)' % (room.name, x, z))
                break
            fx, fy = screen(feet)
            hx_, hy = screen(head)
            hs[(x, z)] = max(hs.get((x, z), 0), fy - hy)
            if not (10 <= fx <= 230 and fy <= 158 and hy >= 2):
                bad.append('%s: he leaves the picture at (%d, %d): feet (%d, %d), head %d (node %d)' % (room.name, x, z, fx, fy, hy, i))
                break
            s = near(room, x, z, full)
            if s:
                p = (room.crew[s[1]][1], 300, room.crew[s[1]][2]) if s[0] == 'crew' else (room.uses[s[1]][2], room.uses[s[1]][8], room.uses[s[1]][3])
                c = project(p, cam)
                tx, ty = screen(c) if c[2] > 100 else (-1, -1)
                if not (8 <= tx <= 232 and 4 <= ty <= 150):
                    name = W.NAMES[room.crew[s[1]][0]] if s[0] == 'crew' else room.uses[s[1]][7]
                    bad.append('%s: %s is out of the picture when he is at (%d, %d): (%d, %d)' % (room.name, name, x, z, tx, ty))
                    break
        else:
            continue
        break
    # his size: along the middle of his ground, at the front, the middle and the back (the way out's own notch left out)
    band = [c for c in cells if not any(u[0] == U_DOOR and abs(c[0] - u[2]) < 400 and c[1] < u[3] + u[4] + 60 for u in room.uses if u[1] == HUB)] or list(cells)
    zs = sorted({c[1] for c in band})
    zf, zb = zs[0], zs[-1]
    at = lambda z: min((c for c in band if c[1] == z), key=lambda c: abs(c[0]))

    def tall(c):
        cam = cam_at(room.cams[node_for(room, c[0], c[1])], c)
        return screen(project((c[0], 0, c[1]), cam))[1] - screen(project((c[0], FOX_H, c[1]), cam))[1]
    facts['z'] = (zf, zb)
    facts['height'] = tuple(round(tall(at(z))) for z in (zf, zs[len(zs) // 2], zb))
    facts['height_all'] = (round(min(tall(c) for c in band)), round(max(tall(c) for c in cells)))
    crew_h = {}
    for (who, x, z, yaw, cond) in room.crew:
        best = min(cells, key=lambda c: (c[0] - x) ** 2 + (c[1] - z) ** 2)
        cam = cam_at(room.cams[node_for(room, best[0], best[1])], best)
        crew_h[W.NAMES[who]] = round(screen(project((x, 0, z), cam))[1] - screen(project((x, FOX_H, z), cam))[1])
    facts['crew'] = crew_h
    # the sky: every window, wherever the camera stands, shows a part of the sky's picture that is there
    if room.windows:
        import stsky
        for (x, z) in cells:
            cam = cam_at(room.cams[node_for(room, x, z)], (x, z))
            for (x0, y0, x1, y1) in room.windows:
                pts = [screen(project(q, cam)) for q in ((x0, y0, room.hz), (x0, y1, room.hz), (x1, y1, room.hz), (x1, y0, room.hz))]
                bx0, bx1 = max(0, int(math.floor(min(q[0] for q in pts))) & ~3), min(240, (int(math.floor(max(q[0] for q in pts))) + 4) & ~3)
                by0, by1 = max(0, int(math.floor(min(q[1] for q in pts)))), min(160, int(math.floor(max(q[1] for q in pts))) + 1)
                if bx1 > bx0 and by1 > by0 and not (0 <= bx0 + room.sky[0] and bx1 + room.sky[0] <= stsky.W and 0 <= by0 + room.sky[1] and by1 + room.sky[1] <= stsky.H):
                    bad.append('%s: a window shows past the sky\'s picture from (%d, %d): columns %d..%d, rows %d..%d' % (
                        room.name, x, z, bx0 + room.sky[0], bx1 + room.sky[0], by0 + room.sky[1], by1 + room.sky[1]))
                    break
            else:
                continue
            break
    return facts, bad


def spots(room, n=3):
    """A few places to stand for pictures: spread over the ground, left to right, front to back."""
    cells, _ = ground(room, story(room))
    if not cells:
        return [(0, 0)]
    xs = sorted({c[0] for c in cells})
    out = []
    for k in range(n):
        x = xs[min(len(xs) - 1, (2 * k + 1) * len(xs) // (2 * n))]
        zs = sorted(c[1] for c in cells if c[0] == x)
        out.append((x, zs[(k * (len(zs) - 1)) // max(1, n - 1)]))
    return out


def sort_check(room, places=None, now=None):
    """The painter against a depth buffer, with the pilot at a spread of places -> [(pixels that differ, place, facts)],
    worst first. Pixels where one figure's own polygons are out of order are not counted (that is the figure's business).
    A few pixels are edges; hundreds are a thing drawn through another."""
    import numpy as np
    now = story(room) if now is None else now
    cells, _ = ground(room, now)
    if places is None:
        xs, zs = sorted({c[0] for c in cells}), sorted({c[1] for c in cells})
        places = [min(cells, key=lambda c: (c[0] - x) ** 2 + (c[1] - z) ** 2) for x in xs[::max(1, len(xs) // 9)] for z in (zs[0], zs[len(zs) // 2], zs[-1])]
    out = []
    for (x, z) in sorted(set(places)):
        for yaw in (16384, 49152):
            a, fa = render(room, None, (x, z, yaw), now, labels=False)
            b, fb = render(room, None, (x, z, yaw), now, labels=False, mode='depth')
            d = (a != b).any(axis=2) & ~((fa['who'] == fb['who']) & (fa['who'] != 0))
            out.append((int(d.sum()), (x, z, yaw), fa))
    return sorted(out, key=lambda t: -t[0])


def sheet(rooms, out, which=None, scale=3):
    """Pictures of the rooms (all, or the one named) in a folder: for each room a sheet of views (the pilot at a few places
    with the names and the 2D over it, a talk with the panel, the story's other state) and its colours; and one sheet of
    all the rooms at the screen's own size."""
    from PIL import Image
    os.makedirs(out, exist_ok=True)
    firsts = []
    for k, r in rooms.items():
        if which and which not in ('all', r.name, r.name.lower()):
            continue
        full = story(r)
        shots = []
        for (x, z) in spots(r, 3 if r.hx < 2000 else 6):
            shots.append(view(r, None, (x, z, 16384), now=full, hud=True))
        if r.crew:
            who, x, z = r.crew[0][:3]
            cells, _ = ground(r, full)
            spot = min(cells, key=lambda c: (c[0] - x - 150) ** 2 + (c[1] - z + 230) ** 2)
            shots.append(view(r, None, (spot[0], spot[1], 57344), now=full, panel=True, talk=who, hud=True))
        if story(r, False) != full:
            x, z = spots(r, 3)[1]
            shots.append(view(r, None, (x, z, 0), now=story(r, False), hud=True))
        shots.append(view(r, 0, None, now=full, labels=False))
        firsts.append((r, shots[1] if len(shots) > 1 else shots[0]))
        cols = 3
        rows = -(-len(shots) // cols)
        pic = Image.new('RGB', (cols * 240 * scale + (cols + 1) * 4, rows * 160 * scale + (rows + 1) * 4 + 44), (30, 30, 34))
        for i, s in enumerate(shots):
            pic.paste(s.resize((240 * scale, 160 * scale), Image.NEAREST), (4 + (i % cols) * (240 * scale + 4), 4 + (i // cols) * (160 * scale + 4)))
        sw = swatches(r)
        pic.paste(sw, (4, pic.size[1] - 42))
        pic.save('%s/%s.png' % (out, r.name.lower()))
    if len(firsts) > 1:
        cols = 3
        rows = -(-len(firsts) // cols)
        for sc, name in ((1, 'all-1x'), (2, 'all-2x')):
            pic = Image.new('RGB', (cols * 240 * sc + (cols + 1) * 4, rows * 160 * sc + (rows + 1) * 4), (30, 30, 34))
            for i, (r, s) in enumerate(firsts):
                pic.paste(s.resize((240 * sc, 160 * sc), Image.NEAREST), (4 + (i % cols) * (240 * sc + 4), 4 + (i // cols) * (160 * sc + 4)))
            pic.save('%s/%s.png' % (out, name))


def swatches(room, shown=None):
    """The room's 16 slots at the four light levels, as the screen will show them (a strip 16 x 4 of squares)."""
    from PIL import Image, ImageDraw
    import stpal
    shown = shown or stpal.shown()
    img = Image.new('RGB', (16 * 30, 40), (30, 30, 34))
    d = ImageDraw.Draw(img)
    for s in range(16):
        for lv in range(4):
            d.rectangle([s * 30, lv * 10, s * 30 + 27, lv * 10 + 8], fill=shown(*SCHEMES[room.scheme][s][lv]))
    return img


def check(rooms, complete=False):
    """What every set of rooms must keep. complete: also that every thing to look at (stwords.LOOKS) has its place, and
    that the walker can reach, use and see everything (audit)."""
    assert set(rooms) == set(range(HUB, DECK + 1)), 'rooms %s' % sorted(rooms)
    looks = []
    for k, r in rooms.items():
        m = r.mesh
        assert len(m.f) <= MAX_F, '%s: %d faces' % (r.name, len(m.f))
        assert len(m.boxes) <= MAX_BOX, '%s: %d boxes' % (r.name, len(m.boxes))
        assert len(m.parts) <= MAX_PARTS, '%s: %d parts' % (r.name, len(m.parts))
        assert 1 <= len(r.cams) <= 3, r.name
        assert r.scheme in SCHEMES, '%s: no scheme %s' % (r.name, r.scheme)
        assert len(r.title) <= 20 and len(r.uses) <= 31 and len(r.crew) <= 6, r.name
        for s in SCHEMES[r.scheme].values():
            assert len(s) == 4 and all(len(c) == 3 and all(0 <= v <= 255 for v in c) for c in s), '%s: a colour' % r.name
        for (slot, lv) in (r.ceil_c, r.floor_c):
            assert 0 <= slot < 16 and 0 <= lv < 4, r.name
        for vs, fs in m.parts:
            assert len(vs) <= MAX_V
            for f in fs:
                assert all(0 <= i < len(vs) for i in f[3]) and 3 <= f[0] <= 6 and 0 <= f[1] < 16
                assert abs(sum(c * c for c in f[4]) - 1) < 1e-3, '%s: a normal is not a unit' % r.name
            for x, y, z in vs:
                assert abs(x) < 32000 and abs(y) < 32000 and abs(z) < 32000
        for c in r.cams:
            assert len(c) == 10 and -32768 <= min(c) and max(c) < 32768 and 0 <= c[9] <= 256, r.name
        assert len(r.windows) <= 3, r.name
        for i, (x0, y0, x1, y1) in enumerate(r.windows):
            assert -r.hx <= x0 < x1 <= r.hx and 0 <= y0 < y1 <= 2000, '%s: window %d' % (r.name, i)
            assert all(x1 <= o[0] or o[2] <= x0 for o in r.windows[i + 1:]), '%s: windows overlap in x' % r.name
        assert r.ship is None or len(r.ship) == 5, r.name
        seen = {}
        for (who, x, z, yaw, cond) in r.crew:
            assert 1 <= who <= 8 and 0 <= cond < 256 and 0 <= yaw < 65536
            assert abs(x) <= r.hx - 140 and r.zmin <= z <= r.hz - 140, '%s: crew %d outside the walls' % (r.name, who)
            for x0, z0, x1, z1 in m.boxes:
                assert not (x0 < x < x1 and z0 < z < z1), '%s: crew %d inside a box' % (r.name, who)
            assert who not in seen or cond != seen[who], '%s: crew %d twice' % (r.name, who)
            seen[who] = cond
        for u in r.uses:
            kind, arg, ux, uz = u[:4]
            assert kind in (U_DOOR, U_TERM, U_PAD, U_LOOK) and len(u[7]) <= 14, (r.name, u)
            assert u[4] % 4 == 0 and 0 < u[4] <= 1020, '%s: %s: a reach is a multiple of 4' % (r.name, u[7])
            if kind == U_LOOK:
                assert arg in W.LOOKS, arg
                looks.append(arg)
            elif kind == U_TERM:
                assert T_NONE < arg <= T_FILES
            elif kind == U_DOOR:
                assert arg == HANGAR or arg in rooms, (r.name, arg)
        assert k == HUB or any(u[0] == U_DOOR and u[1] == HUB for u in r.uses), '%s: no way back to the hub' % r.name
        # every way in puts the walker inside the walls, clear of every box and of every door's reach (no bounce, no stuck start)
        for u in r.uses:
            if u[0] != U_DOOR:
                continue
            kind, to, ux, uz, ur, sx, sz = u[:7]
            t = rooms.get(to)
            if t is None:
                continue
            back = [d for d in t.uses if d[0] == U_DOOR and d[1] == k]
            assert back, '%s: %s has no door back' % (r.name, t.name)
            for d in back:                                        # the door of `to` that leads back here: where one arrives is its (sx, sz)
                bx, bz = d[5], d[6]
                assert abs(bx) <= t.hx - 130 and t.zmin <= bz <= t.hz - 130, '%s: arrival (%d, %d) outside the walls' % (t.name, bx, bz)
                for x0, z0, x1, z1 in t.mesh.boxes:
                    assert not (x0 - 130 < bx < x1 + 130 and z0 - 130 < bz < z1 + 130), '%s: arrival inside a box' % t.name
                for o in t.uses:
                    if o[0] == U_DOOR and o is not d:
                        assert (o[2] - bx) ** 2 + (o[3] - bz) ** 2 > (o[4] + 100) ** 2, '%s: arrival inside the reach of door %s' % (t.name, o[7])
                assert (d[2] - bx) ** 2 + (d[3] - bz) ** 2 > (d[4] + 100) ** 2, '%s: arrival on its own door (%s)' % (t.name, d[7])
    assert len(looks) == len(set(looks)), 'a thing to look at is placed twice'
    for who in range(1, 9):                                       # everybody is somewhere, whatever the story's state
        assert any(c[0] == who for r in rooms.values() for c in r.crew), 'crew %d is nowhere' % who
    if complete:
        assert set(looks) == set(W.LOOKS), 'not placed: %s' % sorted(set(W.LOOKS) - set(looks))
        bad = [b for r in rooms.values() for b in audit(r)[1]]
        assert not bad, '\n'.join(bad)


def table(rooms):
    """The rooms' numbers, a line each."""
    lines = ['room      faces parts verts boxes cams uses  ground z      pilot px front/mid/back (all)  crew px']
    for k, r in rooms.items():
        f, bad = audit(r)
        lines.append('%-9s %5d %5d %5d %5d %4d %4d  %5d..%-5d  %3d /%3d /%3d  (%d..%d)   %s' % (
            r.name, len(r.mesh.f), len(r.mesh.parts), len(r.mesh.v), len(r.mesh.boxes), len(r.cams), len(r.uses), f['z'][0], f['z'][1],
            f['height'][0], f['height'][1], f['height'][2], f['height_all'][0], f['height_all'][1],
            ' '.join('%s %d' % kv for kv in f['crew'].items())))
        lines.extend('    ! ' + b for b in bad)
    return '\n'.join(lines)


if __name__ == '__main__':
    rooms = build_rooms()
    if len(sys.argv) > 1 and sys.argv[1] == 'audit':
        for k, r in rooms.items():
            if len(sys.argv) > 2 and sys.argv[2].lower() != r.name.lower():
                continue
            res = sort_check(r)
            print('%-9s painter against depth buffer: worst %s; polygons %d..%d, pixels filled %d..%d' % (
                r.name, ', '.join('%d px at (%d, %d)' % (n, p[0], p[1]) for n, p, f in res[:3]),
                min(f['polys'] for n, p, f in res), max(f['polys'] for n, p, f in res),
                min(f['fill'] + f['sky'] for n, p, f in res), max(f['fill'] + f['sky'] for n, p, f in res)))
        sys.exit(0)
    print(table(rooms))
    check(rooms, complete=True)
    if len(sys.argv) > 2:
        sheet(rooms, sys.argv[2], sys.argv[1])
