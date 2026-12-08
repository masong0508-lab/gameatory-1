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
u8 __pool_a[10428];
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
const u8 pl_ring[11][6] = {[0]={31,32,33,34,35,36}, [1]={31,32,33,34,35,36}};
const u8 pl_cld[11][24] = {{0}};
const s16 pl_sun[11][3] = {{0,0,1}, {0,0,1}};
u8 opt_planet = 1, sp_map;
static const s16 sun[3] = {0, 0, 1};
/* The patch's scratch record: 692 bytes on target and 704 on 64-bit hosts as first delivered. The GBA's also carries
   the marks of the tiles it leaves out (planet.c: sixteen rows, the disc's colour and the switch): 36 bytes more on
   target, 32 on a 64-bit host. Independent constants, for the pool oracles below. */
#ifdef PS1
#define PATCH_BYTES (sizeof(void *) == 4 ? 692 : 704)
#else
#define PATCH_BYTES (sizeof(void *) == 4 ? 728 : 736)
#endif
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
    const Horizon *h = &((const Lat *)__pool_a)->h;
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
    Lat l = {.c = &c, .h.radius = 3400};
    const Ground2 outside[4] = {{4500,2100}, {4600,2100}, {4600,2700}, {4500,2700}};
    const Ground2 west[4] = {{-4500,-2100}, {1250,-2100}, {1250,2700}, {-4500,2700}};
    const Ground2 east[4] = {{-1250,-2550}, {4600,-2550}, {4600,2000}, {-1250,2000}};
    pool_at = __pool_a;
    npoly = nbg = 0;
    focal = 136;
    trig_lookups = 0;
    horizon_quad(&l, outside, 0x105, 0);
    if (trig_lookups || nbg) {
        fprintf(stderr, "a rejected footprint used horizon geometry\n");
        return 1;
    }
    horizon_quad(&l, west, 0x10a, 0);
    horizon_quad(&l, east, 0x10f, 0);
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
    /* Ordered colours, vertex counts and all projected coordinates of the
       low views, the map rectangles near us subdivided at every height
       (8-cell blocks: diving past PL_CITY_OFF the ground no longer changes
       from 8-cell to 16-cell blocks in one picture). */
    if (geometry_hash != UINT64_C(0xa13e0148d2cd41af)) {
        fprintf(stderr, "150-view low-altitude horizon geometry changed: %016llx\n",
                (unsigned long long)geometry_hash);
        return 1;
    }
    return 0;
}

static int foreground_pool_capacity(void)
{
    const Ctx c = {{16384,0,0}, {0,0,16384}, {0,16384,0},
                   35000, 819, 14000000, 115000, 49536, 65536, 10000000, sun};
    /* Match the capacity left by a valid GBA pool floor. This view uses
       little enough background space that a 324-byte reservation fits. */
    const int capacity = 2764;
    pool_at = __pool_a_end - capacity;
    nbg = npoly = 0;
    focal = FOCAL_NORMAL;
    map_now = 1;
    patch(&c);
    int remaining = capacity - (int)PATCH_BYTES;
    for (int i = 0; i < nbg; i++)
        remaining -= 4 + 4 * polygon(i)->n;
    const int quad_bytes = 20;
    if (!nbg || remaining < 324 + 1024 || remaining / quad_bytes >= 140) {
        fprintf(stderr, "invalid tight pool fixture: %d backgrounds, %d bytes left\n", nbg, remaining);
        return 1;
    }

    /* The ship and other foreground geometry are submitted after the
       planet. Fill the remainder with visible ordinary 20-byte quads. */
    const V3 quad[4] = {{-30,-40,512}, {30,-40,512},
                        {30,40,512}, {-30,40,512}};
    int backgrounds = nbg;
    for (int i = 0; i < 140; i++)
        r_poly(quad, 4, 10, 512, 0);
    int admitted = npoly - backgrounds, expected = remaining / quad_bytes;
    if (nbg != backgrounds || admitted != expected) {
        fprintf(stderr, "planet left room for %d foreground quads, expected %d\n", admitted, expected);
        return 1;
    }
    return 0;
}

