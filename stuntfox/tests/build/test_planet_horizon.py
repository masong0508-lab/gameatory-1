"""Horizon-crossing terrain keeps its visible footprint even with no corner inside."""
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SRC = Path(__file__).resolve().parents[2] / "src"

HARNESS = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define MERGE
#include "render.c"
static unsigned generic_divisions;
static unsigned trig_lookups;
static s32 counted_planet_div(s32 a, s32 b);
static s32 counted_planet_sin(s32 a) { trig_lookups++; return fsin(a); }
static s32 counted_planet_cos(s32 a) { trig_lookups++; return fcos(a); }
#define fdiv counted_planet_div
#define fsin counted_planet_sin
#define fcos counted_planet_cos
#include "planet.c"
#undef fcos
#undef fsin
#undef fdiv
#include "fx.c"

static s32 counted_planet_div(s32 a, s32 b)
{
    generic_divisions++;
    return fdiv(a, b);
}

/* Synthetic colours and unjittered tiles exercise the production planet and
   renderer. No ROM-derived tables, geometry, palette or images are needed. */
u8 __pool_a[65536];
const u32 rtab[2048] = { RTAB };
const s16 sin_table[4096] = { SINTAB };
const u8 pl_col[11][9][8] = {
    [0] = {
        {5,10,15,20,25}, {5,10,15,20,25}, {5,10,15,20,25},
        {5,10,15,20,25}, {5,10,15,20,25}, {5,10,15,20,25},
        {5,10,15,20,25}, {5,10,15,20,25}, {5,10,15,20,25}
    },
    [1] = {{5,11,16}, {5,10,15}, {5,12,17}},
    [2] = {{5,10,15}},
    [3] = {[0 ... 8] = {5,10,15}},
    [4] = {[0 ... 8] = {5,10,15}}
};
const u8 pl_sur[11][25] = {[0] = {[11] = 1}};
const s8 pl_jit[11][72] = {{0}};
const u16 pl_sb[11][4][65] = {
    [0] = {
        [1] = {[0 ... 36] = 5, [37 ... 64] = 6},
        [2] = {[0 ... 36] = 6, [37 ... 64] = 7},
        [3] = {0, 1}
    },
    [1] = {[3] = {1, 4}},
    [2] = {[3] = {4, 5}},
    [3] = {[3] = {7, 8}},
    [4] = {[3] = {8, 10}}
};
const u8 pl_rect[][4] = {
    {6, 0, 0x18, 2},
    {2, 1, 0x26, 1},
    {4, 1, 0x23, 2},
    {4, 4, 0x23, 2},
    {6, 3, 0x11, 2},
    {8, 8, 0x22, 3},
    {4, 4, 0x11, 4},
    {4, 5, 0x12, 2},
    {3, 6, 0x11, 1},
    {4, 6, 0x11, 2}
};
static const s16 sun[3] = {0, 0, 1};
static uint64_t geometry_hash = UINT64_C(1469598103934665603);
static void capture_geometry(void);

static void draw_map(const Ctx *c, int map)
{
    pool_at = __pool_a;
    npoly = nbg = 0;
    focal = 136;
    map_now = map;
    patch(c);
    capture_geometry();
}

static void draw(const Ctx *c)
{
    draw_map(c, 0);
}

static const Poly *polygon(int i)
{
    unsigned off = (u16)(bglist[i] - PIDX(__pool_a)) * 4u;
    if (off + sizeof(Poly) > sizeof(__pool_a)) {
        fprintf(stderr, "polygon escaped host pool\n");
        exit(1);
    }
    return (const Poly *)(__pool_a + off);
}

static void hash_word(unsigned value)
{
    geometry_hash = (geometry_hash ^ value) * UINT64_C(1099511628211);
}

static void capture_geometry(void)
{
    hash_word(nbg);
    for (int i = 0; i < nbg; i++) {
        const Poly *p = polygon(i);
        hash_word(p->n);
        hash_word(p->color);
        for (int j = 0; j < 2 * p->n; j++)
            hash_word((u16)p->xy[j]);
    }
}

