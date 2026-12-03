"""The crew's faces: a portrait of each for the dialogue (48 x 48, in three moods) and for the crew files (64 x 64), drawn
here from shapes so that nothing but this text is kept in the repository. station.py packs them into st_blob in the
screen's colours (the nearest Payback's palette has: see stpal.py), and station.c draws them.

portraits() -> {who: {'talk': [calm, glad, grave], 'file': picture}}
    who       stwords.ROOK .. SABLE, FOX, VEX (the pilot and the pirate captain have a file picture only: 'talk' is [])
    picture   rows of (r, g, b), 8 bits a channel: 48 rows of 48 for the dialogue, 64 rows of 64 for the files; no holes
Flat colours (the screen has 232 of them and no blending), at most MAX_COLORS a picture.

How a picture is made: a person is a function that draws shapes (polygons, ellipses, smooth closed curves, lines) on a
Pic in "units" (48 units = the side of a dialogue portrait; a file portrait is a wider window on the same drawing, so it
shows more of the shoulders). A Pic samples every pixel SS x SS times and gives it the colour most of its samples have:
no blending, so an edge is a clean step and a picture keeps to the few flat colours it was drawn with. Thin lines and
dots are snapped to whole pixels. `group` draws a dark line round everything drawn inside it (the head's outline),
`clip` keeps what is drawn inside a shape (the shade on a cheek, an eye under its lid), `at` turns or moves a part (ears
that droop, a head that tilts).

A look at home: python3 tools/content/stfaces.py OUTDIR writes sheets of every face at 1x and 4x; with
STATION_PALETTE=<json> (see stpal.py) they show the colours the screen will really use.
"""
import math
import os
import sys
from contextlib import contextmanager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stwords as W                    # noqa: E402

