"""The planet's disc out to the ground's horizon, and the tiles in its colour left out (GBA).

Over a patch the GBA draws the planet's disc as the ground's own horizon ring and leaves out the tiles that are in the
disc's colour (planet.c: ground_ring, surround, lq_skip, surround_mark). Checked here:

- the sums the rule rests on, with the game's own integers at every height the patch is drawn from;
- pictures: three made-up planets from thousands of views, drawn by the game's own code with the change on and
  off (an A/B build's switch), differ at the planet's rim alone, but for a pixel here and there where the border
  between a tile and one left out moves by one.

The sums. The ground is the paraboloid y = -d^2 / 2 Re under a camera `alt` up; D, with D^2 = 2 Re alt, is how far out
a ray from the camera is tangent to it. A tile is flat between corners that stand on the ground, so a point of it, d
out from the nadir, lies under the ground: delta under it, where the ground itself is s = alt (d / D)^2 down. The ray
from the camera to that point meets the ground first, at a fraction tau of the way out from the nadir:
s tau^2 - (alt + s + delta) tau + alt = 0. The left side is convex in tau, so
    tau >= alt / (alt + s + delta)            (its chord from tau = 0)
    tau >= 1 - delta / (alt - s + delta)      (its tangent at tau = 1)
and delta is at most the ring's own drop less s (every corner is within the horizon's ring, r out), and at most
alt (R / D)^2 for a tile within a circle of radius R (the weighted spread of its corners). So a tile is seen where the
ground from its own footprint in toward the nadir is, no farther in than those bounds say.

No ROM-derived tables, geometry, palette or images are needed.
"""
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest


SRC = Path(__file__).resolve().parents[2] / "src"


def define(name):
    for source in ("planet.c", "planet.h"):
        found = re.search(r"^#define %s (\d+)\b" % name, (SRC / source).read_text(), re.M)
        if found:
            return int(found.group(1))
    raise AssertionError("planet's %s is gone" % name)