static long long area(const Poly *p)
{
    long long a = 0;
    for (int i = 0; i < p->n; i++) {
        int j = (i + 1) % p->n;
        a += (long long)p->xy[2*i] * p->xy[2*j+1]
           - (long long)p->xy[2*j] * p->xy[2*i+1];
    }
    return a;
}

static int pixel_covered(const Poly *p, int x, int y)
{
    int pos = 0, neg = 0;
    if (!area(p)) return 0;
    for (int i = 0; i < p->n; i++) {
        int j = (i + 1) % p->n;
        long long d = (long long)(p->xy[2*j] - p->xy[2*i]) * (y - p->xy[2*i+1])
                    - (long long)(p->xy[2*j+1] - p->xy[2*i+1]) * (x - p->xy[2*i]);
        pos |= d > 0;
        neg |= d < 0;
    }
    return !(pos && neg);
}

static int visible(int color)
{
    int count = 0;
    for (int i = 0; i < nbg; i++) {
        const Poly *p = polygon(i);
        if (p->color == color && area(p)) count++;
    }
    return count;
}

static int edge_surround(void)
{
    /* Camera remains in the map. The left surround's near edge is 100000
       units away; its nearest corners are 119563 away. The 107200-unit
       horizon therefore crosses that edge although all four corners miss. */
    Ctx c = {{0,-2845,-16135}, {0,-16135,2845}, {16384,0,0},
             10000, 409, 11222500, 100524, 100000, 65536, 876096, sun};
    draw(&c);
    if (!visible(10)) {
        fprintf(stderr, "visible surround edge vanished when every corner was beyond the horizon\n");
        return 1;
    }
    return 0;
}

static int merged_seam(void)
{
    /* The long western rectangle shares x = 65536 with two eastern
       neighbors. The samples lie between the old projected chord and
       the midpoint of its curved edge. */
    Ctx c = {{16384,0,0}, {0,0,16384}, {0,16384,0},
             35000, 819, 14000000, 115000, 49536, 65536, 10000000, sun};
    draw_map(&c, 1);
    int holes = 0;
    for (int x = 2812; x < 2904; x += 8) {
        int covered = 0;
        for (int i = 0; i < nbg; i++) {
            const Poly *p = polygon(i);
            if ((p->color == 10 || p->color == 15) && pixel_covered(p, x, 1279))
                covered = 1;
        }
        holes += !covered;
    }
    if (holes) {
        fprintf(stderr, "uncovered seam sample points: %d of 12\n", holes);
        return 1;
    }
    /* All three original rectangles use haze row 1. Their individual
       cells would select different rows if they were shaded separately. */
    for (int i = 0; i < nbg; i++) {
        int color = polygon(i)->color;
        if (color != 5 && color != 10 && color != 15) {
            fprintf(stderr, "map cell changed its original rectangle's haze color: %d\n", color);
            return 1;
        }
    }
    return 0;
}

static int horizon_transition(void)
{
    /* The near child ends at z = 98304. The farther child crosses the
       horizon and must use the same camera-space vertices on that edge. */
    const Ctx c = {{16384,0,0}, {0,-14189,8192}, {0,8192,14189},
                   22000, 819, 12278016, 105138, 63520, 64, 4247721, sun};
    draw_map(&c, 3);
    for (int i = 0; i < nbg; i++) {
        const Poly *p = polygon(i);
        if (p->color == 15 && pixel_covered(p, 2088, 920))
            return 0;
    }
    fprintf(stderr, "pixel center (2088, 920) fell between the clipped and unclipped children\n");
    return 1;
}