SS = 4                                 # samples a side in a pixel
MAX_COLORS = 24                        # the most colours one picture may use
TALK, FILE = 48, 64                    # the side of a dialogue portrait and of a file portrait, in pixels
MID = [SS * j + i for j in (SS // 2 - 1, SS // 2) for i in (SS // 2 - 1, SS // 2)]     # a pixel's four middle samples


# ---- curves ----
def spline(pts, closed=True, steps=6):
    """A smooth curve through the points (Catmull-Rom), as a list of points. A point written (x, y, 1) is a corner."""
    n = len(pts)
    out = []
    for i in range(n if closed else n - 1):
        p1, p2 = pts[i], pts[(i + 1) % n]
        p0 = p1 if len(p1) > 2 or (not closed and i == 0) else pts[(i - 1) % n]
        p3 = p2 if len(p2) > 2 or (not closed and i == n - 2) else pts[(i + 2) % n]
        for s in range(steps):
            t = s / steps
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[k] + (p2[k] - p0[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2 +
                                    (3 * p1[k] - p0[k] - 3 * p2[k] + p3[k]) * t3) for k in (0, 1)))
    if not closed:
        out.append(tuple(pts[-1][:2]))
    return out


def oval(cx, cy, rx, ry, rot=0.0, n=28, a0=0.0, a1=360.0):
    """An ellipse (or the arc of one from a0 to a1 degrees, clockwise on the screen from 3 o'clock) as points."""
    cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
    out = []
    full = a1 - a0 >= 360
    for i in range(n if full else n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        x, y = rx * math.cos(a), ry * math.sin(a)
        out.append((cx + x * cr - y * sr, cy + x * sr + y * cr))
    return out


# ---- the picture ----
class Pic:
    def __init__(self, n=TALK, win=(0.0, 0.0, 48.0)):
        """n pixels a side, showing the square of the drawing whose corner is (win[0], win[1]) and whose side is win[2] units."""
        self.n, self.m = n, n * SS
        k = self.m / win[2]
        self.px = n / win[2]                           # pixels a unit
        self.tf = [(k, 0.0, 0.0, k, -win[0] * k, -win[1] * k)]
        self.buf = [bytearray(self.m) for _ in range(self.m)]
        self.rgb = [None]                              # colour number -> (r, g, b); 0 is "nothing drawn yet"
        self.ids = {}
        self.rec = None                                # the spans of the group being drawn
        self.mask = None                               # the clip: for each sample row, the runs that may be drawn

    # -- plumbing --
    def _id(self, col):
        i = self.ids.get(col)
        if i is None:
            assert len(col) == 3 and all(isinstance(v, int) and 0 <= v <= 255 for v in col), col
            i = self.ids[col] = len(self.rgb)
            self.rgb.append(col)
            assert i < 256
        return i

    def _pt(self, p):
        a, b, c, d, e, f = self.tf[-1]
        return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)

    def _span(self, j, i0, i1, cid):
        if self.mask is not None:
            for (a, b) in self.mask[j]:
                if a < i1 and b > i0:
                    self._put(j, max(a, i0), min(b, i1), cid)
        else:
            self._put(j, i0, i1, cid)

    def _put(self, j, i0, i1, cid):
        if self.rec is not None:
            self.rec.append((j, i0, i1, cid))
        else:
            self.buf[j][i0:i1] = bytes((cid,)) * (i1 - i0)

    def _runs(self, pts):
        """The sample runs of a polygon (even-odd): {row: [(i0, i1), ...]}; pts are in samples."""
        m = self.m
        cross = {}
        for k in range(len(pts)):
            (x0, y0), (x1, y1) = pts[k - 1], pts[k]
            if y0 > y1:
                x0, y0, x1, y1 = x1, y1, x0, y0
            j0, j1 = max(0, math.ceil(y0 - 0.5)), min(m, math.ceil(y1 - 0.5))
            if j0 >= j1:
                continue
            s = (x1 - x0) / (y1 - y0)
            x = x0 + (j0 + 0.5 - y0) * s
            for j in range(j0, j1):
                cross.setdefault(j, []).append(x)
                x += s
        runs = {}
        for j, xs in cross.items():
            xs.sort()
            row = []
            for k in range(0, len(xs) - 1, 2):
                i0, i1 = max(0, math.ceil(xs[k] - 0.5)), min(m, math.ceil(xs[k + 1] - 0.5))
                if i0 < i1:
                    row.append((i0, i1))
            if row:
                runs[j] = row
        return runs

    def _pixel(self, x, y, cid):
        """A whole pixel (if its middle is inside the clip)."""
        if not (0 <= x < self.n and 0 <= y < self.n):
            return
        if self.mask is not None:
            mid = x * SS + SS // 2
            if not any(a <= mid < b for (a, b) in self.mask[y * SS + SS // 2]):
                return
        for j in range(y * SS, y * SS + SS):
            self._put(j, x * SS, x * SS + SS, cid)

    # -- shapes --
    def poly(self, pts, col):
        cid = self._id(col)
        for j, row in self._runs([self._pt(p) for p in pts]).items():
            for (i0, i1) in row:
                self._span(j, i0, i1, cid)

    def ell(self, cx, cy, rx, ry, col, rot=0.0):
        self.poly(oval(cx, cy, rx, ry, rot), col)

    def blob(self, pts, col, steps=6):
        self.poly(spline(pts, True, steps), col)

    def rect(self, x0, y0, x1, y1, col):
        self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], col)

    def dot(self, x, y, col):
        """The one pixel under a point of the drawing."""
        sx, sy = self._pt((x, y))
        self._pixel(int(sx // SS), int(sy // SS), self._id(col))

    def block(self, x, y, col, w=2, h=2):
        """w x h whole pixels, the top left one under a point of the drawing: a button or a pip, crisp at either size."""
        sx, sy = self._pt((x, y))
        cid = self._id(col)
        for j in range(h):
            for i in range(w):
                self._pixel(int((sx + 0.01) // SS) + i, int((sy + 0.01) // SS) + j, cid)

    def line(self, pts, col, w=1.0, smooth=False, closed=False):
        """A line through the points, w units wide. Up to a pixel and a half wide it is drawn pixel by pixel, one pixel
        thick with no doubled corners; wider, as a filled band with round ends."""
        if smooth and len(pts) > 2:
            pts = spline(pts, closed, 8)
            closed = False if not closed else True
        if closed:
            pts = list(pts) + [pts[0]]
        if w * self.px < 1.5:
            cid = self._id(col)
            path = []
            sp = [self._pt(p) for p in pts]
            for k in range(len(sp) - 1):
                (x0, y0), (x1, y1) = sp[k], sp[k + 1]
                n = max(1, int(max(abs(x1 - x0), abs(y1 - y0)) / (SS / 4.0)) + 1)
                for s in range(n + 1):
                    q = (int((x0 + (x1 - x0) * s / n) // SS), int((y0 + (y1 - y0) * s / n) // SS))
                    if not path or path[-1] != q:
                        path.append(q)
            k = 1
            while k < len(path) - 1:                   # no L-shaped corners: drop the pixel in the elbow
                (ax, ay), (bx, by), (cx, cy) = path[k - 1], path[k], path[k + 1]
                if abs(ax - cx) == 1 and abs(ay - cy) == 1 and (bx == ax or bx == cx) and (by == ay or by == cy):
                    del path[k]
                else:
                    k += 1
            for (x, y) in path:
                self._pixel(x, y, cid)
            return
        r = w / 2.0
        for k in range(len(pts) - 1):
            (x0, y0), (x1, y1) = pts[k][:2], pts[k + 1][:2]
            d = math.hypot(x1 - x0, y1 - y0)
            if d > 1e-6:
                nx, ny = -(y1 - y0) / d * r, (x1 - x0) / d * r
                self.poly([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], col)
            self.poly(oval(x0, y0, r, r, n=10), col)
        self.poly(oval(pts[-1][0], pts[-1][1], r, r, n=10), col)

    # -- contexts --
    @contextmanager
    def at(self, rot=0.0, about=(0.0, 0.0), dx=0.0, dy=0.0, sx=1.0, sy=1.0):
        """Inside, the drawing is scaled by (sx, sy) and turned rot degrees (clockwise on the screen) about a point, then moved."""
        cr, sr = math.cos(math.radians(rot)), math.sin(math.radians(rot))
        la, lb, lc, ld = cr * sx, sr * sx, -sr * sy, cr * sy
        le, lf = about[0] + dx - la * about[0] - lc * about[1], about[1] + dy - lb * about[0] - ld * about[1]
        a, b, c, d, e, f = self.tf[-1]
        self.tf.append((a * la + c * lb, b * la + d * lb, a * lc + c * ld, b * lc + d * ld, a * le + c * lf + e, b * le + d * lf + f))
        try:
            yield
        finally:
            self.tf.pop()

    @contextmanager
    def clip(self, *shapes):
        """Inside, only what falls in the shapes (lists of points; within the clip already set, if any) is drawn."""
        new = [[] for _ in range(self.m)]
        for pts in shapes:
            for j, row in self._runs([self._pt(p) for p in pts]).items():
                if self.mask is None:
                    new[j].extend(row)
                else:
                    for (i0, i1) in row:
                        new[j].extend((max(a, i0), min(b, i1)) for (a, b) in self.mask[j] if a < i1 and b > i0)
        old, self.mask = self.mask, new
        try:
            yield
        finally:
            self.mask = old

    @contextmanager
    def group(self, ink):
        """Inside, everything drawn is one cut-out: a one-pixel line of `ink` is drawn round it, under it, and a pixel
        that is half or more the cut-out's is the cut-out's alone (what lies behind never shows through its edge)."""
        assert self.rec is None
        self.rec = []
        try:
            yield
        finally:
            spans, self.rec = self.rec, None
            n, m = self.n, self.m
            tmp = [bytearray(m) for _ in range(m)]
            for (j, i0, i1, cid) in spans:
                tmp[j][i0:i1] = b'\1' * (i1 - i0)
            full = SS * SS
            cover = [[sum(tmp[y * SS + a][x * SS:x * SS + SS].count(1) for a in range(SS)) for x in range(n)] for y in range(n)]
            inside = [[2 * v >= full for v in row] for row in cover]
            cid = self._id(ink)
            for y in range(n):
                for x in range(n):
                    if not inside[y][x] and ((x and inside[y][x - 1]) or (x + 1 < n and inside[y][x + 1]) or
                                             (y and inside[y - 1][x]) or (y + 1 < n and inside[y + 1][x])):
                        for j in range(y * SS, y * SS + SS):
                            self.buf[j][x * SS:x * SS + SS] = bytes((cid,)) * SS
            for (j, i0, i1, cid) in spans:
                self.buf[j][i0:i1] = bytes((cid,)) * (i1 - i0)
            # a pixel on the cut-out's edge is the cut-out's all over, so that what lies behind can never win it
            for y in range(n):
                for x in range(n):
                    if inside[y][x] and cover[y][x] < full:
                        at = [(j, i) for j in range(y * SS, y * SS + SS) for i in range(x * SS, x * SS + SS)]
                        own = [self.buf[j][i] if tmp[j][i] else 0 for (j, i) in at]
                        top = max(set(own) - {0}, key=lambda v: (own.count(v), sum(own[k] == v for k in MID), v))
                        for (j, i) in at:
                            if not tmp[j][i]:
                                self.buf[j][i] = top

    # -- the result --
    def rows(self):
        """The picture: n rows of n (r, g, b). Every pixel takes the colour most of its samples have."""
        n, buf, rgb = self.n, self.buf, self.rgb
        full = SS * SS
        out = []
        for y in range(n):
            rs = buf[y * SS:y * SS + SS]
            row = []
            for x in range(n):
                b = b''.join(r[x * SS:x * SS + SS] for r in rs)
                c = b[0]
                if b.count(c) != full:
                    # the most samples; then the most of the four in the middle; then the colour made last
                    c = max(set(b), key=lambda v: (b.count(v), sum(b[i] == v for i in MID), v))
                assert c, 'a hole at %d, %d' % (x, y)
                row.append(rgb[c])
            out.append(row)
        return out


# ---- parts every face shares ----
INK = (32, 24, 16)                     # the line round a head
BLACK, WHITE = (8, 8, 8), (255, 255, 255)


def cut(pts, px, py, nx, ny):
    """The part of a convex polygon on the side of the line through (px, py) that its normal (nx, ny) points to."""
    out = []
    for k in range(len(pts)):
        a, b = pts[k - 1], pts[k]
        da, db = (a[0] - px) * nx + (a[1] - py) * ny, (b[0] - px) * nx + (b[1] - py) * ny
        if da >= 0:
            out.append(a)
        if (da < 0) != (db < 0):
            t = da / (da - db)
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def eye(c, x, y, rx, ry, iris, look=(0.0, 0.0), top=0.0, bot=0.0, slant=0.0, white=WHITE, pupil=BLACK, ir=None, pr=None,
        lash=INK, lw=1.0, glint=(1.0, -1.0), rot=0.0, under=None):
    """An eye. The opening is an oval cut by the lids: top and bot say how far the upper and the lower lid have closed
    (0 open .. 1 shut), slant turns the upper lid (degrees; positive lowers its right end). look moves the iris."""
    o = oval(x, y, rx, ry, rot, 20)
    s = math.radians(slant)
    if top > 0:
        o = cut(o, x, y - ry + 2 * ry * top, -math.sin(s), math.cos(s))
    if bot > 0:
        o = cut(o, x, y + ry - 2 * ry * bot, 0.0, -1.0)
    if len(o) < 3:
        return
    if lash:
        c.poly([(px, py - lw) for (px, py) in o], lash)
    if under:
        c.poly([(px, py + 0.8) for (px, py) in o], under)
    c.poly(o, white)
    ir = ir or min(rx, ry) * 0.8
    with c.clip(o):
        c.ell(x + look[0], y + look[1], ir, ir, iris)
        # A shaded upper iris gives depth; tiny eyes keep their original treatment.
        if ir >= 2.2:
            ring = oval(x + look[0], y + look[1], ir, ir, n=20)
            upper = cut(ring, x, y + look[1] - ir * 0.18, 0.0, -1.0)
            if len(upper) >= 3:
                c.poly(upper, tuple(int(v * 0.68) for v in iris))
        if pupil and pr != 0:
            c.ell(x + look[0], y + look[1], pr or ir * 0.55, pr or ir * 0.55, pupil)
        if glint:
            c.dot(x + look[0] + glint[0], y + look[1] + glint[1], WHITE)


def backdrop(c, lo, hi, kind='disc', at=(24.0, 22.0), r=21.0):
    """The two tones behind a head: a light disc on a darker field, or a slanted or level split."""
    c.rect(-30, -30, 80, 90, lo)
    if kind == 'disc':
        c.ell(at[0]-1.5, at[1]-2.5, r, r*0.94, hi)
    elif kind == 'slant':
        c.poly([(-30, -30), (80, -30), (80, at[1] - 16), (-30, at[1] + 22)], hi)
    elif kind == 'band':
        c.rect(-30, -30, 80, at[1], hi)
    # A shadow plane grounds the silhouette without animated colors.
    shade = tuple(int(v * 0.68) for v in lo)
    c.poly([(-30, 36), (80, 28), (80, 90), (-30, 90)], shade)


# ---- the crew ----
def pip(c, mood, big):
    fur, furd, furl = (205, 139, 90), (172, 115, 74), (230, 164, 115)
    cream, creamd = (255, 230, 205), (230, 190, 160)
    pink, pinkd = (246, 172, 172), (213, 123, 123)
    tee, teed = (246, 246, 246), (197, 197, 197)
    ov, ovd = (222, 100, 16), (172, 65, 0)
    steel, steeld = (164, 164, 164), (106, 106, 106)
    ink = (65, 40, 24)
    backdrop(c, (74, 115, 222), (98, 131, 230))
    droop = (0, -4, 40)[mood]
    if big:                                            # the spanner, over the far shoulder
        with c.group(ink):
            c.line([(38, 50), (46.5, 33)], steel, w=3.0)
            c.poly([(43, 33.5), (42.4, 28.5), (45, 25.6), (46.4, 29.4), (48.6, 30.6), (50.4, 27.4), (52, 31), (50, 35.4), (46, 36.4)], steel)
            c.line([(39.4, 50), (47.4, 34)], steeld)
    with c.group(ink):
        body = spline([(6, 64), (7.5, 46), (13, 41), (20, 39.5), (29, 39.5), (35, 41), (40.5, 46), (42, 64)])
        c.poly(body, tee)
        with c.clip(body):
            c.poly([(6, 64), (7.5, 46), (13, 41), (15, 40.5), (12, 47), (11, 64)], teed)
            c.poly([(13.5, 41.5), (18, 39.5), (20, 64), (15, 64)], ov)
            c.poly([(29.5, 39.5), (33.5, 40.5), (33, 64), (28.5, 64)], ov)
            c.rect(17, 45.5, 31, 64, ov)
            c.poly([(13.5, 41.5), (15, 41), (17, 64), (15, 64)], ovd)
            c.rect(20, 45.5, 28.5, 46.5, ovd)
            c.rect(21, 49.5, 27.5, 50.5, ovd)                                                           # a pocket
            c.line([(21, 50), (21, 55)], ovd)
            c.line([(27, 50), (27, 55)], ovd)
            c.dot(18.6, 46.4, (205, 172, 57))
            c.dot(29.8, 46.4, (205, 172, 57))
    with c.group(ink), c.at(dy=(0, -1, 0.6)[mood]):
        with c.at(rot=droop, about=(31.5, 16)):
            c.ell(35, 11.5, 6.2, 6.8, fur)
            c.ell(35.3, 11.8, 3.9, 4.5, pink)
        head = spline([(24, 13.5), (31.5, 15), (36.5, 20.5), (38.5, 27), (37.5, 33.5), (32, 38), (24, 39.5), (16, 38), (11, 33.5), (10, 26.5), (12, 19.5), (17, 14.8)])
        c.poly(head, fur)
        with c.clip(head):
            c.blob([(9, 24), (13, 26), (14.5, 31), (18, 35.5), (24, 37.5), (30, 37.5), (36, 35), (38, 36), (30, 41), (18, 41), (9, 36)], furd)
            c.blob([(20, 13), (27, 13.5), (32, 16), (29, 17.5), (22, 16.5)], furl)
        with c.at(rot=-droop, about=(15, 19)):
            c.ell(10.5, 13.5, 8, 8.2, fur)
            c.ell(10.2, 13.6, 5.6, 5.8, pink)
            with c.clip(oval(10.2, 13.6, 5.6, 5.8)):
                c.ell(8.2, 15.6, 5.6, 5.8, pinkd)
            c.line(oval(10.5, 13.5, 8, 8.2, a0=-38, a1=62, n=10), ink)
        # the muzzle
        c.blob([(26, 28), (31, 26), (36, 26.5), (39, 29.5), (37.5, 33.5), (32.5, 37), (27, 36.5), (24.5, 32.5)], cream)
        with c.clip(head):
            c.blob([(25, 33), (29, 35.5), (34, 35.5), (38, 32.5), (38, 37), (30, 39), (24.5, 37)], creamd)
        # the welding goggles, pushed up
        c.line([(11.5, 20.5), (17, 17.6), (25, 16.8), (32, 17), (37, 19.5)], (82, 57, 32), w=2.2, smooth=True)
        for (gx, gy, rx, ry) in ((19, 17.2, 4.3, 3.6), (30.3, 16.6, 3.5, 3.3)):
            c.ell(gx, gy, rx, ry, (205, 172, 57))
            c.ell(gx, gy, rx - 1, ry - 1, (24, 49, 16))
            c.dot(gx + 0.6, gy - 1.2, (106, 213, 106))
        # the eyes
        iris = ink
        if mood == 1:
            for d in (0, 0.9):
                c.line([(16.6, 27.2 + d), (19.6, 24.6 + d), (22.6, 27.2 + d)], ink, smooth=True)
                c.line([(28.6, 26.4 + d), (30.7, 24 + d), (32.8, 26.2 + d)], ink, smooth=True)
        else:
            top, sl = ((0.0, 0), (0, 0), (0.3, 16))[mood]
            eye(c, 19.5, 26, 3.1, 3.7, iris, look=(0.5, 0.2), top=top, slant=-sl, lash=ink)
            eye(c, 30.6, 25.2, 2.4, 3.4, iris, look=(0.4, 0.2), top=top, slant=sl, lash=ink)
        # the nose and the mouth
        c.ell(36.6, 28.2, 2.1, 1.6, pinkd)
        if mood == 0:
            c.line([(36, 30), (35.5, 32), (33.5, 33.6), (30.5, 33.2)], ink, smooth=True)
        elif mood == 1:
            for (y, x0, x1) in ((31, 29, 37), (32, 29, 37), (33, 30, 37), (34, 31, 36), (35, 32, 35)):
                c.rect(x0, y, x1, y + 1, (123, 24, 24))
            c.rect(31, 31, 36, 33, WHITE)                                                               # two front teeth
            c.rect(33, 31, 34, 33, teed)
            c.rect(32, 34, 35, 36, pinkd)
            c.line([(27.5, 29.5), (28.5, 30.5), (37.5, 30.5), (38.5, 29.5)], ink)
        else:
            c.line([(36, 30), (35.6, 31.4)], ink)
            c.line([(32.4, 33.6), (34, 32.8), (35.6, 33.6)], ink, smooth=True)
        c.rect(14, 30.2, 16, 32.2, (82, 57, 32))                                                        # the oil smudge
        c.dot(16.4, 31.4, (82, 57, 32))
        c.dot(14.4, 29.6, (82, 57, 32))


def rook(c, mood, big):
    wht, whtd, whtdd = (255, 255, 255), (213, 213, 213), (164, 164, 164)
    blk, blkl = (24, 24, 24), (65, 65, 65)
    gry, gryd = (131, 131, 131), (98, 98, 98)
    navy, navyd, navyl = (0, 32, 98), (0, 24, 74), (0, 41, 139)
    brass = (222, 197, 82)
    backdrop(c, (115, 123, 98), (139, 139, 115))
    with c.group(INK):
        body = spline([(-8, 70), (-5, 46), (2, 41), (11, 37.5), (21, 35.5), (32, 36), (41, 38), (49, 41.5), (54, 47), (56, 70)])
        c.poly(body, navy)
        with c.clip(body):
            c.poly([(-8, 70), (-5, 46), (2, 41), (9, 38.5), (6, 47), (7, 70)], navyd)
            c.poly([(40, 38), (49, 41.5), (54, 47), (56, 70), (47, 70), (45, 46)], navyl)
            c.poly([(9.5, 41), (11.5, 31), (20, 35), (29.4, 37), (29.4, 45), (19, 44)], navyl)            # the high collar
            c.poly([(31, 37), (38.4, 33.5), (41, 41.4), (31, 45)], navyl)
            c.line([(9.5, 41), (19, 44), (29.4, 45)], navyd)
            c.line([(31, 45), (41, 41.4)], navyd)
            for (bx, by) in ((24, 40), (34, 39), (34, 48), (34, 54)):                                    # collar pips, buttons
                c.block(bx, by, brass)
            c.line([(30.2, 37), (30.2, 70)], navyd)
            c.poly([(0.5, 42), (9, 38.3), (10.2, 40.8), (1.7, 44.6)], brass)                             # shoulder tabs
            c.poly([(41.6, 38.5), (49, 41.8), (48, 44.4), (40.6, 41)], brass)
    rot, dy = ((0, 0), (-4, -0.5), (5, 1.2))[mood]
    with c.group(INK), c.at(rot=rot, about=(18, 36), dy=dy - 1):
        c.ell(32.4, 8.6, 2.9, 2.9, wht)
        c.ell(32.7, 9.4, 1.9, 1.9, blk)
        head = spline([(21, 8), (28.5, 8.8), (34.5, 12.5), (37.8, 17.6), (40.6, 21.6), (42.8, 25.6), (42.6, 30.4), (39, 33.8), (33, 36), (26, 38), (17, 37.4), (11.5, 35.5), (8, 33.5, 1), (9, 30), (5.4, 27.5, 1), (6.4, 20), (9, 13), (14.5, 9.2)])
        c.poly(head, wht)
        with c.clip(head):
            c.blob([(3, 8), (13, 6), (10.5, 15), (9, 24), (12.5, 31.5), (19, 38.5), (9, 40), (2, 30)], gry)
            c.blob([(3, 20), (8, 22), (10, 29.5), (15.5, 36), (11, 40), (2, 32)], gryd)
            c.blob([(14, 32.4), (21, 34.8), (30, 34.4), (38, 32.6), (44, 31), (40, 38), (22, 40), (12, 37.4)], whtd)
            c.blob([(38.6, 24.6), (35, 21.6), (30.6, 18.8), (27, 15), (23.5, 11), (19, 8.2), (12, 7.4), (8.4, 11), (8.6, 16), (11.5, 21), (16, 25.2), (23, 27), (30, 27.2), (35, 27.4), (38.8, 26.8)], blk)
            c.blob([(38.6, 21.2), (36.6, 18.6), (34.6, 15.4), (32.6, 11.4), (31.6, 6.5), (37, 7), (42, 15), (41, 20)], blk)
            c.blob([(11.5, 12.5), (16, 10.4), (20.5, 12.6), (23.5, 16), (18.5, 14.8)], blkl)
        c.ell(11, 10.2, 3.6, 3.6, wht)
        c.ell(11.5, 11.1, 2.4, 2.4, blk)
        # small eyes under heavy brows
        top, bot, sl = ((0.2, 0.0, 6), (0.0, 0.3, 0), (0.42, 0.0, 20))[mood]
        iris = (189, 139, 41)
        eye(c, 23, 21.2, 2.9, 2.3, iris, top=top, bot=bot, slant=sl, lash=None, look=(0.7, 0.1), glint=(0.6, -0.8) if mood == 1 else None, ir=1.8, pr=0.9)
        eye(c, 34.6, 20, 1.9, 2.0, iris, top=top, bot=bot, slant=-sl, lash=None, look=(0.5, 0.1), glint=None, ir=1.5, pr=0.8)
        if mood == 0:
            c.blob([(17.2, 17.4), (22, 16.2), (28, 16.8), (28.4, 19), (22, 18.4), (17.6, 19)], whtd)
            c.blob([(31.8, 16.4), (35, 15.8), (37.6, 16.6), (37.6, 18.2), (34.8, 17.8), (31.8, 18.6)], whtd)
        elif mood == 1:
            c.blob([(17, 17), (21.6, 14.4), (27.6, 15.2), (28, 17.4), (22, 16.6), (17.6, 19)], whtd)
            c.blob([(31.6, 15), (35, 14.2), (37.8, 15.8), (37.8, 17.6), (35, 16.2), (31.6, 17)], whtd)
        else:
            c.blob([(16.6, 15.2), (22, 16.4), (28.6, 18.8), (28.8, 21.2), (22, 18.8), (16.8, 17.4)], whtd)
            c.blob([(31.4, 18.4), (34.6, 16.6), (37.8, 15.4), (38.2, 17.2), (35, 18.8), (31.6, 20.8)], whtd)
        # the nose and the mouth
        c.blob([(39.8, 23.8), (42.8, 23.4), (44.6, 25.8), (43.6, 28.4), (40.4, 28)], blk)
        c.dot(42.4, 24.4, blkl)
        c.dot(37.5, 29.4, whtdd)
        c.dot(35, 30.2, whtdd)
        if mood == 0:
            c.line([(42, 30.4), (37.6, 31.8), (33, 31.6)], INK, smooth=True)
        elif mood == 1:
            c.line([(42, 30.2), (37.6, 32), (33.2, 31.2), (31, 28.8)], INK, smooth=True)
        else:
            c.line([(42, 30.4), (37.6, 31.4), (33.2, 32.2), (31.2, 34.4)], INK, smooth=True)
            c.line([(27.4, 30.6), (28.2, 34.6)], whtdd)


def nova(c, mood, big):
    wht, whtd = (255, 255, 255), (213, 213, 213)
    taw, tawd, tawl = (189, 139, 41), (148, 82, 8), (222, 197, 82)
    rim = (131, 57, 0)
    coat, coatd, coatl = (0, 49, 172), (0, 41, 139), (0, 65, 213)
    scarf, scarfd = (255, 255, 222), (205, 180, 156)
    brass = (205, 172, 57)
    backdrop(c, (0, 24, 74), (0, 32, 115))
    for (sx, sy) in ((4, 5), (42, 4), (45, 17), (3, 27), (9, 14), (38, 30), (50, 8), (-2, 12), (49, 33)):
        c.dot(sx, sy, (255, 255, 189))
    with c.group(INK):
        body = spline([(0, 70), (2, 49), (7, 43.5), (15, 40), (24, 38.5), (33, 39.5), (40, 43), (44.5, 49), (46, 70)])
        c.poly(body, coat)
        with c.clip(body):
            c.poly([(0, 70), (2, 49), (7, 43.5), (12, 41), (10, 50), (10, 70)], coatd)
            c.poly([(36, 41), (40, 43), (44.5, 49), (46, 70), (40, 70), (39, 50)], coatl)
            c.poly([(13, 44), (21, 46), (23, 58), (19, 70), (15, 56)], coatd)                            # lapels
            c.poly([(34, 43.5), (26.5, 46), (25, 58), (28, 70), (32, 56)], coatd)
            c.line([(22.5, 47.5), (22.5, 70)], coatd)
            c.blob([(13, 42), (15, 36), (24, 38), (33, 37), (36.5, 41), (33, 45), (24, 46.6), (16, 45.6)], scarf)   # the scarf
            c.blob([(13, 43.4), (16, 44), (24, 45.4), (32, 43.8), (33, 46), (24, 48), (15, 47)], scarfd)
            c.poly([(26.5, 45.5), (32, 44.5), (33.5, 55), (28.5, 56)], scarf)
            c.line([(26.5, 45.5), (28.5, 56)], scarfd)
            c.line([(28.5, 56), (33.5, 55)], scarfd)
            c.line([(17, 40.5), (22, 43.4), (27, 44.6)], scarfd, smooth=True)
            c.rect(8, 46, 11, 47, (255, 238, 90))                                                       # the star pin
            c.rect(9, 45, 10, 48, (255, 238, 90))
    tilt = (0, 7, 0)[mood]
    narrow = (1.0, 1.0, 0.88)[mood]
    with c.group(INK), c.at(rot=tilt, about=(25, 38)), c.at(sx=narrow, about=(26, 22)):
        head = spline([(23, 7.5), (30, 8.5), (36, 12.5), (39.5, 19.5), (39, 26.5), (35.5, 32), (30, 35.5), (26, 37), (20, 35.5), (13, 31.5), (8.5, 25), (7.5, 17.5), (10.5, 11.5), (16, 8.5)])
        c.poly(head, taw)
        with c.clip(head):
            c.blob([(6, 16), (10, 18), (11, 25), (15, 31), (21, 35.5), (26, 38), (14, 38), (5, 28)], tawd)
            c.blob([(18, 8), (26, 7.5), (33, 10), (28, 10.5), (20, 10.5)], tawl)
            for (fx, fy) in ((14, 12), (19, 9.5), (25, 9), (11, 16.5), (31, 10.5), (10.5, 21.5), (9.5, 26.5)):
                c.dot(fx, fy, (164, 164, 164))
        heart = [(28, 13.5), (32, 10.8), (36, 12.2), (38.2, 17), (37.8, 23), (35, 29), (31, 33.5), (28, 35.6, 1), (24, 33.5), (18, 29.5), (13.5, 24), (12.5, 17.5), (15.5, 12.6), (20.5, 10.8), (25, 11.6)]
        with c.at(sx=1.1, sy=1.08, about=(26, 22)):
            c.blob(heart, rim)
        face = spline(heart)
        c.poly(face, wht)
        with c.clip(face):
            c.blob([(11, 20), (15, 25), (20, 30.5), (27, 34.5), (33, 31), (38, 24), (38, 36), (12, 36)], whtd)
        # the eyes, behind thin round glasses
        dark = (41, 32, 16)
        if mood == 1:
            for d in (0, 0.9):
                c.line([(17.4, 20.4 + d), (20.6, 22.8 + d), (23.8, 20.4 + d)], dark, smooth=True)
                c.line([(30.8, 20.2 + d), (33.1, 22.4 + d), (35.4, 20.2 + d)], dark, smooth=True)
        else:
            for (ex, ey, rx, ry) in ((20.6, 21, 3.5, 3.7), (33, 20.6, 2.6, 3.5)):
                if mood == 2:
                    eye(c, ex, ey, rx + 0.6, ry + 0.6, dark, ir=rx - 0.6, pr=rx - 0.6, lash=INK, glint=(0.8, -1.2))
                else:
                    eye(c, ex, ey, rx, ry, dark, ir=rx + 1, pr=rx + 1, lash=INK, glint=(0.8, -1.2))
                    c.dot(ex - 1.2, ey + 1.4, (164, 164, 164))
        if mood == 2:
            c.line([(16.6, 14.6), (20.5, 14.2), (24.4, 15.6)], INK, smooth=True)
            c.line([(30.2, 15.2), (33.4, 13.8), (36, 14.4)], INK, smooth=True)
        c.poly([(26.6, 22.6), (29.4, 22.4), (29.8, 26), (28.4, 29.8), (27, 26.6)], (255, 205, 172))        # the beak
        c.line([(28.4, 29.8), (27, 26.6)], (213, 139, 98))
        c.line(oval(20.6, 21, 5.6, 5.6), brass, closed=True)
        c.line(oval(33.2, 20.6, 4.4, 5.3), brass, closed=True)
        c.line([(26.2, 20.2), (28.8, 20)], brass)
        c.line([(15, 20.4), (9.5, 18.6)], brass)


def dusty(c, mood, big):
    fur, furd, furl = (172, 148, 115), (131, 106, 74), (205, 180, 156)
    cream, creamd = (255, 238, 230), (205, 180, 156)
    jac, jacd, jacl = (106, 82, 49), (74, 57, 32), (139, 98, 57)
    red, redd = (230, 0, 0), (172, 0, 0)
    ink = (41, 32, 16)
    backdrop(c, (106, 8, 8), (139, 32, 32))
    back = (0, -4, 52)[mood]
    with c.group(ink):
        body = spline([(-4, 70), (-2, 50), (4, 45), (13, 41.5), (22, 40), (32, 40.5), (40, 43.5), (46, 49), (48, 70)])
        c.poly(body, jac)
        with c.clip(body):
            c.poly([(-4, 70), (-2, 50), (4, 45), (10, 42.5), (8, 52), (8, 70)], jacd)
            c.poly([(38, 43), (46, 49), (48, 70), (42, 70), (41, 52)], jacl)
            c.blob([(15, 42), (17, 36), (24, 38), (31, 38), (34, 41.5), (30, 46), (22, 46.5)], red)       # the bandana
            c.blob([(15, 43.5), (22, 45), (30, 44.5), (31, 46.5), (22, 48)], redd)
            c.poly([(24, 45.5), (29, 45.5), (27, 52), (25.5, 52)], red)
            c.poly([(8, 41.5), (15.5, 40.2), (14.5, 46.5), (11, 50)], jacl)                               # the collar
            c.poly([(34, 40.8), (40, 43.5), (39.5, 50), (35, 46.5)], jacl)
            c.rect(2, 43.6, 9, 50.6, (255, 238, 90))                                                    # the patch: number 7
            c.line([(3.5, 44.5), (7.5, 44.5), (5.5, 48.5)], ink)
    with c.group(ink), c.at(dy=(0, -1, 1)[mood]):
        with c.at(rot=back * 0.6, about=(28, 15)):
            c.poly(spline([(24.5, 15), (27.5, 8), (30.8, 2, 1), (33, 9.5), (32.5, 18)]), fur)
            c.poly(spline([(26.6, 14), (28.6, 8.2), (30.4, 5, 1), (31.4, 10.5), (30.8, 15.5)]), creamd)
        head = spline([(21, 13), (27, 13), (31.5, 16), (34.2, 20), (38.5, 23.6), (43.2, 26), (45.2, 28.6), (43.6, 31.6), (38, 33.2), (33, 35.8), (27, 38.2), (20, 37.6), (14.5, 35.5), (10.5, 33.5, 1), (11.5, 29.5), (9, 27, 1), (10.5, 23), (12.5, 17), (16, 14)])
        c.poly(head, fur)
        with c.clip(head):
            c.blob([(8, 20), (12, 24), (13, 30), (17, 34.5), (22, 37), (14, 40), (7, 32)], furd)
            c.blob([(30, 27.4), (36, 26.4), (42, 27.4), (45.5, 29.6), (43.4, 32.4), (38, 33.6), (33, 36.2), (27, 39), (20.5, 38), (18, 33.5), (22.5, 30.2)], cream)
            c.blob([(19, 34.5), (24, 36), (30, 35), (36, 32.5), (36, 36), (27, 40), (19, 39)], creamd)
            c.blob([(22, 12.5), (28, 13), (33, 17), (36, 21.5), (33, 20.5), (27, 16)], furl)
        with c.at(rot=-back, about=(16, 17)):
            c.poly([(11.6, 19.6), (10, 14), (13, 12), (10, 9.6), (11, 1.5), (16.6, 7.2), (20.6, 14.6)], fur)    # an ear with a notch
            c.poly(spline([(13.4, 16.2), (13.2, 9), (12.8, 5, 1), (16, 9.6), (18, 14.4)]), creamd)
            c.line([(11.6, 19.6), (16, 16.2), (20.6, 14.6)], furd)
        # the goggles
        c.line([(11.8, 19), (17, 17), (25, 16), (33, 17.6)], (74, 57, 32), w=2.0, smooth=True)
        for (gx, gy, rx, ry) in ((19.6, 15.4, 4.2, 3.1), (28.8, 15.2, 3.2, 2.8)):
            c.ell(gx, gy, rx, ry, (74, 57, 32))
            c.ell(gx, gy, rx - 1, ry - 1, (156, 180, 238))
            c.dot(gx + 0.8, gy - 0.6, WHITE)
        # the eyes
        amber = (255, 172, 82)
        if mood == 1:
            for d in (0, 0.9):
                c.line([(20.6, 24.4 + d), (23.6, 22 + d), (26.6, 24.2 + d)], ink, smooth=True)
                c.line([(30.6, 23.2 + d), (32.4, 21.4 + d), (34.2, 23 + d)], ink, smooth=True)
        else:
            top, sl, look = ((0.45, 0, (0.6, 0.3)), 0, (0.3, -12, (-1.0, 0.6)))[mood]
            eye(c, 23.6, 23.4, 3.1, 2.8, amber, look=look, top=top, slant=sl, lash=ink, ir=2.2, pr=1.0, glint=None)
            eye(c, 32.4, 22.4, 2.0, 2.5, amber, look=look, top=top, slant=-sl, lash=ink, ir=1.8, pr=0.9, glint=None)
        if mood == 2:
            c.line([(20.4, 19.6), (23.6, 19.4), (26.6, 20.6)], furd, smooth=True)
        # the plaster, the nose, the mouth
        with c.clip(head):
            c.poly([(36.6, 21.6), (39.4, 22.8), (35.8, 30.8), (33, 29.6)], (230, 164, 115))
            c.poly([(35.5, 24.1), (38.2, 25.4), (36.9, 28.3), (34.2, 27)], (255, 197, 164))
        c.blob([(42.4, 26.2), (44.6, 26), (46, 27.8), (45, 29.6), (42.8, 29.2)], BLACK)
        if mood == 0:
            c.line([(44, 31.2), (39, 32.6), (34, 32.8), (31.4, 30.6)], ink, smooth=True)
            c.poly([(39.4, 32.6), (41.4, 32.2), (40.6, 35)], WHITE)
            c.line([(39.4, 32.8), (40.6, 35.2)], ink)
        elif mood == 1:
            mouth = spline([(30.6, 29.6), (36.6, 32.4), (43.8, 31.2), (42.6, 34.6), (37, 37.4), (32.4, 35.2)])
            c.poly(mouth, (123, 24, 24))
            with c.clip(mouth):
                c.poly([(31, 29), (37, 32), (44, 30.6), (44, 32.8), (37, 34), (32.4, 32.4)], WHITE)
                c.ell(36.6, 37.2, 3.2, 1.8, (238, 120, 120))
            c.line([(30, 29), (36.6, 32.4), (44, 31)], ink, smooth=True)
        else:
            c.line([(44, 31.2), (39, 32.4), (34, 32.6), (31.6, 34.2)], ink, smooth=True)
            c.poly([(39.4, 32.4), (41.4, 32), (40.6, 34.6)], WHITE)


def quill(c, mood, big):
    face, faced = (255, 230, 205), (205, 180, 156)
    sp, spd, spl = (131, 106, 90), (98, 74, 57), (180, 156, 131)
    shirt, shirtd = (255, 255, 222), (205, 180, 156)
    vest, vestd, vestl = (41, 82, 32), (24, 49, 16), (57, 115, 49)
    tie, tied = (139, 32, 32), (98, 8, 8)
    gold = (222, 197, 82)
    ink = (57, 32, 16)
    backdrop(c, (189, 139, 41), (222, 197, 82), at=(24, 23))
    with c.group(ink):
        body = spline([(-3, 70), (-1, 49), (5, 43.5), (14, 39.5), (24, 38.5), (33, 39.5), (40, 43), (45, 49), (47, 70)])
        c.poly(body, shirt)
        with c.clip(body):
            c.poly([(-3, 70), (-1, 49), (5, 43.5), (9, 41.5), (7, 52), (7, 70)], shirtd)
            c.poly([(8, 42.5), (15, 39.5), (22, 47), (25, 60), (27, 47), (33, 39.5), (39, 42.5), (41, 70), (7, 70)], vest)
            c.poly([(8, 42.5), (11, 41.2), (12, 70), (7, 70)], vestd)
            c.poly([(35, 40.5), (39, 42.5), (41, 70), (37, 70)], vestl)
            c.line([(24.5, 52), (24.5, 70)], vestd)
            if big:
                c.line([(12.5, 47.2), (17, 49.8), (23.5, 49.2)], gold, smooth=True)                      # the watch chain
            c.poly([(19, 39.5), (24, 41.6), (19.5, 45.5)], tie)                                         # the bow tie
            c.poly([(30.5, 39.2), (25.5, 41.6), (30.5, 45.2)], tie)
            c.poly([(19, 42.5), (24, 41.6), (19.5, 45.5)], tied)
            c.rect(23.4, 40.4, 26.2, 43.2, tied)
    bristle = (1.0, 0.96, 1.07)[mood]
    with c.group(ink):
        # the spines: a crest that sweeps back from the forehead
        def spikes(r0, r1, a0, n):
            pts = []
            for k in range(n):
                a, b = math.radians(a0 - k * 19), math.radians(a0 - k * 19 - 9.5)
                pts.append((22 + r0 * math.cos(a), 24.5 + r0 * math.sin(a)))
                pts.append((22 + r1 * math.cos(b), 24.5 + r1 * math.sin(b)))
            return pts[:-1]
        crest = spikes(21.5 * bristle, 16.5, -58, 11) + [(15, 37), (24, 24), (31, 15)]
        c.poly(crest, sp)
        with c.clip(crest):
            c.blob([(0, 14), (8, 17), (9, 26), (13, 34), (10, 42), (0, 36)], spd)
            c.poly(spikes(16.2 * bristle, 12, -66, 10) + [(16, 36), (24, 24), (30, 16)], spl)
        head = spline([(22, 15), (29, 15.2), (33.5, 18.6), (37, 22.6), (42.6, 25.4), (43.4, 27.4), (41, 29.6), (36, 31.6), (32, 35), (25, 37.6), (18, 36.6), (13.5, 32.4), (12.5, 25.6), (15, 19.4)])
        c.poly(head, face)
        with c.clip(head):
            c.blob([(11, 24), (14, 27), (15.5, 32), (20, 35.5), (27, 36), (33, 33.5), (33, 39), (11, 39)], faced)
        c.ell(13.8, 22.6, 2.9, 3.1, face)                                                            # an ear
        c.ell(13.8, 22.8, 1.6, 2.0, (213, 123, 123))
        c.line(oval(13.8, 22.6, 2.9, 3.1, a0=-62, a1=62, n=8), faced)
        c.ell(43.4, 25.4, 1.7, 1.6, BLACK)                                                            # the nose
        # the eyes look over the half-moon spectacles
        if mood == 1:
            for d in (0, 0.9):
                c.line([(21, 23.4 + d), (23.4, 21.4 + d), (25.8, 23.2 + d)], ink, smooth=True)
                c.line([(29.8, 22.4 + d), (31.6, 20.6 + d), (33.4, 22.2 + d)], ink, smooth=True)
        else:
            top, sl = ((0.0, 0), (0, 0), (0.34, 16))[mood]
            eye(c, 23.6, 22.6, 2.4, 2.4, BLACK, look=(0.6, -0.5), top=top, slant=sl, lash=ink, ir=1.8, pupil=None, glint=(0.5, -0.9))
            eye(c, 31.6, 21.6, 1.8, 2.2, BLACK, look=(0.4, -0.5), top=top, slant=-sl, lash=ink, ir=1.5, pupil=None, glint=(0.4, -0.8))
        # the bushy brows
        if mood == 0:
            brows = ([(18.4, 16.8), (21.6, 13.4), (26.4, 13.6), (28.2, 16), (24.6, 16.2), (20.6, 17.8)],
                     [(29.6, 18.6), (32.4, 16.4), (35.6, 17.4), (35.8, 19.2), (32.6, 18.8)])
        elif mood == 1:
            brows = ([(18.2, 19), (21.6, 16), (26.4, 16.4), (28, 18.6), (24.6, 18.6), (20.6, 20.4)],
                     [(29.4, 17.8), (32.4, 15.8), (35.6, 16.8), (35.8, 18.6), (32.6, 18.2)])
        else:
            brows = ([(17.8, 17.6), (21.6, 17.4), (27, 19.6), (28.6, 22.4), (24.6, 21), (19.6, 20)],
                     [(29.4, 21), (32, 18.2), (35.6, 17), (36.2, 18.8), (32.8, 20.4)])
        for brow in brows:                                                                             # white, with a line under each
            c.blob(brow, WHITE)
            c.line([(x, y + 0.8) for (x, y) in brow[3:] + brow[:1]], (sp, sp, spd)[mood], smooth=True)
        # the spectacles
        glass = (213, 222, 255)
        for (x, y, w) in ((24, 25, 8), (33, 24, 6)):
            if big:
                moon = [(x, y + 0.5)] + oval(x + w / 2, y + 0.5, w / 2, 3.3, a0=180, a1=0, n=12)[1:-1] + [(x + w, y + 0.5)]
                c.poly(moon, glass)
                c.line(moon, gold, closed=True)
            else:
                c.rect(x, y, x + w, y + 1, gold)
                c.rect(x, y + 1, x + w, y + 2, gold)
                c.rect(x + 1, y + 1, x + w - 1, y + 2, glass)
                c.rect(x + 1, y + 2, x + w - 1, y + 3, gold)
                c.rect(x + 2, y + 2, x + w - 2, y + 3, glass)
                c.rect(x + 2, y + 3, x + w - 2, y + 4, gold)
            c.dot(x + w - 2.5, y + 1.5, WHITE)
        c.line([(32, 25.5), (33, 25)], gold)
        c.line([(24, 25.4), (15.5, 23.4)], gold)
        if mood == 0:
            c.line([(40.4, 30.4), (37.4, 31.4), (35, 31.2)], ink, smooth=True)
        elif mood == 1:
            c.line([(40.6, 30.2), (38, 31.8), (35.4, 31.4), (33.8, 29.6)], ink, smooth=True)
        else:
            c.line([(40.6, 30.8), (33.6, 31.6)], ink)
            c.line([(33.6, 31.6), (33, 32.6)], ink)


def juno(c, mood, big):
    fur, furd, furl = (148, 123, 106), (115, 98, 74), (172, 148, 123)
    cream, creamd = (255, 238, 222), (230, 190, 160)
    tip = (82, 57, 32)
    inner = (238, 164, 164)
    set_, setl = (32, 32, 32), (115, 115, 115)
    jum, jumd, juml = (205, 172, 57), (172, 106, 24), (222, 197, 82)
    ink = (41, 32, 16)
    backdrop(c, (41, 82, 32), (57, 115, 49), at=(24, 24))
    with c.group(ink):
        body = spline([(-2, 70), (0, 52), (6, 47), (14, 44), (24, 43), (33, 44), (40, 47), (45, 52), (47, 70)])
        c.poly(body, jum)
        with c.clip(body):
            c.poly([(-2, 70), (0, 52), (6, 47), (10, 45.5), (8, 55), (8, 70)], jumd)
            c.blob([(15, 44.5), (17, 40), (24, 41.5), (31, 40), (33.5, 44.5), (30, 47.5), (24, 48.4), (18, 47.5)], juml)   # the roll neck
            for kx in (19, 22, 25, 28, 31):
                c.line([(kx, 42), (kx - 0.4, 47.6)], jumd)
            for kx in (13, 19, 25, 31, 37):
                c.line([(kx, 52), (kx, 70)], jumd)
    lean = (0, -7, 54)[mood]
    with c.group(ink), c.at(dy=(0, -1, 1)[mood]):
        # the ears: the far one bent at the tip
        with c.at(rot=-lean * 0.9, about=(27.5, 20)):
            far = [(25, 20.5), (25.2, 13), (26.4, 8), (29, 5.4), (33, 6.4), (36.8, 11.8, 1), (32.4, 10.6), (31.2, 13.4), (30.8, 21)]
            c.blob(far, fur)
            with c.clip(spline(far)):
                c.poly([(27.6, 3), (40, 3), (40, 14), (33, 11.6), (29.6, 9)], tip)
            c.line([(29.8, 9.2), (32.6, 10.8)], ink)
        head = spline([(22, 18), (28, 18.2), (33, 20.5), (36, 24.5), (38.6, 29), (39, 32.6), (36.5, 36), (31.5, 38.8), (25, 40), (18.5, 38.8), (14, 35.5), (12, 30.5), (12.5, 24.5), (16, 20)])
        c.poly(head, fur)
        with c.clip(head):
            c.blob([(10, 26), (13.5, 28), (15, 33.5), (20, 37.5), (26, 39), (26, 42), (10, 40)], furd)
            c.blob([(24, 30.5), (29, 28.6), (34, 28.4), (38.5, 29.4), (40, 33), (37, 37), (31, 40), (24, 40.5), (19.5, 38), (20, 34)], cream)
            c.blob([(20, 36.5), (25, 38), (31, 37.6), (36, 35.2), (38, 37.5), (30, 41.5), (20, 41)], creamd)
            c.blob([(21, 17.5), (27, 18), (31.5, 20.5), (27, 20.6), (22, 20)], furl)
        with c.at(rot=-lean, about=(18.5, 20)):
            near = [(15, 21.5), (12.6, 14), (12, 7), (13.6, 1.5, 1), (17.6, 5.5), (20.4, 12.5), (21.4, 19.5)]
            c.blob(near, fur)
            with c.clip(spline(near)):
                c.rect(8, 0, 24, 6.2, tip)
                c.blob([(15.6, 19), (14.4, 12), (14.8, 7.6), (17.4, 10), (19, 15), (19.4, 19)], inner)
            c.line([(15, 21.5), (18.4, 20.2), (21.4, 19.5)], furd)
        # the headset
        c.line([(14, 27.5), (15.5, 22), (19.5, 18.6), (24, 17.6)], set_, w=2.0, smooth=True)
        c.ell(13.8, 28.6, 3.2, 3.6, set_)
        c.ell(13.6, 28.6, 1.4, 1.8, setl)
        c.line([(14.6, 31.6), (18, 36.6), (24, 39), (30.4, 38.2)], set_, smooth=True)
        c.ell(31.2, 37.8, 1.4, 1.2, set_)
        # the eyes
        top, bot, sl, look = ((0.1, 0.0, 0, (0.5, 0.0)), (0.0, 0.38, 0, (0.4, -0.4)), (0.3, 0.0, 14, (0.6, 0.8)))[mood]
        brown = (123, 82, 49)
        eye(c, 21.6, 27.4, 2.8, 3.3, brown, look=look, top=top, bot=bot, slant=sl, lash=ink, ir=2.3, pr=1.2)
        eye(c, 31.4, 26.9, 2.1, 3.0, brown, look=look, top=top, bot=bot, slant=-sl, lash=ink, ir=1.9, pr=1.0)
        c.dot(18.2, 25.2, ink)
        if mood == 1:
            c.line([(18.6, 22.6), (21.6, 21.4), (24.6, 22.4)], furd, smooth=True)
            c.line([(29.8, 22), (31.6, 21), (33.6, 21.8)], furd, smooth=True)
        if mood == 2:
            c.line([(18.4, 22.4), (22, 22.4), (25, 24)], ink, smooth=True)
            c.line([(29.4, 23.6), (31.6, 22), (34, 22)], ink, smooth=True)
        # the nose and the mouth
        c.poly([(36.4, 30.2), (39.2, 30.2), (37.8, 32.2)], (213, 123, 123))
        if mood == 0:
            c.line([(37.8, 32.2), (37.6, 33.6)], ink)
            c.line([(37.6, 33.6), (35, 35.2), (32, 34.6)], ink, smooth=True)
        elif mood == 1:
            for (y, x0, x1) in ((33, 30, 37), (34, 30, 37), (35, 31, 36), (36, 32, 35)):
                c.rect(x0, y, x1, y + 1, (123, 24, 24))
            c.rect(31, 33, 36, 34, WHITE)
            c.rect(32, 35, 35, 37, (238, 120, 120))
            c.line([(28.5, 31.5), (29.5, 32.5), (37.5, 32.5)], ink)
        else:
            c.line([(37.8, 32.2), (37.6, 33.8)], ink)
            c.line([(37.6, 33.8), (35.4, 34.8), (33.4, 34.8)], ink, smooth=True)


def kestrel(c, mood, big):
    slate, slated, slatel = (115, 115, 115), (74, 74, 74), (156, 156, 156)
    cream, creamd = (255, 238, 222), (205, 180, 156)
    dark = (41, 32, 16)
    yel, yeld = (255, 238, 90), (205, 172, 57)
    suit, suitd, suitl = (32, 32, 32), (16, 16, 16), (65, 65, 65)
    rust, rustd, rustl = (180, 74, 0), (148, 49, 0), (213, 106, 8)
    backdrop(c, (131, 156, 230), (189, 197, 246), at=(24, 22))
    with c.group(INK):
        c.poly([(14.5, 26), (29, 28), (29.5, 42), (15, 42)], slate)                                     # the neck
        c.poly([(21, 30), (29, 28), (29.5, 42), (22, 42)], cream)
        c.poly([(14.5, 26), (17.5, 28), (18, 42), (15, 42)], slated)
        body = spline([(-2, 70), (0, 48), (6, 42.5), (15, 38.5), (24, 37), (33, 38), (41, 42), (46, 48), (48, 70)])
        c.poly(body, suit)
        with c.clip(body):
            c.poly([(-2, 70), (0, 48), (6, 42.5), (10, 40.5), (8, 50), (8, 70)], suitd)
            c.poly([(-2, 48), (6, 42.5), (14, 39), (13, 46), (4, 52), (-2, 56)], rust)                  # shoulder panels
            c.poly([(-2, 48), (6, 42.5), (8, 41.6), (5, 48), (-2, 54)], rustd)
            c.poly([(34, 38.4), (41, 42), (46, 48), (48, 56), (42, 51), (35, 45)], rust)
            c.poly([(38, 40.5), (41, 42), (46, 48), (48, 56), (45, 52), (40, 45)], rustl)
            c.poly([(14, 40), (15, 34.5), (22, 37.5), (25.5, 39), (25.5, 44), (17, 43)], suitl)           # the high collar
            c.poly([(27, 39), (32, 36), (34.5, 39.5), (33, 42.5), (27, 44)], suitl)
            c.line([(14, 40), (17, 43), (25.5, 44)], suitd)
            c.line([(27, 44), (33, 42.5), (34.5, 39.5)], suitd)
            c.line([(26.3, 39), (26.3, 70)], suitd)
            c.rect(13, 49, 20, 55, suitd)                                                             # where a patch was
    low = (1.4, 1.0, 3.4)[mood]
    nod = (-4, -12, 9)[mood]
    with c.group(INK), c.at(rot=nod, about=(22, 30), dy=low):
        head = spline([(19, 10), (26, 9), (31.5, 10.8), (34.8, 14.5), (36.2, 18.5), (36.2, 24.5), (34.5, 28), (31, 31.5), (25, 34.5), (18.5, 34), (13.5, 30.5), (10, 29.5, 1), (11.6, 26), (9.4, 23.5, 1), (11.6, 20), (12.4, 15.5), (15, 11.8)])
        c.poly(head, slate)
        with c.clip(head):
            c.blob([(9, 18), (13, 20), (14, 27), (18, 32), (24, 34), (24, 38), (9, 36)], slated)
            c.blob([(17, 10), (25, 8.8), (32, 11), (27, 11.6), (19, 12.4)], slatel)
            for (fx, fy) in ((15, 15.5), (13.5, 20.5), (17.5, 13.5), (14.5, 25)):
                c.dot(fx, fy, slatel)
            c.blob([(19, 22.5), (25, 23.4), (31, 22), (37.5, 19.5), (38, 27), (33, 32), (25, 36), (17, 33.5), (16.5, 27)], cream)
            c.blob([(17, 30), (22, 32.5), (28, 32), (33, 28.5), (36, 30), (27, 37), (16, 36)], creamd)
            c.blob([(26.8, 23), (30.2, 22.6), (30, 27.5), (28, 32, 1), (26.6, 27.5)], dark)             # the stripe under the eye
            c.poly([(34.2, 22.4), (35.6, 22.2), (35, 28.5)], dark)
        # the beak: yellow at the base, a dark hook
        gape = (0, 12, 0)[mood]
        with c.at(rot=gape, about=(35.4, 25)):
            c.poly([(35.2, 24.6), (38.8, 24.8), (39.8, 26.2), (38, 27.4), (35, 27)], yeld)
        if gape:
            c.poly([(35.6, 24.8), (39.4, 25), (39.8, 26.8)], (98, 8, 8))
        beak = spline([(35, 19.2), (38.6, 19.4), (41.4, 21.8), (42.2, 25), (41.2, 28, 1), (40, 25.4), (38, 24.8), (35.2, 24.9)])
        c.poly(beak, yel)
        with c.clip(beak):
            c.poly([(39.2, 18), (46, 18), (46, 30), (41, 30), (39.6, 24.5)], dark)
        c.dot(37.6, 21.6, dark)
        # the eyes: dark, with a yellow ring, under a hard brow
        top, bot = ((0.2, 0.0), (0.2, 0.36), (0.36, 0.0))[mood]
        look = ((-0.7, 0.0), (-0.4, 0.0), (0.5, 0.2))[mood]
        for (ex, ey, rx, ry) in ((24.4, 19.6, 3.2, 2.9), (33.2, 19.6, 1.3, 2.0)):
            c.ell(ex, ey, rx + (1 if ex < 30 else 0.7), ry + (1 if ex < 30 else 0.7), yel)
            eye(c, ex, ey, rx, ry, (57, 32, 16), look=look, top=top, bot=bot, slant=8 if ex < 30 else -8, lash=None, ir=min(rx, 2.2), glint=(0.8, -0.8))
        bd = (0.0, -0.8, 1.4)[mood]
        if mood == 1:
            c.line([(35, 25.6), (33.6, 25), (32.8, 23.8)], INK, smooth=True)
        c.poly([(19, 15.6), (28.8, 17 + bd), (28.8, 18.8 + bd), (19, 17.2)], slated)                    # the brow
        c.poly([(31.6, 17.2 + bd), (35.4, 16.2), (35.6, 17.6), (31.6, 18.8 + bd)], slated)


def sable(c, mood, big):
    fur, furd, furl = (98, 74, 49), (65, 49, 24), (139, 98, 57)
    gold, goldd = (255, 255, 156), (222, 197, 82)
    rim = (255, 230, 205)
    coat, coatd = (255, 230, 205), (205, 180, 156)
    scarf, scarfd, scarfl = (139, 32, 32), (98, 8, 8), (172, 65, 65)
    strap = (131, 98, 57)
    ink = (32, 24, 8)
    backdrop(c, (180, 123, 123), (213, 123, 123), at=(24, 23))
    with c.group(ink):
        c.poly([(16.5, 28), (30, 30), (31, 44), (16, 44)], fur)                                          # the neck
        c.poly([(16.5, 28), (19.5, 30), (20, 44), (16, 44)], furd)
        c.poly([(22.5, 31), (29.6, 31), (27.8, 44), (25, 44)], gold)
        body = spline([(-3, 70), (-1, 50), (5, 44.5), (14, 41), (24, 40), (33, 41), (41, 44.5), (46, 50), (48, 70)])
        c.poly(body, coat)
        with c.clip(body):
            c.poly([(-3, 70), (-1, 50), (5, 44.5), (9, 43), (7, 53), (7, 70)], coatd)
            c.poly([(9, 42.8), (16, 40.5), (21, 48), (17, 56), (12, 50)], coatd)                         # lapels
            c.poly([(32, 40.8), (38.5, 43.4), (36, 51), (31, 56), (28, 48)], coatd)
            c.line([(16, 40.5), (21, 48), (17, 56)], strap)
            c.line([(32, 40.8), (28, 48), (31, 56)], strap)
            c.blob([(16, 41.4), (17.5, 37), (24, 39), (30, 37.6), (32.5, 41), (29, 46.5), (24.5, 49.5), (20, 46.5)], scarf)   # the scarf
            c.blob([(18, 42.8), (22, 45), (27, 44.6), (30.5, 42.4), (29, 46.5), (24.5, 49.5), (20, 46.5)], scarfd)
            c.line([(18.6, 40.2), (23, 41.4), (29, 39.8)], scarfl, smooth=True)
            c.poly([(4, 45.4), (7.4, 43.8), (27, 70), (22, 70)], strap)                                 # the satchel strap
    rot = (0, -5, 3)[mood]
    earback = (0, -4, 30)[mood]
    with c.group(ink), c.at(rot=rot, about=(22, 34)):
        with c.at(rot=earback * 0.6, about=(30.5, 14.5)):
            c.blob([(26.4, 14), (27.6, 9.4), (30, 6.8), (32.8, 8.2), (34, 12.4), (33.6, 16.6)], rim)
            c.blob([(27.8, 14.4), (28.8, 10.2), (30.2, 8.4), (31.8, 9.4), (32.6, 12.6), (32.4, 16.4)], furd)
        head = spline([(19.5, 13.5), (27, 13), (32.5, 15), (35.5, 18.5), (37.5, 22), (40.6, 25), (40.6, 28), (37, 30.4), (32.5, 32.8), (27, 34.8), (21, 34.6), (15.5, 32), (12, 27), (11.2, 21), (14, 16)])
        c.poly(head, fur)
        with c.clip(head):
            c.blob([(8, 20), (12.5, 23), (14, 28.5), (18, 32), (24, 33.6), (24, 38), (8, 36)], furd)
            c.blob([(20, 13), (27, 13.4), (32, 16), (29, 16.6), (23, 15.4)], furl)
            c.blob([(27.5, 24.4), (32.5, 23.2), (37.5, 23.4), (41.6, 25.6), (41, 28.6), (37, 30.8), (32.5, 33.2), (28, 31.6), (26, 28)], furl)
            c.blob([(22, 32.6), (27, 32.4), (32, 31.4), (36.6, 29.8), (40.6, 28.4), (38, 32), (32.5, 35), (27, 37), (21, 36.6)], gold)   # the pale chin and throat
        with c.at(rot=-earback, about=(14.5, 17.5)):
            c.blob([(11.4, 20.6), (8.6, 14.6), (9.6, 9.4), (13, 7.6), (16.6, 9.8), (18.8, 15.2)], rim)
            c.blob([(12.2, 19.4), (10.2, 14.6), (11, 10.8), (13.2, 9.6), (15.6, 11.4), (17.2, 15.4), (15, 18.4)], furd)
            c.line([(11.4, 20.6), (15, 18.2), (18.8, 15.2)], ink)
        # the eyes
        top, bot, sl = ((0.2, 0.0, 0), (0.06, 0.36, 0), (0.3, 0.0, 9))[mood]
        iris = (57, 32, 16)
        eye(c, 23.4, 22.6, 3.3, 3.0, iris, look=(0.8, 0.1), top=top, bot=bot, slant=sl, lash=BLACK, ir=2.4, pupil=None, glint=(1.0, -1.0), rot=-6)
        eye(c, 32.2, 21.6, 2.1, 2.7, iris, look=(0.5, 0.1), top=top, bot=bot, slant=-sl, lash=BLACK, ir=1.9, pupil=None, glint=(0.6, -0.9))
        c.line([(20.4, 21), (19, 19.8)], BLACK)                                                         # a lash
        if mood == 0:
            c.line([(19.8, 18.6), (23, 17.2), (26.6, 18.2)], ink, smooth=True)
            c.line([(30.4, 17.6), (32.6, 16.8), (34.4, 17.6)], ink, smooth=True)
        elif mood == 1:
            c.line([(19.6, 17.2), (22.6, 15.2), (26.6, 16.8)], ink, smooth=True)
            c.line([(30.4, 17.4), (32.6, 16.6), (34.4, 17.4)], ink, smooth=True)
        else:
            c.line([(19.4, 18), (23, 18.2), (27.2, 20)], ink, w=1.6, smooth=True)
            c.line([(30, 19.4), (32.6, 18), (34.8, 17.8)], ink, w=1.6, smooth=True)
        # the nose and the mouth
        c.blob([(39.4, 24.2), (41.2, 24), (42.2, 25.4), (41.4, 26.8), (39.6, 26.4)], BLACK)
        if mood == 0:
            c.line([(40, 28.4), (36.6, 30), (33, 30.2), (31.4, 28.8)], ink, smooth=True)
        elif mood == 1:
            grin = spline([(30.6, 27.6), (33, 29.8), (36.6, 30.2), (40.2, 28.2), (39.4, 30.2), (36.4, 31.8), (32.8, 31.4)])
            c.poly(grin, WHITE)
            c.line(grin, ink, closed=True)
        else:
            c.line([(40, 28.6), (36.6, 29.8), (32.6, 30.2), (31, 31.2)], ink, smooth=True)


def fox(c, mood, big):
    fur, furd, furl = (213, 100, 8), (180, 74, 0), (246, 131, 32)
    wht, whtd = (255, 255, 255), (213, 213, 213)
    dark = (41, 32, 16)
    jac, jacd = (255, 139, 32), (213, 100, 8)
    ink = (57, 32, 16)
    backdrop(c, (0, 49, 172), (41, 90, 222), kind='slant', at=(24, 24))
    with c.group(ink):
        body = spline([(-4, 70), (-2, 50), (4, 44.5), (13, 41), (23, 39.5), (33, 40.5), (41, 44), (47, 50), (49, 70)])
        c.poly(body, jac)
        with c.clip(body):
            c.poly([(-4, 70), (-2, 50), (4, 44.5), (9, 42.6), (7, 53), (7, 70)], jacd)
            c.poly([(3.5, 45), (8, 43), (10.5, 70), (5.5, 70)], WHITE)                                 # the stripe
            c.blob([(16, 41.5), (18, 36), (24, 38), (31, 37.5), (33, 41.5), (29, 47), (24, 50), (19.5, 46.5)], wht)   # the chest
            c.blob([(18, 43.5), (22, 45.5), (27, 45), (30, 43), (29, 47), (24, 50), (19.5, 46.5)], whtd)
            c.poly([(10.5, 42), (17, 40.4), (20.5, 47.5), (17, 53)], dark)                              # the collar
            c.poly([(32, 40.6), (39, 43), (36.5, 52), (30, 47.5)], dark)
            c.line([(24.5, 50), (24.5, 70)], jacd)
    with c.group(ink):
        far = spline([(24.5, 15), (27, 8), (30.5, 2.5, 1), (33, 9.5), (33, 18)])
        c.poly(far, fur)
        with c.clip(far):
            c.rect(20, 0, 40, 6.5, dark)
            c.blob([(26.8, 14), (28.6, 8.6), (30.2, 6, 1), (31.4, 10.5), (31, 15.5)], whtd)
        head = spline([(21, 13), (27, 13), (31.5, 16), (34.4, 20), (37.6, 23.6), (40.6, 26), (42, 28.4), (40.6, 31.2), (36.4, 32.8), (32, 35.6), (26.5, 38.2), (20, 38), (14, 37), (9.5, 36.4, 1), (11.6, 32.4), (7.6, 30, 1), (10.4, 24.5), (12.5, 17.5), (16, 14)])
        c.poly(head, fur)
        with c.clip(head):
            c.blob([(22, 12.5), (28, 13), (33, 17), (35.5, 21.5), (32, 20), (27, 16)], furl)
            c.blob([(7, 20), (11.5, 24), (12.5, 29), (9, 30), (6, 26)], furd)
            c.blob([(29, 27.4), (34.5, 26.4), (39.4, 27), (42.6, 29.2), (40.6, 32), (36.4, 33.4), (32, 36.2), (26.5, 39), (19, 39), (8, 37.5), (7, 30), (12.5, 30.5), (17.5, 33), (22.5, 31)], wht)
            c.blob([(17, 35.5), (23, 37), (29.6, 35.6), (34, 33.4), (34, 38), (26, 41), (16, 40)], whtd)
        near = [(11.4, 20), (9.6, 11), (10.8, 1.5), (16.6, 7.2), (20.8, 14.6)]
        c.poly(near, fur)
        with c.clip(near):
            c.rect(6, 0, 22, 6, dark)
            c.blob([(12.8, 16.6), (12, 9.4), (12.4, 5.4, 1), (16, 9.8), (18.2, 14.6)], whtd)
        c.line([(11.4, 20), (16, 16.4), (20.8, 14.6)], furd)
        amber = (255, 172, 82)
        eye(c, 23.4, 23.2, 3.2, 3.2, amber, look=(0.7, 0.0), top=0.14, slant=4, lash=ink, ir=2.4, pr=1.2)
        eye(c, 32.2, 22.4, 2.1, 2.9, amber, look=(0.5, 0.0), top=0.14, slant=-4, lash=ink, ir=1.9, pr=1.0)
        c.line([(19.4, 17.8), (22.8, 16.2), (27, 18)], ink, w=1.6, smooth=True)                          # one brow cocked
        c.line([(30.2, 18.8), (32.4, 18), (34.6, 18.6)], ink, w=1.6, smooth=True)
        c.blob([(39.4, 25.8), (41.8, 25.6), (43.2, 27.4), (42.2, 29.2), (39.8, 28.8)], BLACK)
        # A relaxed asymmetric smile instead of a wide outlined tooth grid.
        c.line([(29.8, 29.1), (31.8, 31.6), (35.5, 32.6), (40.3, 31.1)], ink, w=1.15, smooth=True)
        c.line([(32.5, 34), (35.8, 34.5), (38.1, 33.5)], whtd, smooth=True)
        c.line([(29.8, 29.1), (29, 28.4)], ink)


def vex(c, mood, big):
    hel, held, hell, hell2 = (0, 0, 49), (8, 8, 8), (123, 0, 123), (172, 0, 172)
    vis, visl = (0, 0, 98), (0, 32, 115)
    mag, magl = (255, 0, 255), (255, 139, 255)
    coat, coatl = (16, 16, 16), (49, 49, 49)
    backdrop(c, (57, 57, 57), (90, 90, 90), kind='slant', at=(24, 22))
    with c.group(BLACK):
        body = spline([(-4, 70), (-2, 50), (4, 45), (13, 42), (24, 41), (34, 42), (42, 45), (47, 50), (49, 70)])
        c.poly(body, coat)
        with c.clip(body):
            c.poly([(38, 43), (47, 50), (49, 70), (43, 70), (42, 52)], coatl)
            c.poly([(9, 46), (12, 33), (19, 38), (23.5, 47), (19, 56)], coatl)                           # the high collar
            c.poly([(39, 45.5), (37, 34), (30.5, 38.5), (26.5, 47), (31, 56)], coatl)
            c.line([(9, 46), (12, 33), (19, 38), (23.5, 47)], mag)
            c.line([(39, 45.5), (37, 34), (30.5, 38.5), (26.5, 47)], mag)
            c.line([(25, 48), (25, 70)], mag)
            c.ell(11.5, 53, 1.8, 1.8, magl)                                                           # the comet badge
            c.line([(10, 51.6), (5.5, 48.4)], mag)
            c.line([(10.4, 52.6), (6.5, 50.4)], mag)
    with c.group(BLACK):
        c.poly([(16, 5.5), (20.5, 0.4), (27, -0.8), (32.5, 3.2), (34.5, 8.5), (31, 6.5), (27, 3), (21.5, 3.2)], held)   # the crest
        helm = spline([(23, 1.5), (30, 3), (35.5, 8.5), (38.6, 16), (39.6, 24), (38.6, 31), (35, 36.4), (29, 39.4), (22, 39.6), (16, 37.6), (12, 32.5), (10, 25), (10.2, 16), (12.8, 8.5), (17, 3.6)])
        c.poly(helm, hel)
        with c.clip(helm):
            c.blob([(6, 12), (11, 16), (11.5, 26), (14, 34), (20, 39), (10, 42), (4, 30)], held)
            c.blob([(21, 2.5), (28, 3), (34, 8), (37, 15.5), (32.5, 12), (27, 7)], hell)
            c.blob([(27, 4), (31.6, 7.6), (34.4, 12), (31, 9)], hell2)
            c.line([(22, 2), (25.6, 8), (27.4, 15.4)], held, smooth=True)
            visor = spline([(15.5, 17.5, 1), (26, 15.4), (36.5, 16.4), (39.8, 19.6), (39.8, 25.4), (36.4, 27.6), (32.4, 28.4), (30.6, 31.4, 1), (28.4, 28.8), (17, 27.6), (14.4, 22.6)])
            c.poly(visor, vis)
            with c.clip(visor):
                c.poly([(14, 29), (40, 22.5), (40, 32), (14, 32)], held)
                c.poly([(17.5, 16), (22, 16), (18.5, 29), (14, 29)], visl)
                c.poly([(28.6, 14), (32.4, 14), (28, 32), (24.2, 32)], mag)
                c.poly([(33.2, 14), (34.6, 14), (30.2, 32), (28.8, 32)], magl)
            c.line(visor, held, closed=True)
            for vy in (32.4, 34.4, 36.4):
                c.line([(33.4, vy), (36.6 - (vy - 32.4) * 0.6, vy - 1.2)], hell)
            c.line([(13, 30), (20, 33.6), (28, 34.6)], hell, smooth=True)
        c.ell(12.4, 25, 2.6, 3.6, held)
        c.ell(12.2, 25, 1.2, 1.9, hell)


# who: (the drawing, the square of it a file portrait shows: its corner and its side in units)
CREW = {W.ROOK: (rook, (-4.0, -4.0, 56.0)), W.PIP: (pip, (-4.0, -2.0, 56.0)), W.NOVA: (nova, (-4.0, -3.0, 56.0)),
        W.DUSTY: (dusty, (-4.0, -4.0, 56.0)), W.QUILL: (quill, (-7.0, -5.0, 56.0)), W.JUNO: (juno, (-4.0, -2.0, 56.0)),
        W.KESTREL: (kestrel, (-4.0, -3.0, 56.0)), W.SABLE: (sable, (-4.0, -3.0, 56.0)), W.FOX: (fox, (-4.0, -3.0, 56.0)),
        W.VEX: (vex, (-4.0, -4.0, 56.0))}
MOODS = ('calm', 'glad', 'grave')
_made = None


def portraits():
    """{who: {'talk': [calm, glad, grave] (48 x 48 each; [] for the pilot and the pirate captain), 'file': 64 x 64}}."""
    global _made
    if _made is None:
        _made = {}
        for who, (draw, win) in CREW.items():
            talk = []
            if who not in (W.FOX, W.VEX):
                for mood in range(3):
                    c = Pic(TALK)
                    draw(c, mood, False)
                    talk.append(c.rows())
            c = Pic(FILE, win)
            draw(c, 0, True)
            _made[who] = {'talk': talk, 'file': c.rows()}
    return _made


def check(ps=None):
    """The gate: everybody is there, every picture has its size and no more than MAX_COLORS colours, and a crew member's
    three moods are three different pictures. Raises AssertionError with what is wrong."""
    ps = ps or portraits()
    assert sorted(ps) == list(range(W.ROOK, W.VEX + 1)), 'portraits of %s' % sorted(ps)
    for who in sorted(ps):
        name, p = W.NAMES[who], ps[who]
        assert len(p['talk']) == (0 if who in (W.FOX, W.VEX) else 3), '%s: %d dialogue portraits' % (name, len(p['talk']))
        for what, rows, n in [(MOODS[i], t, TALK) for i, t in enumerate(p['talk'])] + [('file', p['file'], FILE)]:
            assert len(rows) == n and all(len(r) == n for r in rows), '%s %s: not %d x %d' % (name, what, n, n)
            cols = {px for r in rows for px in r}
            assert all(len(px) == 3 and all(isinstance(v, int) and 0 <= v <= 255 for v in px) for px in cols), '%s %s: a colour' % (name, what)
            assert len(cols) <= MAX_COLORS, '%s %s: %d colours' % (name, what, len(cols))
        for i in range(len(p['talk'])):
            for j in range(i):
                diff = sum(a != b for ra, rb in zip(p['talk'][i], p['talk'][j]) for a, b in zip(ra, rb))
                assert diff >= 40, '%s: %s and %s differ in only %d pixels' % (name, MOODS[j], MOODS[i], diff)
    return ps


# ---- a look at them ----
def sheet(out, shown=None):
    """Pictures of the portraits in a folder: every one at 1x and 4x on the panel's dark grey (faces-1x.png, faces-4x.png),
    each person at 6x (face-NAME.png), and the dialogue panel as the game lays it out (talk-1x.png, talk-2x.png)."""
    from PIL import Image, ImageDraw
    import stpal
    shown = shown or stpal.shown()
    ps = portraits()
    panel = shown(30, 30, 30)

    def image(rows):
        im = Image.new('RGB', (len(rows[0]), len(rows)))
        im.putdata([shown(*p) for r in rows for p in r])
        return im

    def strip(who, gap):
        row = Image.new('RGB', (3 * (TALK + gap) + FILE + 2 * gap, FILE + 2 * gap), panel)
        for i, rows in enumerate(ps[who]['talk']):
            row.paste(image(rows), (gap + i * (TALK + gap), gap + FILE - TALK))
        row.paste(image(ps[who]['file']), (gap + 3 * (TALK + gap), gap))
        return row

    os.makedirs(out, exist_ok=True)
    whos = sorted(ps)
    one = Image.new('RGB', (2 * (3 * 52 + FILE + 8) + 4, 5 * (FILE + 8)), panel)
    for k, who in enumerate(whos):
        one.paste(strip(who, 4), ((k // 5) * (3 * 52 + FILE + 12), (k % 5) * (FILE + 8)))
    one.save(os.path.join(out, 'faces-1x.png'))
    one.resize((one.width * 4, one.height * 4), 0).save(os.path.join(out, 'faces-4x.png'))
    for who in whos:
        row = strip(who, 4)
        big = row.resize((row.width * 6, row.height * 6), 0)
        big.paste(row.crop((0, 0, row.width, FILE + 6)), (0, 0))
        big.save(os.path.join(out, 'face-%s.png' % W.NAMES[who].lower()))
    # the dialogue panel: station.c's panel (2, 104, 236, 54) with the portrait at (5, 107), on a stand-in room
    crew = [who for who in whos if ps[who]['talk']]
    talk = Image.new('RGB', (3 * 244 + 4, len(crew) * 164 + 4), (0, 0, 0))
    for k, who in enumerate(crew):
        for mood in range(3):
            im = Image.new('RGB', (240, 160), shown(74, 74, 82))
            d = ImageDraw.Draw(im)
            d.rectangle([0, 80, 239, 159], fill=shown(106, 98, 90))
            d.rectangle([2, 104, 237, 157], fill=panel)
            im.paste(image(ps[who]['talk'][mood]), (5, 107))
            d.text((58, 106), W.NAMES[who], fill=shown(255, 255, 49))
            for i in range(3):
                d.text((58, 118 + i * 10), ('THREE ROWS OF TWENTY-NINE', 'LETTERS BESIDE THE FACE:', MOODS[mood].upper() + '.')[i], fill=shown(205, 180, 156))
            talk.paste(im, (4 + mood * 244, 4 + k * 164))
    talk.save(os.path.join(out, 'talk-1x.png'))
    talk.resize((talk.width * 2, talk.height * 2), 0).save(os.path.join(out, 'talk-2x.png'))
    return ps


if __name__ == '__main__':
    made = sheet(sys.argv[1] if len(sys.argv) > 1 else '.')
    for who_ in sorted(made):
        pics = made[who_]['talk'] + [made[who_]['file']]
        print('%-8s colours %s' % (W.NAMES[who_], ' '.join('%2d' % len({p for r in rows for p in r}) for rows in pics)))
    check(made)
    print('ok')