static int frame_pool_capacity(int high)
{
    /* Valid initial free sizes in the production pool differ by 64 bytes per
       modified-cell slot. The patch consumes PATCH_BYTES (above): independent
       constants for the oracle. */
    const int patch_bytes = PATCH_BYTES;
    const int altitude = high ? 35000 : 14000;
    const u16 cols[7] = {1,2,3,4,5,6,7};
    const s32 bounds[6] = {12000,8000,4000,0,-4000,-8000};
    const V3 quad[4] = {{-30,-40,512}, {30,-40,512}, {30,40,512}, {-30,40,512}};
    cam.pos = (V3){73728,altitude,73728};
    cam.m.r = (V3){16384,0,0};
    cam.m.f = (V3){0,-16384,0};
    cam.m.u = (V3){0,0,16384};
    pl_set(high ? 1 : 0);
    for (int capacity = 1676; capacity <= 3276; capacity += 64) {
        pool_at = __pool_a_end - capacity;
        nbg = npoly = 0;
        focal = FOCAL_NORMAL;
        if (!pl_begin(altitude)) return 1;
        pl_draw(cols, bounds);
        geometry_hash = UINT64_C(1469598103934665603);
        capture_geometry();

        /* First the 68-byte frame and 20-byte disc. The original allocator
           admits the patch at equality with its 1024-byte reserve. Above
           that boundary the low view emits a 157x157 terrain quad. The
           corrected high mesh emits twelve quads in its own order. */
        int remaining = capacity - 68 - 20;
        int admits_patch = remaining >= patch_bytes + 1024;
        uint64_t expected = UINT64_C(0x44ba22c64f98d3e5);
        if (admits_patch) {
            remaining -= patch_bytes + (high ? 12 : 1) * 20;
            expected = high ? UINT64_C(0x3d476b89d5e17599) : UINT64_C(0x0f0426b1d56aeafc);
        }
        if (geometry_hash != expected || __pool_a_end - pool_at != remaining) {
            fprintf(stderr, "alt %d, capacity %d: background digest %016llx, bytes left %ld (expected %016llx, %d)\n",
                    altitude, capacity, (unsigned long long)geometry_hash, (long)(__pool_a_end - pool_at),
                    (unsigned long long)expected, remaining);
            return 1;
        }
        int backgrounds = nbg;
        for (int i = 0; i < 160; i++)
            r_poly(quad, 4, 10, 512, 0);
        if (nbg != backgrounds || npoly - backgrounds != remaining / 20) {
            fprintf(stderr, "alt %d, capacity %d: admitted %d foreground quads, expected %d\n",
                    altitude, capacity, npoly - backgrounds, remaining / 20);
            return 1;
        }
    }
    return 0;
}

static int projection_coordinates(void)
{
    const int fallback[] = {-1024, -16, -1, 256, 300, 512, 1024};
    const int depths[] = {NEAR-1, NEAR, NEAR+1, 32, 2047, 2048, 2049,
                          4095, 4096, 4097, 32767, 65535, 70001, 262145,
                          1048575, 1048576};
    for (unsigned lens = 0; lens < 256 + sizeof fallback / sizeof *fallback; lens++) {
        r_set_focal(lens < 256 ? (int)lens : fallback[lens - 256]);
        pool_at = __pool_a;
        nbg = npoly = 0;
        for (unsigned i = 0; i < sizeof depths / sizeof *depths; i++) {
            int z = depths[i], x = z / 16 + 1, y = z / 32 + 1;
            const V3 inside[4] = {{-x,-y,z}, {x,-y,z}, {x,y,z}, {-x,y,z}};
            r_poly(inside, 4, 5, 0, 1);

            /* Include both signs, clamped viewport coordinates and
               intersections produced by ordinary camera clipping. */
            int wide = z < 4096 ? z : 4096;
            const V3 outside[4] = {{-wide,-wide,z}, {wide,-wide,z},
                                   {wide,wide,z}, {-wide,wide,z}};
            r_poly(outside, 4, 10, 0, 1);
        }
        const V3 across_near[4] = {{-2,-1,NEAR-1}, {2,-1,NEAR-1},
                                   {3,2,NEAR+12}, {-3,2,NEAR+12}};
        r_poly(across_near, 4, 15, 0, 1);
        capture_geometry();
    }
    /* Baseline ordinary renderer's exact ordered output for this corpus. */
    if (geometry_hash != UINT64_C(0xadb3b6fd613b2a3d)) {
        fprintf(stderr, "ordinary projection changed: %016llx\n",
                (unsigned long long)geometry_hash);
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
    if (!strcmp(argv[1], "foreground_pool_capacity")) return foreground_pool_capacity();
    if (!strcmp(argv[1], "low_pool_capacity")) return frame_pool_capacity(0);
    if (!strcmp(argv[1], "high_pool_capacity")) return frame_pool_capacity(1);
    if (!strcmp(argv[1], "projection_coordinates")) return projection_coordinates();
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
                "-Wl,--defsym=__pool_a_end=__pool_a+10428", "-o", str(binary),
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

    def test_planet_preserves_foreground_capacity_under_pool_pressure(self):
        self.run_case("foreground_pool_capacity")

    def test_low_ground_and_foreground_match_delivered_pool_boundaries(self):
        self.run_case("low_pool_capacity")

    def test_corrected_high_mesh_preserves_foreground_at_delivered_pool_boundaries(self):
        self.run_case("high_pool_capacity")

    def test_ordinary_projection_keeps_exact_coordinates_across_lenses_and_depths(self):
        self.run_case("projection_coordinates")


if __name__ == "__main__":
    unittest.main()