def frame(alt):
    """pl_begin's and pl_radius's integers for a height: the sag's factor, and the horizon ring's radius (units)"""
    lo, hi = define("PL_LO"), define("PL_HI")
    x = 0 if alt <= lo else 1024 if alt >= hi else (alt - lo) * 1024 // (hi - lo)
    w = (x * x * (3072 - 2 * x)) >> 20
    u = min(alt * w // 5120, 25000)
    kq = u * 4096 // alt
    dt = (alt * math.isqrt((131072 << 8) // u) >> 4) * 15 >> 4
    qmax = (dt >> 5) ** 2
    return kq, 32 * (((math.isqrt(qmax) * 16530 + 16383) >> 14) + 2)


class PlanetDiscSums(unittest.TestCase):
    """groundv's sag is ((d / 32)^2 >> 9) * kq >> 10: d^2 kq / 2^29, so D^2 = alt 2^29 / kq."""

    def heights(self):
        return range(define("PL_COVER_OFF"), 200001, 25)

    def test_a_tile_round_the_map_is_seen_no_nearer_the_nadir_than_half_way(self):
        # surround_mark's boxes reach in to half way: the horizon's ring must stay that far inside the tangent
        worst = 0
        for alt in self.heights():
            kq, r = frame(alt)
            ratio = r * r * kq / (alt * 2 ** 29)                    # (r / D)^2
            worst = max(worst, ratio)
            self.assertLess(ratio, 0.92, "the horizon's ring is too near the tangent at %d" % alt)
        self.assertGreater(1 / (1 + worst), 0.52)

    def test_a_tile_of_the_map_is_seen_within_a_square_of_its_own(self):
        # lq_skip looks at a tile's own squares and their neighbours: a tile of 16 cells must be seen less than one
        # square of the lattice (16 cells from HIGH_PATCH up, 8 below, where only squares within three heights are
        # drawn) in toward the nadir
        high = define("HIGH_PATCH")
        circle = 2 * 8192 ** 2                                      # a 16-cell tile's half diagonal, squared
        for alt in self.heights():
            kq, r = frame(alt)
            tangent = alt * 2 ** 29 / kq
            reach = r if alt >= high else min(r, 3 * alt + math.isqrt(circle) + 256)
            spread = circle / tangent
            pull = reach * spread / (1 - reach * reach / tangent + spread)
            self.assertLess(pull, 16384 if alt >= high else 8192, "a map tile is seen too far in at %d" % alt)


def world(seed, sun_far, sun_turn):
    """A made-up planet as tools/mkplanet.py lays one out: seven classes of ground, the far ground by day in the
    disc's colour (33) but for one class, a terminator sun_far cells from the map's middle."""
    state = [seed]

    def rnd():
        state[0] = (state[0] * 1664525 + 1013904223) & 0xffffffff
        return state[0] >> 8
    col = [[40 + 8 * row + c if c < 7 else 0 for c in range(8)] for row in range(9)]
    for c in range(6):
        col[2][c] = 33
    col[1][0] = 33
    sun = [round(127 * math.cos(sun_turn)), round(127 * math.sin(sun_turn)), sun_far]
    sur = [rnd() % 7 for _ in range(25)]
    jit = []
    for j in range(6):
        for i in range(6):
            jit += [0, 0] if i in (2, 3) and j in (2, 3) else [rnd() % 57 - 28, rnd() % 57 - 28]
    cld = []
    for _ in range(8):
        cld += [rnd() % 256, rnd() % 256, 20 + rnd() % 40]

    def lit(x, z, w, h, s):                                         # (mkplanet's sunrow)
        cx, cz = (x + w / 2) * s, (z + h / 2) * s
        d = (int((cx - 64) * sun[0] + (cz - 64) * sun[1]) >> 7) - sun[2]
        return 0 if d < 0 else 1 if d < 45 else 2
    fine, coarse, merged = [], [], []
    for z in range(8):
        for x in range(8):
            cut = rnd() % 4                                         # 8-cell blocks: whole, two halves either way, four
            parts = ([(0, 0, 2, 2)], [(0, 0, 1, 2), (1, 0, 1, 2)], [(0, 0, 2, 1), (0, 1, 2, 1)],
                     [(0, 0, 1, 1), (1, 0, 1, 1), (0, 1, 1, 1), (1, 1, 1, 1)])[cut]
            fine.append([(2 * x + i, 2 * z + j, w << 4 | h, rnd() % 7 | lit(2 * x + i, 2 * z + j, w, h, 8) << 3)
                         for i, j, w, h in parts])
            coarse.append([(x, z, 0x11, rnd() % 7 | lit(x, z, 1, 1, 16) << 3)])
    taken = [[0] * 8 for _ in range(8)]
    for z in range(8):
        for x in range(8):
            if taken[z][x]:
                continue
            w, h = 1 + rnd() % 4, 1 + rnd() % 4
            while x + w > 8 or any(taken[z][x + i] for i in range(w)):
                w -= 1
            h = min(h, 8 - z)
            for j in range(h):
                for i in range(w):
                    taken[z + j][x + i] = 1
            merged.append((x, z, w << 4 | h, rnd() % 7 | lit(x, z, w, h, 16) << 3))
    return dict(col=col, sun=sun, sur=sur, jit=jit, cld=cld, rects=([[] for _ in range(64)], fine, coarse, [merged]))


def tables(worlds):
    flat, sb = [], []
    for w in worlds:
        per = []
        for squares in w["rects"]:
            index = [len(flat)]
            for square in squares:
                flat += square
                index.append(len(flat))
            per.append(index)
        sb.append(per)

    def rows(values):
        return ", ".join("{%s}" % ", ".join(str(v) for v in row) for row in values)
    return "\n".join((
        "const u8 pl_col[11][9][8] = {%s};" % ", ".join("{%s}" % rows(w["col"]) for w in worlds),
        "const u8 pl_ring[11][6] = {%s};" % rows([[31, 32, 33, 34, 35, 36]] * len(worlds)),
        "const u8 pl_sur[11][25] = {%s};" % rows(w["sur"] for w in worlds),
        "const s8 pl_jit[11][72] = {%s};" % rows(w["jit"] for w in worlds),
        "const u8 pl_cld[11][24] = {%s};" % rows(w["cld"] for w in worlds),
        "const s16 pl_sun[11][3] = {%s};" % rows(w["sun"] for w in worlds),
        "const u16 pl_sb[11][4][65] = {%s};" % ", ".join("{%s}" % rows(per) for per in sb),
        "const u8 pl_rect[][4] = {%s};" % rows(flat)))


HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#define MERGE
#include "gba.h"
u32 spd_off;                        /* an A/B build's switches and counts (render.c has them on the GBA alone) */
u16 spd_cnt[8];
#include "render.c"
#include "planet.c"
#include "fx.c"

const u32 rtab[2048] = { RTAB };
const u32 erecip[2561] = { ERECIP };
const s16 sin_table[4096] = { SINTAB };
WORLDS
u8 opt_planet = 1, sp_map;

static u8 page[2][240 * 160];
static long stray;

/* raster()'s spans, as fill.s fills them: a pixel is set when its centre lies between the edges */
void fill_trap(u8 *row, int rows, s32 xl, s32 sl, s32 xr, s32 sr, u32 color4)
{
    for (; rows > 0; rows--, row += 240, xl += sl, xr += sr)
        for (s32 x = (xl + 0x7fff) >> 16, e = (xr + 0x7fff) >> 16; x < e; x++) {
            if (row < back || row >= back + 240 * 160 || x < 0 || x >= 240)
                stray++;
            else
                row[x] = (u8)color4;
        }
}

/* (textured kinds: the planet queues none) */
void tex_rows(u8 *b, int y, int rows, s32 xl, s32 sl, s32 xr, s32 sr, int type, const void *info, int color, int *done)
{
    (void)b, (void)y, (void)rows, (void)xl, (void)sl, (void)xr, (void)sr, (void)type, (void)info, (void)color, (void)done;
    stray++;
}

void tex_wall(u8 *b, const s16 *xy, int n, const TexWall *t, int color)
{
    (void)b, (void)xy, (void)n, (void)t, (void)color;
    stray++;
}

static u32 seed = 0x2545f491;
static u32 word(void) { seed = seed * 1664525u + 1013904223u; return seed >> 8; }
static s32 between(s32 lo, s32 hi) { return lo + (s32)(word() % (u32)(hi - lo + 1)); }

static void look(s32 yaw, s32 pitch, s32 roll)
{
    s32 sy = fsin(yaw), cy = fcos(yaw), sp = fsin(pitch), cp = fcos(pitch), sr = fsin(roll), cr = fcos(roll);
    V3 r = {cy, 0, -sy}, u = {(-sp * sy) >> 14, cp, (-sp * cy) >> 14};
    cam.m.f = (V3){(cp * sy) >> 14, sp, (cp * cy) >> 14};
    cam.m.r = (V3){(r.x * cr + u.x * sr) >> 14, (u.y * sr) >> 14, (r.z * cr + u.z * sr) >> 14};
    cam.m.u = (V3){(u.x * cr - r.x * sr) >> 14, (u.y * cr) >> 14, (u.z * cr - r.z * sr) >> 14};
}

/* the planet's background as the frame paints it, into a page: 0 with no planet in sight */
static int draw(int which, s32 alt, u32 off, u32 t)
{
    static const u16 cols[5] = {1, 2, 3, 4, 5};
    static const s32 bounds[6] = {12000, 8000, 4000, 0, -4000, -8000};
    pool_at = __pool_a;
    npoly = nbg = 0;
    spd_off = off;
    pl.t = t;
    back = page[which];
    memset(back, 0, sizeof page[0]);
    if (!pl_begin(alt))
        return 0;
    pl_draw(cols, bounds);
    for (int i = 0; i < nbg; i++)
        raster(PPTR(bglist[i]));
    return 1;
}

/* sky or air (the bands 1 .. 5, the atmosphere 31, nothing 0) within `reach` pixels, in either picture: the rim */
static int rim(int x, int y, int reach)
{
    for (int j = y - reach; j <= y + reach; j++)
        for (int i = x - reach; i <= x + reach; i++)
            if (i >= 0 && i < 240 && j >= 0 && j < 160 && (page[0][j * 240 + i] < 33 || page[1][j * 240 + i] < 33))
                return 1;
    return 0;
}

/* Has a border between two colours moved by a pixel here? The new colour was a neighbour's, the old one still is.
   (Two tiles that share an edge do not quite agree on it: a tile wholly within the horizon and one cut by it round
   their corners differently, a twentieth of a pixel, which along a flat edge is a pixel or two. The later one had
   those pixels; with it left out the earlier one has them.) */
static int moved(int x, int y)
{
    int a = page[0][y * 240 + x], b = page[1][y * 240 + x], was = 0, is = 0;
    for (int j = y - 1; j <= y + 1; j++)
        for (int i = x - 1; i <= x + 1; i++)
            if (i >= 0 && i < 240 && j >= 0 && j < 160) {
                was |= page[0][j * 240 + i] == b;
                is |= page[1][j * 240 + i] == a;
            }
    return was && is;
}

int main(int argc, char **argv)
{
    const int views = argc > 1 ? atoi(argv[1]) : 3000, reach = 3;
    long seen = 0, on = 0, round_out = 0, round_marks = 0, map_out = 0, map_kept = 0, pixels = 0, most = 0, bad = 0;
    long borders = 0;
    /* render.c's polygon indices are addresses in the GBA's work RAM: the pool goes where the linker was told it is */
#ifndef MAP_FIXED_NOREPLACE
#define MAP_FIXED_NOREPLACE MAP_FIXED
#endif
    if (mmap((void *)0x02000000, 0x40000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0)
        != (void *)0x02000000) {
        puts("the GBA's work RAM address is taken on this host");
        return 77;
    }
    focal = FOCAL_NORMAL;
    for (int k = 0; k < views; k++) {
        s32 alt = k % 5 == 4 ? between(60000, 150000) : between(8200, 60000);
        pl_set(k % 3);
        cam.pos = (V3){between(-30000, 161000), alt, between(-30000, 161000)};
        look((s32)(word() & 0xffff), k % 7 == 6 ? between(-3000, 2500) : -between(300, 16000), between(-5500, 5500));
        memset(spd_cnt, 0, sizeof spd_cnt);
        if (!draw(0, alt, 512, k))                                  /* as it was: the sphere's disc, every tile */
            continue;
        draw(1, alt, 0, k);
        seen++;
        on += spd_cnt[7], round_out += spd_cnt[1], round_marks += spd_cnt[2], map_out += spd_cnt[3], map_kept += spd_cnt[4];
        long n = 0;
        for (int y = 0; y < 160; y++)
            for (int x = 0; x < 240; x++) {
                int a = page[0][y * 240 + x], b = page[1][y * 240 + x];
                if (a == b)
                    continue;
                n++;
                if (rim(x, y, reach))
                    continue;
                if (moved(x, y))
                    borders++;
                else if (!bad++)
                    fprintf(stderr, "view %d (map %d, height %d, at %d %d): pixel (%d, %d) was colour %d and is %d, away from the rim\n",
                            k, k % 3, alt, cam.pos.x, cam.pos.z, x, y, a, b);
            }
        pixels += n;
        if (n > most)
            most = n;
    }
    printf("%ld views, the disc's tiles left out in %ld: %ld round the map and %ld of the map (%ld kept by a mark, "
           "%ld tiles round the map marking); %ld pixels differ, at most %ld in a view: all at the rim but %ld where a "
           "border moved by a pixel and %ld others\n",
           seen, on, round_out, map_out, map_kept, round_marks, pixels, most, borders, bad);
    if (stray) {
        fprintf(stderr, "%ld spans or polygons outside the page\n", stray);
        return 1;
    }
    /* (the views must put the rule to work, or they show nothing) */
    if (seen < views / 2 || on < seen / 2 || round_out < seen || map_out < seen || map_kept < seen / 4 || round_marks < seen / 4) {
        fprintf(stderr, "the views do not exercise the tiles left out\n");
        return 1;
    }
    /* (borders that move are a few pixels in a few views: more is something else) */
    if (borders > seen / 2) {
        fprintf(stderr, "%ld pixels where a border moved, in %ld views\n", borders, seen);
        return 1;
    }
    /* Corona City by night (space.c sky_draw sets pl_night): the air's ring is the night's deep blue, by day the map's own */
    pl_set(1);
    cam.pos = (V3){65536, 9000, 65536};
    look(0, -16000, 0);
    for (int night = 0; night < 2; night++) {
        pool_at = __pool_a;
        npoly = nbg = 0;
        pl_night = night;
        if (!pl_begin(9000) || fr->lay[0].col != (night ? RING_NIGHT : pl_ring[1][0])) {
            fprintf(stderr, "the air's ring by %s: colour %d\n", night ? "night" : "day", fr ? fr->lay[0].col : -1);
            return 1;
        }
    }
    pl_night = 0;
    return bad != 0;
}
'''


class PlanetDiscPictures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = os.environ.get("HOSTCC", "cc")
        if not shutil.which(compiler):
            raise unittest.SkipTest("requires a host C compiler")
        cls.directory = tempfile.TemporaryDirectory(prefix="stuntfox-planet-disc-")
        cls.addClassCleanup(cls.directory.cleanup)
        work = Path(cls.directory.name)
        program = work / "planet_disc.c"
        reciprocal = ",".join(str(0x80000000 // (2048 + i)) + "u" for i in range(2048))
        edges = ",".join(["0"] + [str((1 << 24) // i) for i in range(1, 2561)])
        sine = ",".join(str(round(16384 * math.sin(2 * math.pi * i / 4096))) for i in range(4096))
        # the terminator across the map, a little way off it (as the game's own maps have it), and nowhere near
        worlds = tables([world(7, 30, 0.7), world(11, 110, 3.9), world(13, 30000, 2.0)])
        program.write_text(HARNESS.replace("RTAB", reciprocal).replace("ERECIP", edges).replace("SINTAB", sine)
                           .replace("WORLDS", worlds))
        cls.binary = work / "planet_disc"
        build = subprocess.run([
            compiler, "-std=gnu11", "-O2", "-ffunction-sections", "-fdata-sections", "-DSPD_AB", "-no-pie",
            "-Wno-attributes", "-Wno-pointer-to-int-cast", "-Wno-int-to-pointer-cast",
            "-I", str(SRC), str(program), "-Wl,--gc-sections",
            "-Wl,--defsym=__pool_a=0x02001000", "-Wl,--defsym=__pool_a_end=0x020038bc", "-o", str(cls.binary),
        ], capture_output=True, text=True)
        if build.returncode:
            raise AssertionError(build.stdout + build.stderr)

    def test_pictures_differ_at_the_rim_alone(self):
        result = subprocess.run([str(self.binary)], capture_output=True, text=True, timeout=120)
        if result.returncode == 77:
            self.skipTest(result.stdout.strip())
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
