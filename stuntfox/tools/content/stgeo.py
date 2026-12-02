"""Fox Station's rooms as meshes: the walls, floor and props of each room in the model format the renderer reads
(MVert, MFace, one normal a face), the walker's boxes, the camera nodes, the places to use, the windows on space and each
room's own colours. station.py packs them; this file also draws a room the way the game would, for a quick look
(python3 tools/content/stgeo.py [room|all] [out.png]; STATION_PALETTE=<json> shows the colours the screen will really use).

Room frame: x to the right, y up, z away from the camera, in units (a cell of the city is 1024). Every camera looks along +z
(no yaw), so the D-pad means the same on every screen and a cut never turns the controls round. A room is a shell seen from
inside with its front wall left out (the camera stands outside it, so the wall's inward face is culled by the renderer),
and props are boxes with a top, a front and two sides: nothing is ever seen from behind. Limits: 56 vertices a part (the
renderer's per-model stack), MAX_PARTS parts and MAX_F faces a room (the frame rate), MAX_BOX boxes for the walker.

Colours: a face's material is one of 16 slots (0..15), and the renderer lights it at one of four levels by the way it faces
(tops and floors 3; faces toward +x and the left wall 2; fronts, the back wall, faces toward -x and the right wall 1;
ceilings and undersides 0; MF_GLOW always 3). A room names a scheme (SCHEMES): the colour of every slot at every level,
free of the city's palette, so "level" is a second way to pick a colour, not only a shade. The names M_* below are only
the slots' numbers (in the default scheme 'std' they are the city's materials).
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stwords as W                    # noqa: E402  (the conditions, the crew's numbers and the things to look at)

# the 16 slots (palette.h's names for them)
M_ROAD, M_KERB, M_GRASS, M_PLAZA, M_CONCRETE, M_GLASS, M_BRICK, M_TEAL, M_CREAM, M_STEEL = 1, 2, 3, 4, 5, 6, 7, 8, 9, 10
M_SKY, M_CAR, M_ACCENT, M_SHIP, M_GLOW, M_STUNT = 0, 11, 12, 13, 14, 15
MF_TWO, MF_GLOW, MF_IN, MF_BACK = 1, 2, 4, 8
MAX_V, MAX_F, MAX_BOX, MAX_PARTS = 56, 150, 12, 8
STRIP = 1200                           # the widest a wall, a floor or a stripe is drawn in one piece (the rasteriser's edge steps overflow on wider ones close by)
H = 1300                               # ceiling height


class Mesh:
    """Parts of at most 56 vertices each (the renderer keeps a model's points on its stack); a primitive never straddles two."""
    def __init__(self, name, sx=1.0):
        self.name = name
        self.sx = sx                       # the x of every primitive but the shell is scaled by this (rooms were drawn 2500 wide)
        self.parts = [([], [])]            # (vertices, faces) with the faces' indices local to the part
        self.boxes = []

    @property
    def v(self):
        return [p for part in self.parts for p in part[0]]

    @property
    def f(self):
        return [f for part in self.parts for f in part[1]]

    def _room_for(self, n):
        if len(self.parts[-1][0]) + n > MAX_V:
            self.parts.append(([], []))
        return self.parts[-1]

    def quad(self, pts, mat, normal, flags=0):
        # (the rasteriser's edge steps overflow on a polygon thousands of units wide at close range: wide quads go in strips)
        xs = [p[0] for p in pts]
        if len(pts) == 4 and max(xs) - min(xs) > STRIP:
            if abs(pts[1][0] - pts[0][0]) + abs(pts[3][0] - pts[2][0]) > abs(pts[3][0] - pts[0][0]) + abs(pts[2][0] - pts[1][0]):
                pts = [pts[1], pts[2], pts[3], pts[0]]             # (so that p0->p3 and p1->p2 are the edges that run along x)
            n = -(-(max(xs) - min(xs)) // STRIP)
            lerp = lambda p, q, t: tuple(p[i] + (q[i] - p[i]) * t // n for i in range(3))
            for k in range(n):
                self.quad([lerp(pts[0], pts[3], k), lerp(pts[1], pts[2], k), lerp(pts[1], pts[2], k + 1), lerp(pts[0], pts[3], k + 1)], mat, normal, flags)
            return
        vs, fs = self._room_for(len(pts))
        base = len(vs)
        vs.extend(tuple(int(c) for c in p) for p in pts)
        fs.append((len(pts), mat, flags, list(range(base, base + len(pts))), normal))

    def prop(self, x0, x1, z0, z1, h, top, side, front=None, glow=False, y0=0, solid=True):
        """A box from y0 to h: top, front (toward the camera), left and right sides, the front glowing if asked."""
        front = side if front is None else front
        x0, x1 = int(x0 * self.sx), int(x1 * self.sx)
        vs, fs = self._room_for(8)
        b = len(vs)
        a = list(range(b, b + 8))
        vs.extend(((x0, y0, z0), (x1, y0, z0), (x1, h, z0), (x0, h, z0), (x0, y0, z1), (x1, y0, z1), (x1, h, z1), (x0, h, z1)))
        fs.append((4, top, 0, [a[3], a[2], a[6], a[7]], (0, 1, 0)))
        fs.append((4, front, MF_GLOW if glow else 0, [a[0], a[1], a[2], a[3]], (0, 0, -1)))
        fs.append((4, side, 0, [a[0], a[3], a[7], a[4]], (-1, 0, 0)))
        fs.append((4, side, 0, [a[1], a[5], a[6], a[2]], (1, 0, 0)))
        if solid and h > 120:
            self.boxes.append((x0, z0, x1, z1))

    def floor_mark(self, x0, x1, z0, z1, mat, glow=False):
        """A flat patch on the floor (a rug, a pad, a stripe), sorted by its far edge so it lies on the floor."""
        y = 3
        x0, x1 = int(x0 * self.sx), int(x1 * self.sx)
        self.quad([(x0, y, z0), (x0, y, z1), (x1, y, z1), (x1, y, z0)], mat, (0, 1, 0), MF_BACK | (MF_GLOW if glow else 0))

    def wall_mark(self, x0, x1, y0, y1, z, mat, glow=False):
        """A flat patch on the back wall (a window, a screen, a poster)."""
        x0, x1 = int(x0 * self.sx), int(x1 * self.sx)
        # (one that starts at the floor sorts by its middle: by its far edge it ties with the wall behind it, and the tie is lost)
        self.quad([(x0, y0, z), (x0, y1, z), (x1, y1, z), (x1, y0, z)], mat, (0, 0, -1), (MF_BACK if y0 >= 100 else 0) | (MF_GLOW if glow else 0))

    def shell(self, hx, hz, floor, wall, ceil, side=None, windows=(), h=H):
        """The room's walls: floor, back wall, left and right walls, ceiling (the front is left open). The back wall is
        left open at each window (x0, y0, x1, y1; they do not overlap in x): the sky shows there (Room.window)."""
        side = wall if side is None else side
        self.quad([(-hx, 0, -hz), (-hx, 0, hz), (hx, 0, hz), (hx, 0, -hz)], floor, (0, 1, 0), MF_BACK | MF_IN)
        xs = sorted({-hx, hx} | {w[0] for w in windows} | {w[2] for w in windows})
        for a, b in zip(xs, xs[1:]):
            hole = [w for w in windows if w[0] <= a and b <= w[2]]
            spans = [(0, hole[0][1]), (hole[0][3], h)] if hole else [(0, h)]
            for y0, y1 in spans:
                if y1 > y0:
                    self.quad([(a, y0, hz), (a, y1, hz), (b, y1, hz), (b, y0, hz)], wall, (0, 0, -1), MF_BACK | MF_IN)
        self.quad([(-hx, 0, -hz), (-hx, h, -hz), (-hx, h, hz), (-hx, 0, hz)], side, (1, 0, 0), MF_BACK | MF_IN)
        self.quad([(hx, 0, hz), (hx, h, hz), (hx, h, -hz), (hx, 0, -hz)], side, (-1, 0, 0), MF_BACK | MF_IN)
        self.quad([(-hx, h, -hz), (hx, h, -hz), (hx, h, hz), (-hx, h, hz)], ceil, (0, -1, 0), MF_BACK | MF_IN)


class Room:
    def __init__(self, name, hx, hz, title, sx=1.0):
        self.name, self.title = name, title
        self.hx, self.hz = hx, hz
        self.sx = sx
        self.mesh = Mesh(name, sx)
        self.cams = []      # (px, py, pz, ty, tz, x0, x1, z0, z1, follow)
        self.uses = []      # (kind, arg, x, z, r, sx, sz, label, ly, flags); a U_LOOK's arg is its key in stwords.LOOKS
        self.crew = []      # (crew, x, z, yaw, cond)
        self.ceil_c, self.floor_c = (M_ROAD, 0), (M_ROAD, 1)     # (slot, level) of the clear behind the polygons: the picture's top half and its bottom half
        self.zmin = ZMIN
        self.scheme = 'std' # the room's colours: a key of SCHEMES
        self.windows = []   # (x0, y0, x1, y1): holes in the back wall (z = hz) where the sky shows
        self.sky = (0, 0)   # the part of the sky (stsky.py) its windows show: the screen's pixel (x, y) shows the sky's (x + ox, y + oy)
        self.ship = None    # (x, y, z, yaw, scale): the pilot's own Arwing stands here, in its paint (scale 256 = its size in the city)

    def cam(self, px, py, pz, ty, tz, x0, x1, z0, z1, follow=0):
        """A camera node: at (px, py, pz), looking at height ty, depth tz; it holds the walker while he is inside x0..x1,
        z0..z1. follow (0..256): the camera's x goes this share of the way with the walker's distance from the region's middle."""
        self.cams.append((px, py, pz, ty, tz, x0, x1, z0, z1, follow))

    def use(self, kind, arg, x, z, r, label='', ly=700, sx=0, sz=0, flags=0):
        k = self.sx
        self.uses.append((kind, arg, int(x * k), z, r, int(sx * k), sz, label, ly, flags))

    def look(self, key, x, z, r=240, ly=420):
        """Something to look at (stwords.LOOKS[key]): A within r of (x, z) reads it; a small mark hangs at height ly (0: none)."""
        assert key in W.LOOKS, key
        self.uses.append((U_LOOK, key, int(x * self.sx), z, r, 0, 0, W.LOOKS[key][0], ly, 0))

    def window(self, x0, y0, x1, y1):
        """A hole in the back wall where the sky shows. Call before the shell is built, or pass room.windows to Mesh.shell."""
        self.windows.append((x0, y0, x1, y1))

    def person(self, crew, x, z, yaw=0, cond=0):
        """A crew member stands here while cond holds (a stwords condition: 0 always). Two places for one crew member need
        conditions that never hold together. yaw: 0 faces away from the camera (+z), 32768 faces it."""
        self.crew.append((crew, int(x * self.sx), z, yaw & 0xffff, cond))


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


HX, HZ = 1500, 1000                 # an ordinary room, 3000 by 2000 (drawn 2500 wide: SX stretches it)
SX = 1.2
STD_CAM = lambda r, cx=0: (cx, 1100, -r.hz - 450, 250, 600)      # one camera just outside the open front


def std_room(name, title, floor, wall, ceil, side=None, hx=HX, hz=HZ, sx=SX, windows=()):
    r = Room(name, hx, hz, title, sx)
    r.windows = list(windows)
    r.mesh.shell(hx, hz, floor, wall, ceil, side, windows=windows)
    r.ceil_c, r.floor_c = (ceil, 0), (floor, 1)
    return r


ZMIN = -560                          # the nearest the walker may come: below that the floor is under the bottom of the picture


def door_front(r, to, label, sx=0):
    """The way out: a lit pad on the near floor, the trigger on it, and where one arrives from `to` (well clear of it)."""
    r.mesh.floor_mark(sx - 260, sx + 260, -650, -380, M_ACCENT, glow=True)
    r.use(U_DOOR, to, sx, -515, 270, label=label, ly=40, sx=sx, sz=140)


def build_rooms():
    """The rooms by number. THESE ARE STAND-INS (the old rooms on the new interface, with one example of each new thing):
    the real rooms replace them."""
    rooms = {}

    # ---- the hub: a long hall, the hangar door at its left end, a door in the back wall for each room, the lift at its right end ----
    hx, hz = 2800, 1000
    r = std_room('HUB', 'FOX STATION', M_ROAD, M_TEAL, M_ROAD, M_STEEL, hx=hx, hz=hz, sx=1.0)
    m = r.mesh
    for i, x in enumerate((-2000, -1330, -660, 10, 680, 1350, 2020)):      # seven doors, 670 apart
        m.wall_mark(x - 230, x + 230, 0, 760, hz - 4, M_GLASS if i != 6 else M_ROAD)
        m.wall_mark(x - 260, x + 260, 760, 800, hz - 4, M_ACCENT)
    m.floor_mark(-hx + 40, -hx + 560, -300, 300, M_ACCENT)               # the hangar pad
    m.floor_mark(hx - 560, hx - 40, -300, 300, M_GLOW)                   # the lift
    m.floor_mark(-2400, 2400, -60, 60, M_CONCRETE)                        # a stripe along the hall
    m.prop(-hx + 60, -hx + 260, 520, 920, 520, M_STEEL, M_CONCRETE)       # lockers at the left end
    m.prop(-1500, -1300, 520, 700, 420, M_STEEL, M_ROAD, M_GLASS, glow=True)   # the crew files console
    m.prop(-120, 120, -460, -260, 300, M_ACCENT, M_STEEL)                 # a bench
    r.person(W.SABLE, -1000, 300, 32768)
    r.cam(-1500, 1120, -hz - 520, 160, 300, -hx, -750, -hz, hz, follow=96)
    r.cam(0, 1120, -hz - 520, 160, 300, -1050, 1050, -hz, hz, follow=96)
    r.cam(1500, 1120, -hz - 520, 160, 300, 750, hx, -hz, hz, follow=96)
    r.use(U_DOOR, HANGAR, -hx + 300, 0, 300, label='HANGAR', ly=700, sx=-hx + 760, sz=0)
    r.use(U_DOOR, DECK, hx - 300, 0, 300, label='DECK', ly=700, sx=hx - 760, sz=0)
    labels = ['OPS', 'SHOP', 'NAV', 'REST', 'HALL', 'COMMS', 'BUNKS']
    for i, x in enumerate((-2000, -1330, -660, 10, 680, 1350, 2020)):
        r.use(U_DOOR, OPS + i, x, hz - 180, 260, label=labels[i], ly=860, sx=x, sz=hz - 760)
    r.use(U_TERM, T_FILES, -1400, 330, 300, label='CREW FILES', ly=620)
    r.look('hub_lockers', -hx + 160, 380)
    r.look('hub_plant', 0, -200)
    rooms[HUB] = r

    # ---- ops: the briefing table, a board of contracts, Rook ----
    r = std_room('OPS', 'OPS', M_ROAD, M_STEEL, M_ROAD, M_STEEL)
    m = r.mesh
    m.floor_mark(-700, 700, 160, 900, M_STEEL)
    m.prop(-520, 520, 330, 730, 430, M_TEAL, M_STEEL)                      # the table
    m.prop(-420, 420, 560, 700, 520, M_GLASS, M_STEEL, glow=True, y0=430, solid=False)   # the map on it
    m.prop(-1180, -760, 850, 950, 880, M_STEEL, M_ROAD, M_GLASS, glow=True)    # the contracts board
    m.prop(760, 1180, 850, 950, 880, M_STEEL, M_ROAD, M_GLASS, glow=True)      # the travel list
    m.wall_mark(-300, 300, 600, 1000, 1000 - 4, M_STEEL)
    m.wall_mark(-260, 260, 640, 960, 1000 - 6, M_GLOW, glow=True)
    r.cam(*STD_CAM(r), -r.hx, r.hx, -r.hz, r.hz)
    r.person(W.ROOK, -240, 200, 32768, cond=W.NOT(W.FF))
    r.use(U_TERM, T_CONTRACT, -970, 730, 340, label='CONTRACTS', ly=980)
    r.use(U_TERM, T_TRAVEL, 970, 730, 340, label='TRAVEL', ly=980)
    r.use(U_TERM, T_BRIEF, 0, 130, 280, label='BRIEFING', ly=700)
    r.look('ops_tea', 1100, 300)
    door_front(r, HUB, 'HUB')
    rooms[OPS] = r

    # ---- the workshop: Pip, the bench of upgrades, the paint rack, the Arwing ----
    r = std_room('WORKSHOP', 'WORKSHOP', M_CONCRETE, M_CREAM, M_ROAD, M_CONCRETE)
    m = r.mesh
    m.floor_mark(-500, 500, 100, 800, M_ROAD)                              # the Arwing's pad
    m.prop(-1180, -700, 800, 960, 520, M_ACCENT, M_STEEL, M_STEEL)       # the bench
    m.prop(-1180, -980, 330, 700, 880, M_STEEL, M_ROAD, M_GLASS, glow=True)   # upgrades console
    m.prop(700, 1180, 800, 960, 560, M_ACCENT, M_STEEL)                  # parts shelf
    m.prop(960, 1180, 330, 700, 880, M_STEEL, M_ROAD, M_GLASS, glow=True)      # paint console
    m.wall_mark(-450, 450, 500, 1000, 1000 - 4, M_STEEL)
    r.ship = (0, 120, 450, 40000, 256)
    r.cam(*STD_CAM(r), -r.hx, r.hx, -r.hz, r.hz)
    r.person(W.PIP, 420, 380, 36000)
    r.person(W.DUSTY, -420, 300, 30000, cond=W.CUR(6))
    r.use(U_TERM, T_SHOP, -1060, 200, 360, label='UPGRADES', ly=1000)
    r.use(U_TERM, T_PAINT, 1060, 200, 360, label='PAINT', ly=1000)
    r.look('ws_arwing', 0, 60)
    door_front(r, HUB, 'HUB')
    rooms[WORKSHOP] = r

    # ---- nav: the holo table in the middle, Nova ----
    r = std_room('NAV', 'NAV', M_ROAD, M_ROAD, M_ROAD, M_STEEL)
    m = r.mesh
    m.floor_mark(-800, 800, 100, 900, M_STEEL)
    m.prop(-600, 600, 330, 750, 380, M_STEEL, M_ROAD)
    m.prop(-500, 500, 400, 680, 440, M_GLASS, M_GLASS, M_GLOW, glow=True, y0=380, solid=False)
    m.prop(-1180, -900, 780, 960, 800, M_STEEL, M_ROAD, M_GLASS, glow=True)
    m.prop(900, 1180, 780, 960, 800, M_STEEL, M_ROAD, M_GLASS, glow=True)
    m.wall_mark(-1000, 1000, 380, 1050, 1000 - 4, M_ROAD)
    m.wall_mark(-940, 940, 420, 1010, 1000 - 6, M_GLASS, glow=True)
    r.cam(*STD_CAM(r), -r.hx, r.hx, -r.hz, r.hz)
    r.person(W.NOVA, 760, 360, 30000)
    r.use(U_TERM, T_MAP, 0, 120, 360, label='HOLO MAP', ly=760)
    door_front(r, HUB, 'HUB')
    rooms[NAV] = r

    # ---- the lounge: a couch, a long window on the stars, Dusty ----
    r = std_room('LOUNGE', 'LOUNGE', M_PLAZA, M_BRICK, M_ROAD, M_BRICK, windows=[(-1000, 420, 1000, 980)])
    r.sky = (120, 70)
    m = r.mesh
    m.floor_mark(-800, 800, 150, 850, M_BRICK)
    m.prop(-700, 700, 760, 940, 360, M_TEAL, M_TEAL, M_STEEL)          # the couch
    m.prop(-360, 360, 300, 560, 300, M_CREAM, M_STEEL)                   # a low table
    m.prop(850, 1120, 700, 960, 940, M_STEEL, M_ROAD, M_GLASS, glow=True)    # the recap screen
    m.prop(-1150, -960, 160, 360, 420, M_ACCENT, M_STEEL)                # a stool
    r.cam(*STD_CAM(r), -r.hx, r.hx, -r.hz, r.hz)
    r.person(W.DUSTY, -560, 520, 20000, cond=W.NOT(W.CUR(6)))
    r.use(U_TERM, T_RECAP, 985, 560, 340, label='RECAP', ly=1000)
    r.look('lounge_window', 0, 620)
    door_front(r, HUB, 'HUB')
    rooms[LOUNGE] = r

    # ---- the trophy hall: plinths with medals along the wall, Quill ----
    r = std_room('TROPHIES', 'TROPHY HALL', M_CREAM, M_CREAM, M_ROAD, M_STEEL)
    m = r.mesh
    m.floor_mark(-500, 500, -600, 900, M_ACCENT)
    for k, x in enumerate((-1000, -400, 200, 800)):
        m.prop(x, x + 220, 700, 920, 520, M_STEEL, M_CONCRETE, M_STEEL)
        m.prop(x + 40, x + 180, 740, 880, 700, M_ACCENT, M_ACCENT, M_ACCENT, glow=True, y0=520, solid=False)
    m.prop(-1180, -1000, 160, 700, 300, M_STEEL, M_ROAD)
    r.cam(*STD_CAM(r), -r.hx, r.hx, -r.hz, r.hz)
    r.person(W.QUILL, 640, 320, 33000)
    r.use(U_TERM, T_TROPHY, -560, 560, 380, label='MEDALS', ly=760)
    door_front(r, HUB, 'HUB')
    rooms[TROPHY] = r

    # ---- comms: banks of screens, Juno ----
    r = std_room('COMMS', 'COMMS', M_ROAD, M_STEEL, M_ROAD, M_STEEL)
    m = r.mesh
    m.prop(-1180, -520, 820, 960, 760, M_STEEL, M_ROAD, M_GLASS, glow=True)
    m.prop(520, 1180, 820, 960, 760, M_STEEL, M_ROAD, M_GLASS, glow=True)
    m.prop(-260, 260, 700, 960, 420, M_STEEL, M_ROAD)
    m.prop(-200, 200, 760, 940, 620, M_GLASS, M_GLASS, M_GLOW, glow=True, y0=420, solid=False)
    m.wall_mark(-700, 700, 700, 1100, 1000 - 4, M_ROAD)
    m.prop(-1180, -980, 200, 520, 640, M_STEEL, M_ROAD, M_GLASS, glow=True)
    r.cam(*STD_CAM(r), -r.hx, r.hx, -r.hz, r.hz)
    r.person(W.JUNO, -520, 500, 35000)
    r.use(U_TERM, T_COMMS, 0, 520, 380, label='COMMS', ly=760)
    r.use(U_TERM, T_MSGS, -1060, 380, 330, label='MESSAGES', ly=760)
    door_front(r, HUB, 'HUB')
    rooms[COMMS] = r

    # ---- the quarters: a bunk, a desk, Kestrel (the door opens when she joins) ----
    r = std_room('QUARTERS', 'QUARTERS', M_PLAZA, M_CONCRETE, M_ROAD, M_CONCRETE)
    m = r.mesh
    m.floor_mark(-700, 700, 150, 800, M_STEEL)
    m.prop(-1180, -600, 600, 960, 360, M_STUNT, M_STEEL, M_STEEL)       # the bunk
    m.prop(500, 1180, 800, 960, 520, M_ACCENT, M_STEEL)                # a desk
    m.prop(700, 1000, 840, 940, 880, M_STEEL, M_ROAD, M_GLASS, glow=True, y0=520, solid=False)
    m.wall_mark(-300, 300, 520, 1020, 1000 - 4, M_STEEL)
    m.wall_mark(-260, 260, 560, 980, 1000 - 6, M_STUNT)
    r.cam(*STD_CAM(r), -r.hx, r.hx, -r.hz, r.hz)
    r.person(W.KESTREL, 320, 420, 30000)
    r.use(U_TERM, T_LOG, 0, 130, 340, label='KESTREL LOG', ly=700)
    door_front(r, HUB, 'HUB')
    rooms[QUARTERS] = r

    # ---- the observation deck: one long window on the world, a telescope, a bench ----
    scheme('deck', s1=ramp((34, 38, 60)), s10=ramp((70, 78, 104)))
    r = std_room('DECK', 'OBSERVATION DECK', M_ROAD, M_STEEL, M_ROAD, M_STEEL, hx=1700, hz=700, sx=1.0, windows=[(-1500, 260, 1500, 1080)])
    r.scheme = 'deck'
    r.sky = (60, 60)
    m = r.mesh
    m.prop(-1500, 1500, 640, 680, 260, M_STEEL, M_ROAD, solid=False)    # the rail under the glass
    m.prop(-400, 400, 300, 440, 200, M_ACCENT, M_STEEL)                   # a bench
    m.prop(900, 1020, 420, 540, 520, M_GLOW, M_STEEL)                     # the telescope
    r.cam(0, 900, -r.hz - 620, 300, 400, -r.hx, r.hx, -r.hz, r.hz, follow=128)
    r.person(W.ROOK, -700, 420, 0, cond=W.FF)
    r.look('deck_scope', 960, 300)
    r.look('deck_bench', 0, 160)
    r.look('deck_light', -900, 500)
    door_front(r, HUB, 'HUB')
    rooms[DECK] = r

    return rooms


# ---- a look at a room, as the game would draw it ----
SUN = (6553, 13107, 7372)
FOCAL = 136
PSCALE = 384                         # stationdraw.c: everybody aboard is drawn 1.5 times the size of the city's people


def level(normal, glow=False):
    """The light level (0..3) the renderer gives a face (model.c's model_draw)."""
    if glow:
        return 3
    n = [int(round(c * 16384)) for c in normal]
    l = (n[0] * SUN[0] + n[1] * SUN[1] + n[2] * SUN[2]) >> 14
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


def clip_near(poly, near=24):
    out = []
    for i, a in enumerate(poly):
        b = poly[(i + 1) % len(poly)]
        if a[2] >= near:
            out.append(a)
        if (a[2] >= near) != (b[2] >= near):
            t = (near - a[2]) / (b[2] - a[2])
            out.append(tuple(a[k] + (b[k] - a[k]) * t for k in range(3)))
    return out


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


def view(room, cam_i=0, walker=None, now=(), panel=False, sky_map=None, shown=None):
    """The room as the game draws it, a 240 x 160 PIL picture: from camera node cam_i, with the crew whose conditions hold
    in `now`, the pilot at walker (x, z, yaw) if given, the sky in its windows, and the dialogue panel's place if asked."""
    from PIL import Image, ImageDraw
    import stpal
    import stpeople
    import stsky
    shown = shown or stpal.shown()
    colors = SCHEMES[room.scheme]
    cam = cam_at(room.cams[cam_i], walker)
    img = Image.new('RGB', (240, 160), shown(*colors[room.ceil_c[0]][room.ceil_c[1]]))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 80, 239, 159], fill=shown(*colors[room.floor_c[0]][room.floor_c[1]]))
    if room.windows:
        sky = stsky.image(sky_map, shown)
        for (x0, y0, x1, y1) in room.windows:
            pts = [screen(project(q, cam)) for q in ((x0, y0, room.hz), (x0, y1, room.hz), (x1, y1, room.hz), (x1, y0, room.hz))]
            bx0, bx1 = max(0, int(min(q[0] for q in pts)) & ~3), min(240, (int(max(q[0] for q in pts)) + 4) & ~3)
            by0, by1 = max(0, int(min(q[1] for q in pts))), min(160, int(max(q[1] for q in pts)) + 1)
            if bx1 > bx0 and by1 > by0:
                ox, oy = room.sky
                img.paste(sky.crop((bx0 + ox, by0 + oy, bx1 + ox, by1 + oy)), (bx0, by0))
    polys = []

    def add(vs, fs, palette):
        for (n, mat, flags, idx, normal) in fs:
            v0 = vs[idx[0]]
            c = (v0[0] - cam[0], v0[1] - cam[1], v0[2] - cam[2])
            if not flags & MF_TWO and normal[0] * c[0] + normal[1] * c[1] + normal[2] * c[2] >= 0:
                continue                                   # (seen from behind: culled, as model_draw does)
            pts = clip_near([project(vs[i], cam) for i in idx])
            if len(pts) < 3:
                continue
            zs = [q[2] for q in pts]
            key = max(zs) if flags & MF_BACK else sum(zs) / len(zs)
            polys.append((key, [screen(q) for q in pts], shown(*palette[mat][level(normal, flags & MF_GLOW)])))

    for vs, fs in room.mesh.parts:
        add(vs, fs, colors)
    figs = stpeople.figures()

    def figure(who, x, z, yaw, pose=0):
        f = figs[who]
        k = f['scale'] * PSCALE / 65536
        t = yaw * math.pi / 32768
        cs, sn = math.cos(t), math.sin(t)
        turn = lambda q: (q[0] * cs + q[2] * sn, q[1], -q[0] * sn + q[2] * cs)
        pal = dict(STD)
        pal.update(f['palette'])
        for vs, fs in f['poses'][pose]:
            wv = [(x + q[0] * k, q[1] * k, z + q[2] * k) for q in map(turn, vs)]
            add(wv, [(n, mat, flags, idx, turn(normal)) for (n, mat, flags, idx, normal) in fs], pal)

    for (who, x, z, yaw, cond) in room.crew:
        if holds(cond, now):
            if walker and (walker[0] - x) ** 2 + (walker[1] - z) ** 2 < 500 ** 2:     # (near the pilot they turn to him)
                yaw = int(math.atan2(walker[0] - x, walker[1] - z) * 32768 / math.pi) & 0xf000
            figure(who, x, z, yaw)
    if walker:
        figure(W.FOX, walker[0], walker[1], walker[2] if len(walker) > 2 else 0)
    for key, pts, col in sorted(polys, key=lambda t: -t[0]):
        d.polygon(pts, fill=col)
    if panel:
        d.rectangle([2, 104, 237, 157], fill=(16, 16, 20), outline=(60, 60, 70))
        d.rectangle([5, 107, 52, 154], outline=(90, 90, 100))
    return img


def sheet(rooms, out, which=None):
    """Pictures of the rooms (all, or the one named) in a folder: each camera with the pilot at a few places, and one with the dialogue's panel."""
    os.makedirs(out, exist_ok=True)
    for k, r in rooms.items():
        if which and which not in ('all', r.name):
            continue
        now = {c[4] for c in r.crew if c[4] and not c[4] & 0x80}
        for i, c in enumerate(r.cams):
            mid = (c[5] + c[6]) // 2
            spots = [(mid, 0, 0), (max(c[5] + 200, -r.hx + 200), r.zmin + 60, 49152), (min(c[6] - 200, r.hx - 200), r.hz - 400, 16384)]
            for j, w in enumerate(spots):
                view(r, i, w).resize((720, 480), 0).save('%s/%s_%d%c.png' % (out, r.name.lower(), i, 'abc'[j]))
        if now:
            view(r, 0, (0, 0, 0), now=now).resize((720, 480), 0).save('%s/%s_story.png' % (out, r.name.lower()))
        if r.crew:
            who, x, z = r.crew[0][:3]
            view(r, 0, (x + 180, z - 220, 57344), panel=True).resize((720, 480), 0).save('%s/%s_talk.png' % (out, r.name.lower()))


def check(rooms, complete=False):
    """What every set of rooms must keep. complete: also that every thing to look at (stwords.LOOKS) has its place."""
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
        for vs, fs in m.parts:
            assert len(vs) <= MAX_V
            for f in fs:
                assert all(0 <= i < len(vs) for i in f[3]) and 3 <= f[0] <= 6 and 0 <= f[1] < 16
            for x, y, z in vs:
                assert abs(x) < 32000 and abs(y) < 32000 and abs(z) < 32000
        for c in r.cams:
            assert len(c) == 10 and -32768 <= min(c) and max(c) < 32768 and 0 <= c[9] <= 256, r.name
        assert len(r.windows) <= 3, r.name
        for i, (x0, y0, x1, y1) in enumerate(r.windows):
            assert -r.hx <= x0 < x1 <= r.hx and 0 <= y0 < y1 <= 2000, '%s: window %d' % (r.name, i)
            assert all(x1 <= o[0] or o[2] <= x0 for o in r.windows[i + 1:]), '%s: windows overlap in x' % r.name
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


if __name__ == '__main__':
    rooms = build_rooms()
    check(rooms)
    for k, r in rooms.items():
        print('%-9s %3d verts %3d faces %d parts %2d boxes %d cams %2d uses %d crew %d windows' % (
            r.name, len(r.mesh.v), len(r.mesh.f), len(r.mesh.parts), len(r.mesh.boxes), len(r.cams), len(r.uses), len(r.crew), len(r.windows)))
    if len(sys.argv) > 2:
        sheet(rooms, sys.argv[2], sys.argv[1])
