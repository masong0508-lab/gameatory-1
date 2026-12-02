"""The sky outside Fox Station's windows: one picture wider and taller than the screen (stars, the world's edge with its
air, day side and night side, the moon, and the far hard light that is the last gate), in flat colours. A room's windows
show a part of it (Room.sky in stgeo.py: the screen's pixel (x, y) shows this picture's (x + ox, y + oy)); the picture
stands still on the screen while the camera moves, as things very far away do.

sky() gives it as runs: for every row the runs (x0, length, slot) of what is not empty space, 16 colour slots, and the
slots' colours for each map the station can hang over (the land below is that city's own). station.py packs it.

    python3 tools/content/stsky.py out.png [map]      a look at it (STATION_PALETTE=<json>: in the screen's colours)
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

W, H = 480, 240
(SPACE, STAR1, STAR2, STAR3, WARM, GLOW, AIR, AIR2, SEA, DEEP, LAND, LAND2, CLOUD, NIGHT, MOON, MOON2) = range(16)
COLORS = [(4, 6, 24), (70, 80, 120), (150, 160, 190), (255, 255, 255), (255, 220, 120), (20, 50, 150), (90, 150, 240),
          (200, 225, 255), (60, 120, 220), (20, 60, 160), (90, 150, 80), (50, 100, 60), (235, 240, 250), (6, 12, 50),
          (200, 200, 205), (110, 110, 120)]
# the land (and for one, the sea) under each map: Freedom City, Los Francos, Corona, Killing Zone, Little Chicago, Woods,
# Desert Deathmatch, Tank Warfare, Big Track, Real Park, Isla Nublar
MAPS = {
    1: {LAND: (150, 150, 110), LAND2: (100, 110, 80)},
    2: {LAND: (200, 180, 120), LAND2: (90, 140, 80)},
    3: {LAND: (130, 130, 130), LAND2: (90, 90, 95)},
    4: {LAND: (110, 130, 110), LAND2: (70, 90, 80)},
    5: {LAND: (40, 120, 50), LAND2: (20, 80, 40)},
    6: {LAND: (220, 170, 100), LAND2: (170, 120, 70)},
    7: {LAND: (160, 140, 90), LAND2: (110, 100, 70)},
    8: {LAND: (170, 110, 80), LAND2: (120, 80, 60)},
    9: {LAND: (100, 170, 80), LAND2: (60, 120, 60)},
    10: {LAND: (60, 150, 70), LAND2: (30, 100, 60), SEA: (70, 160, 210)},
}
CX, CY, R = 240, 700, 560           # the world: a disc whose top edge crosses the lower part of the picture
SUN = (-0.9, 0.1, 0.42)             # from the left and a little toward us: day on the left, night on the right
MOON_AT, MOON_R = (300, 118), 10    # (the moon and the gate hang low, near the world's edge: a window is at most
GATE_AT = (150, 122)                # some 70 rows tall, and the deck's shows all three)


class Rand:
    """A small fixed series (the same picture on every machine)."""
    def __init__(self, seed):
        self.s = seed

    def next(self, n):
        self.s = (self.s * 1103515245 + 12345) & 0x7fffffff
        return (self.s >> 8) % n


def ground(x, y):
    """The slot of a pixel of the world's disc."""
    nx, ny = (x - CX) / R, (CY - y) / R
    nz = math.sqrt(max(0.0, 1 - nx * nx - ny * ny))
    lit = nx * SUN[0] + ny * SUN[1] + nz * SUN[2]
    land = math.sin(11 * nx + 0.8) * math.cos(8 * nz - 0.4) + 0.5 * math.sin(19 * nz + 5 * nx) + 0.35 * math.sin(23 * nx - 7 * nz + 1)
    cloud = math.sin(31 * nz + 5 * math.sin(4 * nx + 0.5)) + 0.6 * math.sin(13 * nx + 23 * nz + 2)
    if lit < 0:                                             # night: the land is known only by its lights, the traffic on its
        u = x // 6                                          # roads in short streaks (a streak is one run: the hub's window
        if land > 0.5 and (u * 7 + y * 13 + (u * y) % 11) % 23 == 0:    # shows a band of them, and every run costs)
            return WARM
        return NIGHT
    dusk = lit < 0.07
    if cloud > 1.3 and not dusk:
        return CLOUD
    if land > 0.5:
        return LAND2 if dusk or land > 1.0 else LAND
    return DEEP if dusk or nz > 0.16 else SEA