static int shared_edge(const Poly *p, const Poly *q)
{
    for (int i = 0; i < p->n; i++) {
        int j = (i + 1) % p->n;
        if (p->xy[2*i] == p->xy[2*j] && p->xy[2*i+1] == p->xy[2*j+1])
            continue;
        for (int k = 0; k < q->n; k++) {
            int l = (k + 1) % q->n;
            if (p->xy[2*i] == q->xy[2*l] && p->xy[2*i+1] == q->xy[2*l+1] &&
                p->xy[2*j] == q->xy[2*k] && p->xy[2*j+1] == q->xy[2*k+1])
                return 1;
        }
    }
    return 0;
}

static int shared_horizon_cut(void)
{
    /* Two differently colored cells straddle the horizon and share an
       edge at x = 65536. That edge must end at one projected intersection. */
    const Ctx c = {{16384,0,0}, {0,-14189,8192}, {0,8192,14189},
                   22000, 819, 12278016, 105138, 57000, 2600, 4247721, sun};
    draw_map(&c, 4);
    for (int i = 0; i < nbg; i++) {
        const Poly *p = polygon(i);
        if (p->color != 10 || !area(p))
            continue;
        for (int j = 0; j < nbg; j++) {
            const Poly *q = polygon(j);
            if (q->color == 15 && area(q) && shared_edge(p, q))
                return 0;
        }
    }
    fprintf(stderr, "adjacent horizon-clipped cells emitted different edges\n");
    return 1;
}

static int edge_map(void)
{
    /* The map rectangle [98304,114688] x [0,131072] intersects the horizon
       beside a camera at (6000,65536), although all four corners are out. */
    Ctx c = {{0,5604,15396}, {0,-15396,5604}, {-16384,0,0},
             22000, 819, 12278016, 105138, 6000, 65536, 4247721, sun};
    draw(&c);
    if (!visible(15)) {
        fprintf(stderr, "visible merged map rectangle vanished when every corner was beyond the horizon\n");
        return 1;
    }
    return 0;
}

static int edge_map_far(void)
{
    /* The nearest edge is still within the 112128-unit horizon, although
       the average of the four corner distances exceeds the outer prefilter.
       That average cannot reject a long merged rectangle before clipping. */
    Ctx c = {{0,5604,15396}, {0,-15396,5604}, {-16384,0,0},
             22000, 819, 12278016, 105138, 0, 65536, 4247721, sun};
    draw(&c);
    if (!visible(15)) {
        fprintf(stderr, "visible map edge was rejected by its distant corner average\n");
        return 1;
    }
    return 0;
}

static int enclosing(void)
{
    /* The camera's nadir is inside a surround tile much larger than the
       horizon. Retention needs interior terrain, not a quad made only of
       radially clamped outer corners. A bounded fan must cover the nadir. */
    Ctx c = {{16384,0,0}, {0,0,16384}, {0,16384,0},
             10000, 409, 2441406, 46875, -65536, 65536, 876096, sun};
    draw(&c);
    int covered = 0;
    for (int i = 0; i < nbg; i++) {
        const Poly *p = polygon(i);
        covered |= p->color == 10 && pixel_covered(p, 1920, 1280);
    }
    if (!covered || visible(10) < 3 || nbg > 28) {
        fprintf(stderr, "enclosed horizon needs bounded interior tessellation: covered=%d polygons=%d\n", covered, nbg);
        return 1;
    }
    return 0;
}

static int outside(void)
{
    Ctx c = {{16384,0,0}, {0,0,16384}, {0,16384,0},
             30000, 409, 97656, 9375, 65536, 65536, 7901721, sun};
    draw(&c);
    if (nbg) {
        fprintf(stderr, "terrain wholly beyond the horizon was retained: %d polygons\n", nbg);
        return 1;
    }
    return 0;
}

static int interior(void)
{
    /* Hand-derived flat-ground projection of one 16-cell map rectangle.
       It is wholly inside the horizon and view. */
    const s16 expected[] = {1784,1416, 2056,1416, 2056,1144, 1784,1144};
    Ctx c = {{16384,0,0}, {0,0,16384}, {0,16384,0},
             131072, 0, 87890625, 281250, 106496, 57344, 150994944, sun};
    draw_map(&c, 2);
    int found = 0;
    for (int i = 0; i < nbg; i++) {
        const Poly *p = polygon(i);
        if (p->color != 15) continue;
        found++;
        if (p->n != 4 || memcmp(p->xy, expected, sizeof(expected))) {
            fprintf(stderr, "interior map rectangle changed its exact projection\n");
            return 1;
        }
    }
    if (found != 1) {
        fprintf(stderr, "interior map rectangle missing or duplicated: %d\n", found);
        return 1;
    }
    return 0;
}

static int budget(int alt_count)
{
    /* Up to sixteen footprints (eight surround tiles and eight cells of the
       map rectangle), each bounded by 24 horizon edges and four footprint
       edges. View clipping can add at most five vertices to a triangle or
       quad. Check practical geometry and scratch bounds across the views. */
    const int positions[] = {0, 32768, 65536, 98304, 131071};
    const int alts[] = {10000, 14000, 22000, 60000};
    const int radii[] = {3350, 2999, 3504, 5712};
    const int curvature[] = {409, 705, 819, 819};
    const V3 basis[3][3] = {
        {{16384,0,0}, {0,0,16384}, {0,16384,0}},
        {{0,-2845,-16135}, {0,-16135,2845}, {16384,0,0}},
        {{0,5604,15396}, {0,-15396,5604}, {-16384,0,0}}
    };
    int cases = 0, total = 0, peak = 0, bytes = 0;
    for (int a = 0; a < alt_count; a++)
        for (int x = 0; x < 5; x++)
            for (int z = 0; z < 5; z++)
                for (int view = 0; view < 3; view++) {
                    int r = radii[a], alt = alts[a], t = alt >> 5;
                    Ctx c = {basis[view][0], basis[view][1], basis[view][2],
                             alt, curvature[a], r * r, r * 30,
                             positions[x], positions[z], 9 * t * t, sun};
                    draw(&c);
                    int used = (int)(pool_at - __pool_a);
                    if (nbg > 252 || used > 10000) {
                        fprintf(stderr, "unbounded horizon work: %d polygons, %d pool bytes\n", nbg, used);
                        return 1;
                    }
                    for (int i = 0; i < nbg; i++)
                        if (polygon(i)->n > 9) {  /* unclipped interior quads can gain five corners too */
                            fprintf(stderr, "ground polygon exceeded its view-clipping vertex bound\n");
                            return 1;
                        }
                    if (nbg > peak) peak = nbg;
                    if (used > bytes) bytes = used;
                    total += nbg;
                    cases++;
                }
    printf("%d views: %.2f average polygons, %d peak, %d peak pool bytes\n",
           cases, (double)total / cases, peak, bytes);
    return 0;
}

static int rounding(void)
{
    /* A worst integer-trig case: every edge of the production horizon must
       remain at least 3142 units from the origin. Check squared point-to-line
       distance independently, so rounding cannot shorten visible ground. */
    Ctx c = {{16384,0,0}, {0,0,16384}, {0,16384,0},
             10000, 409, 3142 * 3142, 94260, 65536, 65536, 876096, sun};
    draw(&c);
    const Horizon *h = ((const Lat *)__pool_a)->h;
    Ground2 points[24];
    for (int i = 0; i < 24; i++) {
        int a = i * (65536 / 24);
        points[i] = (Ground2){h->radius * fcos(a) >> 14, h->radius * fsin(a) >> 14};
    }
    for (int i = 0; i < 24; i++) {
        Ground2 a = points[i], b = points[(i + 1) % 24];
        long long cross = (long long)a.x * b.z - (long long)a.z * b.x;
        long long dx = b.x - a.x, dz = b.z - a.z;
        if (cross * cross < (long long)c.qmax * (dx * dx + dz * dz)) {
            fprintf(stderr, "integer rounding pulled horizon edge %d inside visible ground\n", i);
            return 1;
        }
    }
    return 0;
}