def picture():
    """The picture as rows of slots."""
    px = [[SPACE] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            d = math.hypot(x + 0.5 - CX, y + 0.5 - CY)                  # (from the pixel's middle: no nick at the top of the arc)
            if d > R + 7:
                continue
            lit = ((x - CX) * SUN[0] + (CY - y) * SUN[1]) / R             # (at the edge the surface faces sideways)
            if d > R:
                if lit < 0:
                    px[y][x] = GLOW if d <= R + 2 else SPACE
                elif lit < 0.04:                                       # dusk: the air thins before it goes dark
                    px[y][x] = AIR if d <= R + 2 else GLOW if d <= R + 4 else SPACE
                else:
                    px[y][x] = AIR2 if d <= R + 1 else AIR if d <= R + 3 else GLOW
            else:
                px[y][x] = ground(x, y)
    # the stars: a thin scatter, and a river of faint ones across the upper sky
    rnd = Rand(20261202)
    spots = [(rnd.next(W), rnd.next(H), rnd.next(100)) for _ in range(300)]
    for _ in range(140):
        x = rnd.next(W)
        spots.append((x, 30 + x * 12 // 100 + rnd.next(15) + rnd.next(15) - 14, 20 + rnd.next(60)))
    for x, y, k in spots:
        if not (0 <= x < W and 0 <= y < H) or px[y][x] != SPACE:
            continue
        if k >= 98 and 1 <= x < W - 1 and 1 <= y < H - 1:              # a bright one, with a small cross
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                if px[y + dy][x + dx] == SPACE:
                    px[y + dy][x + dx] = STAR1
            px[y][x] = STAR3
        else:
            px[y][x] = STAR3 if k >= 94 else WARM if k >= 91 else STAR2 if k >= 70 else STAR1
    # the moon, lit from the left, with three marks
    mx, my = MOON_AT
    for y in range(my - MOON_R, my + MOON_R + 1):
        for x in range(mx - MOON_R, mx + MOON_R + 1):
            dx, dy = x - mx, y - my
            if dx * dx + dy * dy > MOON_R * MOON_R + 2:
                continue
            dark = (dx - 5) ** 2 + dy * dy < 50 and dx > 2
            crater = any((dx - a) ** 2 + (dy - b) ** 2 <= c for a, b, c in ((-4, -3, 3), (-2, 4, 2), (-6, 2, 1)))
            px[y][x] = MOON2 if dark or crater else MOON
    # the last gate: a hard point that does not twinkle
    gx, gy = GATE_AT
    for dx, dy, s in ((0, 0, STAR3), (1, 0, STAR3), (-1, 0, STAR2), (2, 0, STAR2), (0, -1, STAR2), (0, 1, STAR2), (-2, 0, STAR1), (3, 0, STAR1),
                      (0, -2, STAR1), (0, 2, STAR1), (1, -1, STAR1), (1, 1, STAR1)):
        px[gy + dy][gx + dx] = s
    return px


def sky():
    """{'size': (W, H), 'base': the empty sky's slot, 'rows': [[(x0, length, slot), ...] a row], 'colors': {None: [16 rgb],
    map: [16 rgb]}} (8 bits a channel)."""
    rows = []
    for line in picture():
        runs, x = [], 0
        while x < W:
            s = line[x]
            n = 1
            while x + n < W and line[x + n] == s:
                n += 1
            if s != SPACE:
                runs.append((x, n, s))
            x += n
        rows.append(runs)
    colors = {None: list(COLORS)}
    for m, over in MAPS.items():
        colors[m] = [over.get(i, c) for i, c in enumerate(COLORS)]
    return {'size': (W, H), 'base': SPACE, 'rows': rows, 'colors': colors}


def image(which=None, shown=None):
    """The picture as a PIL image (a look at home, and stgeo.py's windows)."""
    from PIL import Image
    import stpal
    shown = shown or stpal.shown()
    s = sky()
    col = [shown(*c) for c in s['colors'].get(which, s['colors'][None])]
    img = Image.new('RGB', (W, H), col[s['base']])
    p = img.load()
    for y, runs in enumerate(s['rows']):
        for x0, n, slot in runs:
            for x in range(x0, x0 + n):
                p[x, y] = col[slot]
    return img


if __name__ == '__main__':
    s = sky()
    n = sum(len(r) for r in s['rows'])
    print('%d x %d, %d runs, the busiest row %d' % (W, H, n, max(len(r) for r in s['rows'])))
    if len(sys.argv) > 1:
        from PIL import Image
        m = int(sys.argv[2]) if len(sys.argv) > 2 else None
        image(m).resize((W * 2, H * 2), Image.NEAREST).save(sys.argv[1])