static int exact_cuts(void)
{
    /* Crossing endpoints, zero distances, normalization boundaries and large
       signed distances. Division is the independent old quotient reference;
       only the production cut is counted for the costly generic call. */
    const s32 distances[][2] = {
        {0,-1}, {1,0}, {1,-1}, {-1,1}, {1,-262143}, {-262143,1},
        {262143,-262143}, {262144,-262143}, {-262144,262143},
        {1073741823,-1073741825}, {-2147483647,2147483647}
    };
    const Ground2 a = {-16384,32767}, b = {16383,-32768};
    generic_divisions = 0;
    for (unsigned i = 0; i < sizeof(distances) / sizeof(distances[0]); i++) {
        s32 da = distances[i][0], db = distances[i][1];
        Ground2 actual = ground_cut(a, b, da, db);
        while (da > 262143 || da < -262143 || db > 262143 || db < -262143)
            da >>= 1, db >>= 1;
        s32 na = da < 0 ? -da : da, nb = db < 0 ? -db : db;
        s32 t = (s32)((int64_t)na * 4096 / (na + nb));
        Ground2 expected = {a.x + (((b.x - a.x) * t) >> 12),
                            a.z + (((b.z - a.z) * t) >> 12)};
        if (actual.x != expected.x || actual.z != expected.z) {
            fprintf(stderr, "horizon intersection %u changed its exact integer position\n", i);
            return 1;
        }
    }
    if (generic_divisions) {
        fprintf(stderr, "horizon intersections still used %u generic divisions\n", generic_divisions);
        return 1;
    }
    return 0;
}

static int consecutive_footprints(void)
{
    const Ctx c = {{16384,0,0}, {0,0,16384}, {0,16384,0},
                   100000, 819, 11356900, 100500, 65536, 65536, 87890625, sun};
    Horizon h = {.radius = 3400};
    const Ground2 outside[4] = {{4500,2100}, {4600,2100}, {4600,2700}, {4500,2700}};
    const Ground2 west[4] = {{-4500,-2100}, {1250,-2100}, {1250,2700}, {-4500,2700}};
    const Ground2 east[4] = {{-1250,-2550}, {4600,-2550}, {4600,2000}, {-1250,2000}};
    pool_at = __pool_a;
    npoly = nbg = 0;
    focal = 136;
    trig_lookups = 0;
    horizon_quad(&c, &h, outside, 0x105, 0);
    if (trig_lookups || nbg) {
        fprintf(stderr, "a rejected footprint used horizon geometry\n");
        return 1;
    }
    horizon_quad(&c, &h, west, 0x10a, 0);
    horizon_quad(&c, &h, east, 0x10f, 0);
    capture_geometry();
    /* Ordered output of both visible footprints from the uncached renderer. */
    if (geometry_hash != UINT64_C(0xf7031e2d566a900a)) {
        fprintf(stderr, "consecutive horizon footprint geometry: %016llx (%d polygons, %u trig lookups)\n",
                (unsigned long long)geometry_hash, nbg, trig_lookups);
        return 1;
    }
    if (trig_lookups != 48) {
        fprintf(stderr, "shared horizon needed %u trig lookups instead of 48\n", trig_lookups);
        return 1;
    }
    return 0;
}

static int exact_geometry(void)
{
    if (budget(2)) return 1;
    /* Ordered colours, vertex counts and all projected coordinates below
       the threshold for subdividing map rectangles. */
    if (geometry_hash != UINT64_C(0xa0f2046d7775c59b)) {
        fprintf(stderr, "150-view low-altitude horizon geometry changed: %016llx\n",
                (unsigned long long)geometry_hash);
        return 1;
    }
    return 0;
}

static int cached_clipping(void)
{
    pool_at = __pool_a;
    npoly = nbg = 0;
    focal = FOCAL_NORMAL;
    s16 (*projected)[2] = r_ground_projection_cache();
#ifdef PS1
    if (projected || pool_at != __pool_a) {
        fprintf(stderr, "native PS1 must keep using ordinary ground polygons\n");
        return 1;
    }
#else
    if (!projected || pool_at - __pool_a != 324) {
        fprintf(stderr, "ground cache must reserve 324 scratch bytes\n");
        return 1;
    }
    /* Clip the left and top sides, leaving one original corner and three
       intersections. Submit its warmed corner under a different quad index. */
    const V3 v[4] = {{-1600,-320,1024}, {300,-320,1024},
                     {300,1000,1024}, {-1600,1000,1024}};
    for (int first = 0; first < 4; first++) {
        V3 rotated[4];
        s16 *slots[4];
        for (int i = 0; i < 4; i++) {
            int j = (i + first) % 4;
            rotated[i] = v[j];
            slots[i] = projected[j];
        }
        int start = nbg;
        r_poly(rotated, 4, 0x10f, 0, 1);
        r_bg_cached_quad(rotated, slots, 0x10f);
        if (nbg != start + 2) {
            fprintf(stderr, "camera clipping lost or duplicated a cached quad\n");
            return 1;
        }
        const Poly *ordinary = polygon(start), *cached = polygon(start + 1);
        if (ordinary->n != 4 || cached->n != ordinary->n ||
            cached->color != ordinary->color ||
            memcmp(cached->xy, ordinary->xy, 2 * ordinary->n * sizeof(s16))) {
            fprintf(stderr, "cached quad changed the ordered camera intersections (rotation %d)\n", first);
            return 1;
        }
        if (projected[0][0] >= 0 || projected[2][0] >= 0 || projected[3][0] >= 0 ||
            projected[1][0] != 2557 || projected[1][1] != 1960) {
            fprintf(stderr, "only the original surviving corner should enter the projection cache\n");
            return 1;
        }
    }
#endif
    return 0;
}

static int scratch_fallback(void)
{
    const Ctx c = {{16384,0,0}, {0,0,16384}, {0,16384,0},
                   35000, 819, 14000000, 115000, 49536, 65536, 10000000, sun};
    uint64_t empty = geometry_hash;
    draw_map(&c, 1);
    int polygons = nbg, full_used = pool_at - __pool_a;
    uint64_t full = geometry_hash;

    /* Leave the lattice and horizon's 1 KiB scratch reserve, but no
       room for the cache as well. All this view's polygons still fit. */
    struct { Lat l; Horizon h; } scratch;
    u8 *start = __pool_a_end - ((sizeof scratch + 3) & ~3u) - 1024;
    pool_at = start;
    nbg = npoly = 0;
    geometry_hash = empty;
    patch(&c);
    capture_geometry();
    int expected_saved = 324;
#ifdef PS1
    expected_saved = 0;
#endif
    if (!polygons || nbg != polygons || geometry_hash != full ||
        full_used - (pool_at - start) != expected_saved) {
        fprintf(stderr, "ground scratch fallback changed polygon order, color or projection\n");
        return 1;
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "surround")) return edge_surround();
    if (!strcmp(argv[1], "merged_seam")) return merged_seam();
    if (!strcmp(argv[1], "horizon_transition")) return horizon_transition();
    if (!strcmp(argv[1], "shared_horizon_cut")) return shared_horizon_cut();
    if (!strcmp(argv[1], "map")) return edge_map();
    if (!strcmp(argv[1], "map_far")) return edge_map_far();
    if (!strcmp(argv[1], "enclosing")) return enclosing();
    if (!strcmp(argv[1], "outside")) return outside();
    if (!strcmp(argv[1], "interior")) return interior();
    if (!strcmp(argv[1], "budget")) return budget(4);
    if (!strcmp(argv[1], "rounding")) return rounding();
    if (!strcmp(argv[1], "exact_cuts")) return exact_cuts();
    if (!strcmp(argv[1], "consecutive_footprints")) return consecutive_footprints();
    if (!strcmp(argv[1], "exact_geometry")) return exact_geometry();
    if (!strcmp(argv[1], "cached_clipping")) return cached_clipping();
    if (!strcmp(argv[1], "scratch_fallback")) return scratch_fallback();
    return 2;
}
'''


class PlanetHorizonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = os.environ.get("HOSTCC", "cc")
        if not shutil.which(compiler):
            raise unittest.SkipTest("requires a host C compiler")
        cls.directory = tempfile.TemporaryDirectory(prefix="stuntfox-planet-horizon-")
        cls.addClassCleanup(cls.directory.cleanup)
        work = Path(cls.directory.name)
        program = work / "planet_horizon.c"
        reciprocal = ",".join(str(0x80000000 // (2048 + i)) + "u" for i in range(2048))
        sine = ",".join(str(round(16384 * math.sin(2 * math.pi * i / 4096))) for i in range(4096))
        program.write_text(HARNESS.replace("RTAB", reciprocal).replace("SINTAB", sine))
        cls.binaries = {}
        for name, defines in (("gba_reciprocal", []), ("ps1_division", ["-DPS1"])):
            binary = work / ("planet_horizon_" + name)
            build = subprocess.run([
                compiler, "-std=gnu11", "-O2", "-ffunction-sections", "-fdata-sections",
                "-Wno-attributes", "-Wno-pointer-to-int-cast", "-Wno-int-to-pointer-cast",
                *defines, "-I", str(SRC), str(program), "-Wl,--gc-sections",
                "-Wl,--defsym=__pool_a_end=__pool_a+65536", "-o", str(binary),
            ], capture_output=True, text=True)
            if build.returncode:
                raise AssertionError(build.stdout + build.stderr)
            cls.binaries[name] = binary

    def run_case(self, name):
        for platform, binary in self.binaries.items():
            with self.subTest(platform=platform):
                result = subprocess.run([str(binary), name], capture_output=True,
                                        text=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_surround_edge_is_visible_with_all_corners_outside(self):
        self.run_case("surround")

    def test_curved_merged_rectangles_cover_their_shared_border(self):
        self.run_case("merged_seam")

    def test_horizon_clipped_child_shares_its_edge_with_an_unclipped_child(self):
        self.run_case("horizon_transition")

    def test_horizon_clipped_neighbors_share_their_projected_intersection(self):
        self.run_case("shared_horizon_cut")

    def test_merged_map_edge_is_visible_with_all_corners_outside(self):
        self.run_case("map")

    def test_merged_map_edge_survives_a_distant_corner_average(self):
        self.run_case("map_far")

    def test_enclosing_tile_keeps_bounded_interior_geometry(self):
        self.run_case("enclosing")

    def test_wholly_outside_terrain_remains_rejected(self):
        self.run_case("outside")

    def test_interior_map_rectangle_keeps_exact_projection(self):
        self.run_case("interior")

    def test_horizon_work_and_scratch_stay_bounded_across_views(self):
        self.run_case("budget")

    def test_integer_rounding_does_not_shorten_the_horizon(self):
        self.run_case("rounding")

    def test_horizon_cuts_keep_exact_points_without_generic_division(self):
        self.run_case("exact_cuts")

    def test_consecutive_footprints_keep_exact_geometry_and_reuse_the_horizon(self):
        self.run_case("consecutive_footprints")

    def test_all_low_altitude_views_keep_exact_ordered_geometry(self):
        self.run_case("exact_geometry")

    def test_cached_quad_reuses_only_original_vertices_after_camera_clipping(self):
        self.run_case("cached_clipping")

    def test_ground_scratch_fallback_preserves_ordered_output(self):
        self.run_case("scratch_fallback")


if __name__ == "__main__":
    unittest.main()
