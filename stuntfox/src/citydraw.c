/* Drawing the city: buildings, ground patches, ramps and loops near the camera, and one
   flat patch per distant sector. */
#include "world.h"
#include "render.h"
#include "palette.h"
#include "loops.h"
#include "tree_lod.h"
#ifndef MERGE
#define pl_cover 0
#define pl_on 0
#define PL_CITY_OFF 1
#endif
#ifdef MERGE
#include "tex.h"
#include "planet.h"
#include "settings.h"
extern const u8 pl_island[NWORLD];               /* fixed per-map distant ground haze, mkplanet.py */
static TexFloor ground = {65536, 65536, 0};      /* (the tiles: this map's, world_draw) */
/* Payback's own colour for a tile seen from afar (light 0..3), as a raw palette index */
static int tile_color(int id, int l, int fallback)
{
    if ((unsigned)id >= TEX_IDS)
        return fallback;
    int c = pb_avg[id];
    return 0x100 | (l < 3 ? pb_shade[l][c] : c);
}
#endif

/* which buildings, lots and ramps were already drawn this frame (one bit each; the split
   fits every one of Payback's maps, see tools/mkworld.py) */
#define SEEN_LOT 3072
#define SEEN_RAMP (3072 + 1536)
#define SEEN_LINE (3072 + 1536 + 1024)
#define SEEN_TREE (3072 + 1536 + 1024 + 256)
static u32 seen[(3072 + 1536 + 1024 + 256 + 2304) / 32] SCRATCH;
static inline int first_visit(int i)
{
    u32 *w = &seen[i >> 5], b = 1u << (i & 31);
    if (*w & b)
        return 0;
    *w |= b;
    return 1;
}

#ifdef MERGE
#define VIEW_CELLS 16              /* inside Payback, its game shares the frame time ... */
#define STREET_CELLS 10            /* ... and in the streets the nearest walls hide the rest */
#else
#define VIEW_CELLS 18
#endif
#define FAR_CELLS 72
#ifdef SPD_AB
extern u32 spd_off;                /* (render.c: an A/B build's bits that turn changes off, to check them by) */
extern u32 spd_off2;
#define PATCH_CUT (!(spd_off2 & 1024))   /* (under the planet's patch the reach goes by building, world_draw) */
#else
#define PATCH_CUT 1
#endif
#ifdef MERGE
/* On the ground the city goes by sector (a whole 8-cell sector once its middle is within the reach less 4096), and with
   GAME SETTINGS' Draw distance on Far or Max the tall buildings and ramps of the sectors not drawn come in too, within
   SIZE_FAR / 256 of their size (world_size, size_out): driving down a street, a tall block no longer comes into the
   picture all at once two to five cells ahead, but it costs about a tenth more, so Normal and Near go by sector alone.
   (The rules by building all round, world_even, and with what is near, world_near, are kept for checks: each building
   at its own distance still had tall blocks come in late and large, and the near ring hardly helped) */
#define SIZE_FAR 1280
#define SIZE_DEFAULT (draw_k > 256 ? SIZE_FAR : 0)
#ifdef SPD_AB
/* (checks only: spd_off2 bits 22 to 25 pick a row: {EVEN_PAST, or 0x7fff for by sector; NEAR_REACH; SIZE_REACH, 0 as
   released, -32768 none, below 0 by height alone}; row 0: as released, row 9: none at any draw distance) */
static const s16 reach_ab[16][3] = {{0x7fff, 0, 0},     {0x7fff, 0, 768},     {0x7fff, 0, 1280},    {0x7fff, 0, -768},
                                    {0x7fff, 0, -1280}, {0x7fff, 0, -2048},   {0x7fff, 0, -3072},   {4096, 0, 0},
                                    {0x7fff, 3072, 0},  {0x7fff, 0, -32768},  {0x7fff, 0, 1024},    {0x7fff, 0, 1536},
                                    {0x7fff, 0, 0},     {0x7fff, 0, 0},       {0x7fff, 0, 0},       {0x7fff, 0, 0}};
#define REACH_ROW reach_ab[(spd_off2 >> 22) & 15]
#define EVEN_REACH (REACH_ROW[0] != 0x7fff)
#define EVEN_PAST ((s32)REACH_ROW[0])
#define NEAR_REACH ((s32)REACH_ROW[1])
#define SIZE_REACH (REACH_ROW[2] == -32768 ? 0 : REACH_ROW[2] ? (s32)REACH_ROW[2] : SIZE_DEFAULT)
#else
#define EVEN_REACH 0
#define EVEN_PAST 0
#define NEAR_REACH 0
#define SIZE_REACH SIZE_DEFAULT
#endif
#else
#define EVEN_REACH 0
#define EVEN_PAST 0
#define NEAR_REACH 0
#define SIZE_REACH 0
#endif
#if defined(MERGE) && defined(__arm__) && !defined(PS1)
/* The GBA game's speed-ups below (CITY_SPEED): each was checked there for the same picture and for what it saves.
   The standalone game, which has this whole file in fast RAM and no room to spare there, and the PS1 keep the
   plain code. */
#define CITY_SPEED
#ifdef SPD_AB
#define CITY_FAST(bit) (!(spd_off & (bit)))        /* (a speed-up, on unless its bit is set) */
#else
#define CITY_FAST(bit) 1
#endif
#endif
u16 draw_k = 256;                  /* GAME SETTINGS: the reach, 256 = as above */
u8 view_cut, far_fs = FAR_CELLS / 8;   /* GAME SETTINGS' speed: the reach goes by building, not by 8-cell sector; far patches' sectors */

/* is the rectangle of cells (the first four bytes of a box, lot or ramp) wholly past the reach? */
static int item_out(const u8 *r, s32 reach)
{
    s32 cx = (r[0] + r[2]) * (CELL / 2) - cam.pos.x, cz = (r[1] + r[3]) * (CELL / 2) - cam.pos.z;
    s32 half = ((r[2] - r[0] > r[3] - r[1] ? r[2] - r[0] : r[3] - r[1]) * CELL) >> 1;
    cx = cx < 0 ? -cx : cx, cz = cz < 0 ? -cz : cz;
    return (cx > cz ? cx : cz) - half > reach;
}

#ifdef MERGE
/* In a sector not drawn: is a building or a ramp (r: its cells x0, z0, x1, z1), s high, past both the reach near (each
   way) and its own reach by size, f / 256 of the larger of s and half its length (no further than cap)? A tall block, a
   long bridge, a deck high over a street or a high bank then comes into the picture where it is still small in it, not
   when its sector does (s 0 or less: no higher than the street, nothing to see from afar) */
static int size_out(const u8 *r, s32 s, s32 near, s32 f, s32 cap)
{
    s32 cx = (r[0] + r[2]) * (CELL / 2) - cam.pos.x, cz = (r[1] + r[3]) * (CELL / 2) - cam.pos.z;
    s32 len = (r[2] - r[0] > r[3] - r[1] ? r[2] - r[0] : r[3] - r[1]) * CELL;
    cx = cx < 0 ? -cx : cx, cz = cz < 0 ? -cz : cz;
    s32 d = (cx > cz ? cx : cz) - (len >> 1);
    if (d <= near)
        return 0;
    if (s <= 0)
        return 1;
    if (f < 0)
        f = -f;                                 /* (checks only: by its height alone) */
    else if (s < len >> 1)
        s = len >> 1;
    s32 lim = s * f >> 8;
    return d > (lim < cap ? lim : cap);
}
#endif

/* is a tree past the reach (each way)? */
static int tree_out(const Tree *t, s32 reach)
{
    s32 dx = t->x * 4 - cam.pos.x, dz = t->z * 4 - cam.pos.z;
    dx = dx < 0 ? -dx : dx, dz = dz < 0 ? -dz : dz;
    return (dx > dz ? dx : dz) > reach;
}

/* camera-space images of the world axes, scaled by 1/16384 per unit */
static V3 ax, ay, az;

static inline V3 cadd(V3 p, s32 dx, s32 dy, s32 dz)
{
    return v3(p.x + ((ax.x * dx + ay.x * dy + az.x * dz) >> 14),
              p.y + ((ax.y * dx + ay.y * dy + az.y * dz) >> 14),
              p.z + ((ax.z * dx + ay.z * dy + az.z * dz) >> 14));
}

/* is a sphere (camera space centre c, radius r) at least partly in view? */
static inline int in_view(V3 c, s32 r)
{
    return !(c.z < -r || FOCAL * c.x - 121 * c.z > r * FRX || -FOCAL * c.x - 121 * c.z > r * FRX ||
             FOCAL * c.y - 81 * c.z > r * FRY || -FOCAL * c.y - 81 * c.z > r * FRY);
}

#ifdef CITY_SPEED
/* A building's, lot's or ramp's corner (x, y, z) in camera space (r_cam's sums) and its middle (cadd(p, hx, hy, hz)),
   one camera axis at a time, with in_view's tests of the middle (radius r) as soon as each can be made: 0 when it is
   out of view. Most of what a frame looks at is: behind the camera after 6 of the 18 products, off to a side after
   12, and without the call. (zmin: ahead of in_view's own test, a ramp's "middle no further behind than this") */
static inline __attribute__((always_inline)) int corner_view(s32 x, s32 y, s32 z, s32 hx, s32 hy, s32 hz, s32 r, s32 zmin, V3 *p, V3 *c)
{
    s32 dx = x - cam.pos.x, dy = y - cam.pos.y, dz = z - cam.pos.z;
    s32 pz = (cam.m.f.x * dx + cam.m.f.y * dy + cam.m.f.z * dz) >> 14;
    s32 cz = pz + ((cam.m.f.x * hx + cam.m.f.y * hy + cam.m.f.z * hz) >> 14);
    if (cz < zmin || cz < -r)
        return 0;
    s32 px = (cam.m.r.x * dx + cam.m.r.y * dy + cam.m.r.z * dz) >> 14;
    s32 cx = px + ((cam.m.r.x * hx + cam.m.r.y * hy + cam.m.r.z * hz) >> 14);
    if (FOCAL * cx - 121 * cz > r * FRX || -FOCAL * cx - 121 * cz > r * FRX)
        return 0;
    s32 py = (cam.m.u.x * dx + cam.m.u.y * dy + cam.m.u.z * dz) >> 14;
    s32 cy = py + ((cam.m.u.x * hx + cam.m.u.y * hy + cam.m.u.z * hz) >> 14);
    if (FOCAL * cy - 81 * cz > r * FRY || -FOCAL * cy - 81 * cz > r * FRY)
        return 0;
    *p = v3(px, py, pz);
    *c = v3(cx, cy, cz);
    return 1;
}
#endif

static void quad(V3 a, V3 b, V3 c, V3 d, int color, int bg)
{
    V3 q[4] = {a, b, c, d};
    r_poly(q, 4, color, -1, bg);
}

/* ---- building fronts: a row of windows on every storey, shop windows on the ground ---- */
#define STOREY 384
#ifdef MERGE
#define WINDOWS_FAR 4600           /* rows of windows on walls nearer than this */
#define PANES_FAR 2200             /* ... split into panes nearer than this */
#else
#define WINDOWS_FAR 7000
#define PANES_FAR 4000
#endif

/* camera-space point s units along a wall from a (dir: the world axis it runs along) and h up */
static inline V3 wpt(V3 a, V3 dir, s32 s, s32 h)
{
    return v3(a.x + ((dir.x * s + ay.x * h) >> 14), a.y + ((dir.y * s + ay.y * h) >> 14),
              a.z + ((dir.z * s + ay.z * h) >> 14));
}

static void wquad(V3 a, V3 b, V3 c, V3 d, int color, s32 key)
{
    V3 q[4] = {a, b, c, d};
    r_poly(q, 4, color, key, 0);
}

/* a side's corners for side() and wall(): with LOOK_CORNERS the building's own four (c: its bottom corner a, the
   other bottom corner, then the two over them); without, its bottom corner a alone, the others worked out from it
   in wall(), as before (every line as it was: the PS1's and the host's builds and the standalone game, which keeps
   this file in fast RAM with its stack's room counted in bytes, are the code they were). An A/B build with the
   corners' bit set passes the first corner alone too: the bit then times this change against the code as it was. */
#if defined(LOOK_CORNERS) && defined(SPD_AB)
#define SIDE_C(a, b, at, bt) (spd_off & 0x20000 ? &a : (V3[4]){a, b, at, bt})
#elif defined(LOOK_CORNERS)
#define SIDE_C(a, b, at, bt) (V3[4]){a, b, at, bt}
#else
#define SIDE_C(a, b, at, bt) a
#endif

/* One side of a building from its bottom corner a, len units along dir, h high. The wall and
   its windows share one depth key: within it the last submitted is drawn first, so the panes'
   pillars go in before the window rows and those before the wall. */
#ifdef LOOK_CORNERS
static void wall(const V3 *c, V3 dir, s32 len, s32 h, s32 cut, int m, int l, int f, const u16 *tiles)
#else
static void wall(V3 a, V3 dir, s32 len, s32 h, s32 cut, int m, int l, int f, const u16 *tiles)
#endif
{
#ifdef LOOK_CORNERS
    /* (the building's own corners, so that sides and roof meet in the same points) */
    V3 a = c[0], b, at, bt;
#ifdef SPD_AB
    if (spd_off & 0x20000)                      /* (SIDE_C has passed the first corner alone: the others as below) */
        b = wpt(a, dir, len, 0), at = wpt(a, dir, 0, h), bt = wpt(a, dir, len, h);
    else
#endif
        b = c[1], at = c[2], bt = c[3];
#else
    V3 b = wpt(a, dir, len, 0), at = wpt(a, dir, 0, h), bt = wpt(a, dir, len, h);
#endif
    s32 key = (a.z + b.z + at.z + bt.z) >> 2, near = a.z < b.z ? a.z : b.z;
    if (key < 0)
        key = 0;
    int wc = COLOR(m, l, f);
#ifdef MERGE
    if (tex_on && m != M_STUNT) {
        /* Payback's own wall tiles near by, their average colour further off */
        wc = tile_color(tiles[0] != 0xffff ? tiles[0] : tiles[1], l, wc);
        V3 q[4] = {cut ? wpt(a, dir, 0, cut) : a, cut ? wpt(a, dir, len, cut) : b, bt, at};   /* (the texture stays where it was: from the top) */
        s32 nz = near < at.z ? near : at.z;
        /* sorted by the middle of the part in view: a wall running past the camera has corners
           far behind it, and their average put it in front of everything beside it (the man,
           the Arwing's wing, a car) */
        key = cut ? r_key((V3[4]){a, b, bt, at}, 4) : -1;
        if (nz < tex_wall_far) {
            TexWall t;
            tex_wall_setup(&t, at, dir, v3(-ay.x, -ay.y, -ay.z));
            for (int i = 0; i < 4; i++)                /* (a chain-link mesh: flat, not a checkerboard) */
                t.tile[i] = tiles[i] < TEX_IDS && pb_mesh[tiles[i] >> 5] >> (tiles[i] & 31) & 1 ? 0 : tex_tile(tiles[i]);
            t.lut = l < 3 ? pb_shade[l] : 0;
#ifdef LOOK_WALL_END
            /* A wall with tiles is drawn in columns two pixels wide, each with the rows its outline
               has at the pair's middle (tex_wall): where a side of the wall runs between that middle
               and the centre of the pair's outer pixel, that pixel is inside the wall and not drawn.
               Next to another wall with tiles nothing shows (the pair is the other's), but a wall
               past tex_wall_far is flat and drawn pixel by pixel: down the corner between the two a
               column of sky one pixel wide showed, for a quarter of its rows. An end of this wall
               that far off (only there can the wall round the corner be flat) moves half a pixel
               outward on the screen, so its last pair is drawn when either pixel is inside. The
               tiles' places do not come from the outline. */
#ifdef SPD_AB
            if (!(spd_off & 1u << 28))
#endif
            if (a.z >= tex_wall_far || b.z >= tex_wall_far) {
                /* (the screen's x grows from a to b where b.x * a.z > a.x * b.z) */
                int e = b.z >= tex_wall_far, o = (b.x * a.z > a.x * b.z) == e ? 1 : -1;
                V3 *lo = &q[e], *hi = &q[e ? 2 : 3];
                lo->x += o * (lo->z >> 8), hi->x += o * (hi->z >> 8);   /* (z / 256: half a pixel, focal 136) */
            }
#endif
            r_poly_tex(q, 4, wc, key, 0, PT_WALL, &t);
        } else {
            r_poly(q, 4, wc, key, 0);
        }
        return;
    }
#else
    (void)tiles;
#endif
    if (h >= STOREY + 96 && near < WINDOWS_FAR && m != M_STUNT) {
        int floors = (h - 96) / STOREY;
        int glass = m == M_GLASS ? COLOR(M_STEEL, l, f) : COLOR(M_GLASS, l < 3 ? l + 1 : 3, f);
        int shop = m == M_GLASS ? COLOR(M_STEEL, 0, f) : COLOR(M_GLASS, 0, f);
        s32 top = (floors - 1) * STOREY + 300;
        if (near < PANES_FAR && near > 400) {     /* (right up against a wall they cost too much) */
            V3 lo = wpt(v3(0, 0, 0), dir, 0, 40), hi = wpt(v3(0, 0, 0), dir, 0, top);
            for (s32 s = 512; s < len - 128; s += 512) {
                V3 p = wpt(a, dir, s - 40, 0), q = wpt(a, dir, s + 40, 0);
                wquad(vadd(p, lo), vadd(q, lo), vadd(q, hi), vadd(p, hi), wc, key);
            }
        }
        V3 p = wpt(a, dir, 64, 0), q = wpt(a, dir, len - 64, 0);
        for (int k = 0; k < floors; k++) {
            V3 lo = wpt(v3(0, 0, 0), dir, 0, k ? k * STOREY + 120 : 40);
            V3 hi = wpt(v3(0, 0, 0), dir, 0, k * STOREY + 300);
            wquad(vadd(p, lo), vadd(q, lo), vadd(q, hi), vadd(p, hi), k ? glass : shop, key);
        }
    }
    wquad(a, b, bt, at, wc, key);
}

/* is the side of a deck (a box over open air) hidden in the ground beside it, up to its top? (x, z): the
   ground's edge there, just outside the side; within 4 of the top counts. A ramp up onto a deck meets its top
   at the edge, and 1 unit out a ramp as steep as 4 in 1 is 4 under it. (It went by the ground 8 units out,
   with nothing to spare: there the ramp up onto a bridge was under the bridge's top, so the bridge's side
   beside it was drawn, under the ramp's top, and tied with that in the painter's order: a dark band over the
   ramp in every other picture. On all 11 maps this leaves out 2 to 64 sides a map, each where a ramp meets
   the deck's top, and draws none that were not) */
#ifdef SPD_AB
#define EDGE_OUT(n) (spd_off2 & (1u << 27) ? (n) : 0)  /* (A/B: 8 out with nothing to spare, as before) */
#define RAMP_SLACK (spd_off2 & (1u << 27) ? 0 : 4)
#else
#define EDGE_OUT(n) 0
#define RAMP_SLACK 4
#endif
static inline int buried(s32 x, s32 z, s32 top)
{
    return world_ground(x, z) + RAMP_SLACK >= top;
}

/* how high a side of a building is hidden all along behind the cells beside it: n cells from
   cell (i, j) on, a step (si, sj) each, the lowest of them. (Real Park's plaza is many boxes
   6400 tall side by side: their sides toward you were textured, then covered by the plaza's top,
   a third of the frame; where the cells beside a side stand a little lower, only the part above
   them is drawn: the rest was painted, then covered by their tops) */
static s32 side_cover(int i, int j, int si, int sj, int n)
{
    if (i < 0 || j < 0 || i >= CITY || j >= CITY || i + si * (n - 1) >= CITY || j + sj * (n - 1) >= CITY)
        return -0x7fffffff;                 /* (off the map nothing hides a side) */
    s32 lo = 0x7fffffff;
    for (const Cell *c = &world.cell[i * CITY + j]; n--; c += si * CITY + sj) {
        s32 h = c->shape >= 2 && c->shape <= 5 ? c->lo : c->hi;
        if (h < lo) lo = h;
    }
    return lo;
}

/* a side from its bottom corner a (at y0), up to yt, its bottom raised to what hides it (cover;
   only a textured side: it is the polygon that shrinks, the texture stays put) */
#ifdef LOOK_CORNERS
static void side(const V3 *c, V3 dir, s32 len, s32 y0, s32 yt, s32 cover, int m, int l, int f, const u16 *tiles)
#else
static void side(V3 a, V3 dir, s32 len, s32 y0, s32 yt, s32 cover, int m, int l, int f, const u16 *tiles)
#endif
{
    if (cover >= yt)
        return;
    s32 cut = 0;
#ifdef MERGE
    if (cover > y0 && tex_on && m != M_STUNT)
        cut = cover - y0;
#endif
#ifdef LOOK_CORNERS
    wall(c, dir, len, yt - y0, cut, m, l, f, tiles);
#else
    wall(a, dir, len, yt - y0, cut, m, l, f, tiles);
#endif
}

static void draw_box(const Box *b)
{
    s32 x0 = b->x0 * CELL, z0 = b->z0 * CELL, w = (b->x1 - b->x0) * CELL, d = (b->z1 - b->z0) * CELL;
    s32 y0 = b->base * 64, h = b->h - y0;      /* (a deck: its underside y0 over open air) */
#ifndef LOOK_CORNERS
    V3 p = r_cam(v3(x0, y0, z0));
    V3 centre = cadd(p, w >> 1, h >> 1, d >> 1);
    if (!in_view(centre, ((w > d ? w : d) * 3 >> 2) + (h >> 1)))
        return;
#else
    V3 c000, c100, c001, c101, c010, c110, c011, c111, centre;
#ifdef SPD_AB
    if (spd_off & 0x20000) {
        /* (as without LOOK_CORNERS: the corners by adds from one r_cam) */
        V3 p = r_cam(v3(x0, y0, z0));
        centre = cadd(p, w >> 1, h >> 1, d >> 1);
        if (!in_view(centre, ((w > d ? w : d) * 3 >> 2) + (h >> 1)))
            return;
        c000 = p, c100 = cadd(p, w, 0, 0), c001 = cadd(p, 0, 0, d), c101 = cadd(p, w, 0, d);
        c010 = cadd(p, 0, h, 0), c110 = cadd(p, w, h, 0), c011 = cadd(p, 0, h, d), c111 = cadd(p, w, h, d);
    } else
#endif
    {
        /* Each corner exactly as r_cam gives that corner by itself: the sums of products are added
           up before their >> 14, not after. Buildings side by side, a roof and its walls then meet
           in the very same points (a corner made of rounded parts was up to a unit off its
           neighbour's). 18 products for the eight corners, where r_cam and seven cadds took 72; the
           building's far corner is under 131072 units from the camera (r_cam's own limit). */
        s32 ddx = x0 - cam.pos.x, ddy = y0 - cam.pos.y, ddz = z0 - cam.pos.z;
        V3 s0, sw, sh, sd;
#define SH14(v) v3((v).x >> 14, (v).y >> 14, (v).z >> 14)
#ifdef CITY_SPEED
        if (CITY_FAST(1u << 21)) {
            /* (the same sums, one camera axis at a time (ax, ay, az hold that axis in .x, .y or .z), with in_view's
               tests of the middle as soon as each can be made: most buildings a frame looks at are out of view,
               behind the camera after 6 of the 18 products, off to a side after 12) */
            const s32 rad = ((w > d ? w : d) * 3 >> 2) + (h >> 1);
#define AXIS(k) (s0.k = ax.k * ddx + ay.k * ddy + az.k * ddz, sw.k = ax.k * w, sh.k = ay.k * h, sd.k = az.k * d, \
                 centre.k = (s0.k + ((sw.k + sh.k + sd.k) >> 1)) >> 14)
            AXIS(z);
            if (centre.z < -rad)
                return;
            AXIS(x);
            if (FOCAL * centre.x - 121 * centre.z > rad * FRX || -FOCAL * centre.x - 121 * centre.z > rad * FRX)
                return;
            AXIS(y);
            if (FOCAL * centre.y - 81 * centre.z > rad * FRY || -FOCAL * centre.y - 81 * centre.z > rad * FRY)
                return;
#undef AXIS
        } else
#endif
        {
            s0 = v3(ax.x * ddx + ay.x * ddy + az.x * ddz, ax.y * ddx + ay.y * ddy + az.y * ddz,
                    ax.z * ddx + ay.z * ddy + az.z * ddz);
            sw = v3(ax.x * w, ax.y * w, ax.z * w), sh = v3(ay.x * h, ay.y * h, ay.z * h), sd = v3(az.x * d, az.y * d, az.z * d);
            centre = v3((s0.x + ((sw.x + sh.x + sd.x) >> 1)) >> 14, (s0.y + ((sw.y + sh.y + sd.y) >> 1)) >> 14,
                        (s0.z + ((sw.z + sh.z + sd.z) >> 1)) >> 14);
            if (!in_view(centre, ((w > d ? w : d) * 3 >> 2) + (h >> 1)))
                return;
        }
        V3 s1 = vadd(s0, sw), s2 = vadd(s0, sd), s3 = vadd(s1, sd);
        c000 = SH14(s0), c100 = SH14(s1), c001 = SH14(s2), c101 = SH14(s3);
        s0 = vadd(s0, sh), s1 = vadd(s1, sh), s2 = vadd(s2, sh), s3 = vadd(s3, sh);
        c010 = SH14(s0), c110 = SH14(s1), c011 = SH14(s2), c111 = SH14(s3);
#undef SH14
    }
#endif
    int f = fog_of(centre.z), m = b->mat & 15, hid = b->mat >> 4;   /* (hid: the sides against decks as high, mkworld.py) */
#ifndef LOOK_CORNERS
    V3 c000 = p, c100 = cadd(p, w, 0, 0), c001 = cadd(p, 0, 0, d);
    V3 c010 = cadd(p, 0, h, 0), c110 = cadd(p, w, h, 0), c011 = cadd(p, 0, h, d), c111 = cadd(p, w, h, d);
#endif
    s32 cx = cam.pos.x, cy = cam.pos.y, cz = cam.pos.z, yt = b->h;
    const u16 *bt = &world.btex[16 * (b - world.box)];
    s32 mx = x0 + (w >> 1), mz = z0 + (d >> 1);
    int deck;
#ifdef MERGE
    int box_no = b - world.box;
    if (world.first_deck_box >= 0)
        deck = box_no >= world.first_deck_box;
    else
#endif
        deck = y0 != 0 || (cy < 0 && world_ground(mx, mz) < -64);
    if (cy > yt) {
        V3 top[4] = {c010, c110, c111, c011};
        if (deck) {
            /* a deck's top is a polygon per box, over the water or street under it: where two meet, a pixel
               of that shows through along the seam. Each grows by about a pixel (more with distance) so they
               overlap; the same plane and tiles, so nothing is seen of it */
            s32 g = 6 + (centre.z > 0 ? centre.z >> 7 : 0);
            if (g > 120) g = 120;
            top[0] = cadd(c010, -g, 0, -g), top[1] = cadd(c110, g, 0, -g);
            top[2] = cadd(c111, g, 0, g), top[3] = cadd(c011, -g, 0, g);
        }
#ifdef MERGE
        /* (a deck high over a road has its own tiles, dtex: the cell's are the road's under it) */
        int i = b->x0 * CITY + b->z0;
        const u16 *top_tiles = !deck ? world.ctex :
            world.lower_dtex && box_no < world.first_upper_box ? world.lower_dtex : world.dtex;
        if (tex_on && m != M_STUNT && (!deck || top_tiles[i] != 0xffff)) {
            int c = tile_color(top_tiles[i], 3, COLOR(m, 3, f));
            TexFloor fl;
            tex_floor(&fl, yt);
            fl.tab = top_tiles;
            r_poly_tex(top, 4, c, -1, 0, PT_FLOOR, &fl);
        } else
#endif
        r_poly(top, 4, COLOR(m, 3, f), -1, 0);
    }
    if (deck && cy < y0) {                      /* under a deck: its underside, in shadow */
#ifndef LOOK_CORNERS
        V3 c101 = cadd(p, w, 0, d);
#endif
#ifndef LOOK_UNDERSIDE
        quad(c000, c100, c101, c001, COLOR(m, 0, f), 0);
#else
        int under = COLOR(m, 0, f);
        V3 un[4] = {c000, c100, c101, c001};
        /* (the material's flat colour made the underside of a bridge blue and of a lawn on a deck green: a
           material says what the top is to walk and drive on, not what the slab is built of. The darkest shade
           of the tile its sides wear instead, or of the tile on top where the sides have none. And as the tops
           above: side by side they left single pixels of the sky between them, so each grows by about a pixel) */
#ifdef SPD_AB
        if (!(spd_off & 1u << 29))
#endif
        if (tex_on && m != M_STUNT) {
            int t = 0xffff;
            for (int k = 0; k < 16 && t == 0xffff; k += 4)
                t = bt[k] != 0xffff ? bt[k] : bt[k + 1];
            if (t == 0xffff)
                t = (world.lower_dtex && box_no < world.first_upper_box ? world.lower_dtex : world.dtex)[b->x0 * CITY + b->z0];
            under = tile_color(t, 0, under);
            s32 g = 6 + (centre.z > 0 ? centre.z >> 7 : 0);
            if (g > 120) g = 120;
            un[0] = cadd(c000, -g, 0, -g), un[1] = cadd(c100, g, 0, -g);
            un[2] = cadd(c101, g, 0, g), un[3] = cadd(c001, -g, 0, g);
        }
        r_poly(un, 4, under, -1, 0);
#endif
    }
    int nx = b->x1 - b->x0, nz = b->z1 - b->z0;
    if (cx > x0 + w && !(hid & 1) && !(deck && buried(x0 + w + EDGE_OUT(8), mz, yt)))
        side(SIDE_C(c100, c101, c110, c111), az, d, y0, yt, side_cover(b->x1, b->z0, 0, 1, nz), m, 2, f, bt + 4);
    if (cx < x0 && !(hid & 2) && !(deck && buried(x0 - 1 - EDGE_OUT(7), mz, yt)))
        side(SIDE_C(c000, c001, c010, c011), az, d, y0, yt, side_cover(b->x0 - 1, b->z0, 0, 1, nz), m, 0, f, bt + 12);
    if (cz > z0 + d && !(hid & 4) && !(deck && buried(mx, z0 + d + EDGE_OUT(8), yt)))
        side(SIDE_C(c001, c101, c011, c111), ax, w, y0, yt, side_cover(b->x0, b->z1, 1, 0, nx), m, 1, f, bt + 8);
    if (cz < z0 && !(hid & 8) && !(deck && buried(mx, z0 - 1 - EDGE_OUT(7), yt)))
        side(SIDE_C(c000, c100, c010, c110), ax, w, y0, yt, side_cover(b->x0, b->z0 - 1, 1, 0, nx), m, 1, f, bt);
}

static void draw_lot(const Lot *l)
{

    s32 x0 = l->x0 * CELL, z0 = l->z0 * CELL, w = (l->x1 - l->x0) * CELL, d = (l->z1 - l->z0) * CELL;
    V3 p, centre;
#ifdef CITY_SPEED
    if (CITY_FAST(1u << 21)) {
        if (!corner_view(x0, 0, z0, w >> 1, 0, d >> 1, (w > d ? w : d) * 3 >> 2, -0x7fffffff, &p, &centre))
            return;
    } else
#endif
    {
        p = r_cam(v3(x0, 0, z0));
        centre = cadd(p, w >> 1, 0, d >> 1);
        if (!in_view(centre, (w > d ? w : d) * 3 >> 2))
            return;
    }
    int f = fog_of(centre.z);
#ifdef MERGE
    if (tex_on) {
        /* textured by the island polygon under it where near; Payback's colour further off */
        V3 q[4] = {p, cadd(p, w, 0, 0), cadd(p, w, 0, d), cadd(p, 0, 0, d)};
        int i = ((l->x0 + l->x1) >> 1) * CITY + ((l->z0 + l->z1) >> 1);
        r_poly_tex(q, 4, tile_color(world.ctex[i], 3, COLOR(l->mat, 2, f)), 0, 1, PT_GROUND, &ground);
        return;
    }
#endif
    quad(p, cadd(p, w, 0, 0), cadd(p, w, 0, d), cadd(p, 0, 0, d), COLOR(l->mat, 2, f < 0 ? 0 : f), 1);
}

#ifdef LOOK_SUNK
/* (and the tile Payback has on the column beside it, toward it: tools/sunkwall.py; its places from o, the side's corner at the
   street, along dir; l its shade) */
#define SUNK_ARGS , int tile, V3 o, V3 dir, int l
#define SUNK_PASS(o) , tile, o, dir, l
#define SUNK_SIDE_ARGS , int tile, V3 dir, int l
#define SUNK_REACH 2                    /* (their tiles out to a fourth of a building's walls' reach, past it their colour:
                                           down an underpass the walls fill the screen, and to half the reach cost a tenth
                                           of a frame there, to a fourth 4 %) */
#else
#define SUNK_ARGS
#define SUNK_PASS(o)
#define SUNK_SIDE_ARGS
#endif
/* a wall of a ramp below the street beside ground g, its edge down to e (< 0) at its lower end
   and f at the other */
static void sunk_wall(V3 b0, V3 b1, V3 t1, V3 t0, s32 e, s32 f, s32 g, int outside, int color SUNK_ARGS)
{
    if (g <= e + 64)
        return;                                 /* level with the ground beside: open */
    if (g < 0 && g >= f)
        b0 = cadd(b0, 0, g, 0), b1 = cadd(b1, 0, g, 0);   /* (a floor beside under the street too, a
                                                             quay over the water: only up to it) */
    V3 q[4] = {b0, b1, t1, t0};
    if (!outside) {
#ifdef LOOK_SUNK
        /* Payback's tiles near by (as a building's walls: citydraw.c wall), their average colour further off; they
           were the material's flat grey, the size of the screen down an underpass */
        if (tex_on && (unsigned)tile < TEX_IDS
#ifdef SPD_AB
            && !(spd_off2 & 8)
#endif
            ) {
            color = tile_color(tile, l, color);
            s32 nz = q[0].z < q[1].z ? q[0].z : q[1].z, nb = q[2].z < q[3].z ? q[2].z : q[3].z;
            int k = SUNK_REACH;
#ifdef SPD_AB
            if (spd_off2 & 16)                  /* (checks: the walls' whole reach, half of it, the tiles' colour
                                                   at every distance) */
                k = 0;
            if (spd_off2 & 32)
                k = 1;
            if (spd_off2 & 64)
                k = 8;
#endif
            if (k < 8 && (nz < nb ? nz : nb) < tex_wall_far >> k) {
                TexWall t;
                tex_wall_setup(&t, o, dir, v3(-ay.x, -ay.y, -ay.z));
                t.wlim <<= k;
                const u8 *tx = pb_mesh[tile >> 5] >> (tile & 31) & 1 ? 0 : tex_tile(tile);   /* (a mesh: flat) */
                t.tile[0] = t.tile[1] = t.tile[2] = t.tile[3] = tx;
                t.lut = pb_shade[l];
                r_poly_tex(q, 4, color, -1, 0, PT_WALL, &t);
                return;
            }
        }
#endif
        r_poly(q, 4, color, -1, 0);
        return;
    }
    if (cam.pos.y <= 0)
        return;
#ifdef MERGE
    if (tex_on) {
        r_poly_tex(q, 4, COLOR(M_ROAD, 2, 0), -1, 0, PT_FLOOR, &ground);
        return;
    }
#endif
    r_poly(q, 4, COLOR(M_ROAD, 2, 0), -1, 0);
}

static V3 part(V3 a, V3 b, int k, int n)
{
    return v3(a.x + (b.x - a.x) * k / n, a.y + (b.y - a.y) * k / n, a.z + (b.z - a.z) * k / n);
}

/* one side of a ramp below the street, n cells long, from b0/t0 to b1/t1; (ox, oz) just outside
   its first cell, (sx, sz) on to the next. Where the ground beside differs along it (a quay a
   cell wide between two pools), a wall for each stretch, or one wall stood over all of it */
static void sunk_side(V3 b0, V3 b1, V3 t1, V3 t0, s32 e, s32 f, s32 ox, s32 oz, s32 sx, s32 sz, int n,
                      int outside, int color SUNK_SIDE_ARGS)
{
    if (e >= 0)
        return;
    s32 g = world_ground(ox + sx * (n >> 1), oz + sz * (n >> 1));
    if (n < 2 || (world_ground(ox, oz) == g && world_ground(ox + sx * (n - 1), oz + sz * (n - 1)) == g)) {
        sunk_wall(b0, b1, t1, t0, e, f, g, outside, color SUNK_PASS(b0));
        return;
    }
    for (int k = 0, j; k < n; k = j) {
        g = world_ground(ox + sx * k, oz + sz * k);
        for (j = k + 1; j < n && world_ground(ox + sx * j, oz + sz * j) == g; j++)
            ;
        sunk_wall(part(b0, b1, k, n), part(b0, b1, j, n), part(t0, t1, j, n), part(t0, t1, k, n), e, f, g,
                  outside, color SUNK_PASS(b0));
    }
}

#ifdef MERGE
/* Faces are baked from the two actual endpoints of the neighbouring Payback
   cell. A beach that dips below the sea produces a triangle up to the crossing. */
static void draw_shore(const Ramp *r, V3 p, int fog)
{
    int i = r - world.ramp;
    for (int k = world.bank_offsets[i]; k < world.bank_offsets[i + 1]; k++) {
        const ShoreFace *face = &world.bank_faces[k];
        int side = face->edge_start & 3, start = (face->edge_start >> 2) * CELL;
        s32 length = face->count * CELL, a = 0, b = length;
        s32 water = r->h0, h0 = face->h0, h1 = face->h1;
        if (h0 < water) {
            a = length * (water - h0) / (h1 - h0);
            h0 = water;
        } else if (h1 < water) {
            b = length * (h0 - water) / (h0 - h1);
            h1 = water;
        }
        int along_z = side & 1;
        int x = along_z ? (side == 1 ? (r->x1 - r->x0) * CELL : 0) : start;
        int z = along_z ? start : (side == 2 ? (r->z1 - r->z0) * CELL : 0);
        V3 origin = cadd(p, x, 0, z), dir = along_z ? az : ax;
        V3 q[4] = {wpt(origin, dir, a, h0), wpt(origin, dir, b, h1),
                   wpt(origin, dir, b, water), wpt(origin, dir, a, water)};
        int outside = side == 0 ? cam.pos.z < r->z0 * CELL :
                      side == 1 ? cam.pos.x > r->x1 * CELL :
                      side == 2 ? cam.pos.z > r->z1 * CELL : cam.pos.x < r->x0 * CELL;
        int light = along_z ? 1 : 0;
        int color = COLOR(M_CONCRETE, light, fog);
        if (outside) {
            if (cam.pos.y > 0) {
                if (tex_on)
                    r_poly_tex(q, 4, COLOR(M_ROAD, 2, 0), -1, 0, PT_FLOOR, &ground);
                else
                    r_poly(q, 4, COLOR(M_ROAD, 2, 0), -1, 0);
            }
        } else if (tex_on && face->tile < TEX_IDS) {
            color = tile_color(face->tile, light, color);
            if (q[0].z < tex_wall_far || q[1].z < tex_wall_far) {
                TexWall t;
                tex_wall_setup(&t, origin, dir, v3(-ay.x, -ay.y, -ay.z));
                const u8 *tile = tex_tile(face->tile);
                for (int slot = 0; slot < 4; slot++)
                    t.tile[slot] = tile;
                t.lut = pb_shade[light];
                r_poly_tex(q, 4, color, -1, 0, PT_WALL, &t);
            } else {
                r_poly(q, 4, color, -1, 0);
            }
        } else {
            r_poly(q, 4, color, -1, 0);
        }
    }
}
#endif

static void draw_ramp(const Ramp *r)
{
    s32 x0 = r->x0 * CELL, z0 = r->z0 * CELL, w = (r->x1 - r->x0) * CELL, d = (r->z1 - r->z0) * CELL;
    s32 lo = r->h0, hi = r->h1;
    /* heights at the four corners (x0z0, x1z0, x1z1, x0z1) */
    s32 h00 = lo, h10 = lo, h11 = lo, h01 = lo;
    switch (r->dir & 7) {
    case 2: h01 = h11 = hi; break;           /* rises toward +z */
    case 3: h10 = h11 = hi; break;           /* rises toward +x */
    case 4: h00 = h10 = hi; break;           /* rises toward -z */
    default: h00 = h01 = hi; break;          /* rises toward -x */
    }
    V3 p, centre;
#ifdef CITY_SPEED
    /* Out of view altogether? Its top, its sides and the walls down to a sunk one all lie over its own cells, between
       its two heights and the street's: so within this ball round its middle, and poly drops each polygon of one
       that is out of view, without a trace, after all its corners were worked out (a sunk road's ramps from the air:
       2 000 cycles each). A shore's banks (draw_shore) have heights of their own: those stay with poly. */
    s32 ball = 0x7fffffff / FRX;                /* (no ball: every one passes in_view's tests) */
    if (CITY_FAST(1u << 20)
#ifdef MERGE
        && !(r->mat == M_GLASS && lo == hi && lo < 0 && !(r->dir & 0x80) && world.bank_offsets)
#endif
        ) {
        s32 a = lo < hi ? lo : hi, b = lo < hi ? hi : lo;
        if (a > 0) a = 0;
        if (b < 0) b = 0;
        ball = ((w > d ? w : d) * 3 >> 2) + (b - a);
        ball += (ball >> 6) + 16;               /* (and the sums' rounding) */
    }
    if (CITY_FAST(1u << 21)) {
        if (!corner_view(x0, 0, z0, w >> 1, hi >> 1, d >> 1, ball, -6000, &p, &centre))
            return;
    } else
#endif
    {
        p = r_cam(v3(x0, 0, z0));
        centre = cadd(p, w >> 1, hi >> 1, d >> 1);
        if (centre.z < -6000)
            return;
#ifdef CITY_SPEED
        if (!in_view(centre, ball))
            return;
#endif
    }
    int f = fog_of(centre.z), m = r->mat;
    V3 t00 = cadd(p, 0, h00, 0), t10 = cadd(p, w, h10, 0), t11 = cadd(p, w, h11, d), t01 = cadd(p, 0, h01, d);
    /* (dir | 0x80: the sloped top of a deck, standing on its box: sides from its low end) */
    s32 y0 = r->dir & 0x80 ? lo : 0;
    V3 b00 = cadd(p, 0, y0, 0), b10 = cadd(p, w, y0, 0), b11 = cadd(p, w, y0, d), b01 = cadd(p, 0, y0, d);
    V3 top[4] = {t00, t10, t11, t01};
#ifdef MERGE
    if (tex_on && lo == hi && lo < 0) {         /* a floor below the street: its own tiles */
        TexFloor fl;
        tex_floor(&fl, lo);
        r_poly_tex(top, 4, tile_color(world.ctex[r->x0 * CITY + r->z0], 3, COLOR(m, 3, f)), -2, 0,
                   PT_FLOOR, &fl);
    } else if (tex_on && hi <= 0 && lo < hi) {  /* a slope down into a sunk road: its road, as a floor at its
                                                   foot (its flat tile colour was a bright blank wedge) */
        TexFloor fl;
        tex_floor(&fl, lo);
        r_poly_tex(top, 4, tile_color(world.ctex[r->x0 * CITY + r->z0], 3, COLOR(m, 3, f)), -2, 0,
                   PT_FLOOR, &fl);
    } else if (tex_on) {                        /* a slope: its tile's colour */
        r_poly(top, 4, tile_color(world.ctex[r->x0 * CITY + r->z0], 3, COLOR(m, 3, f)), -2, 0);
    } else
#endif
    r_poly(top, 4, COLOR(m, 3, f), -2, 0);
#ifdef MERGE
    if (m == M_GLASS && lo == hi && lo < 0 && !y0 && world.bank_offsets) {
        draw_shore(r, p, f);
        return;
    }
#endif
    s32 cx = cam.pos.x, cz = cam.pos.z;
    if (hi > 0 || lo >= 0 || y0) {
        if (cx > x0 + w && (h10 != y0 || h11 != y0))
            quad(b10, b11, t11, t10, COLOR(m, 1, f), 0);
        if (cx < x0 && (h00 != y0 || h01 != y0))
            quad(b00, t00, t01, b01, COLOR(m, 1, f), 0);
        if (cz > z0 + d && (h01 != y0 || h11 != y0))
            quad(b01, t01, t11, b11, COLOR(m, 0, f), 0);
        if (cz < z0 && (h00 != y0 || h10 != y0))
            quad(b00, b10, t10, t00, COLOR(m, 0, f), 0);
        return;
    }
    /* below the street (a road under a bridge, a sunken yard): walls down to it where the ground
       beside is higher, seen from inside. From outside, the street in front hides part of what
       is down there: the wall is drawn as that street (its tiles where it is). */
    s32 mx = x0 + (CELL >> 1), mz = z0 + (CELL >> 1);
    int nx = r->x1 - r->x0, nz = r->z1 - r->z0;
    if (m == M_GLASS)
        m = M_CONCRETE;                         /* (water's: its banks are stone, not more water) */
#ifdef LOOK_SUNK
    /* (its set of tiles, the sides' -z, +x, +z, -x: world.h sunk_set) */
    static const u16 flat[4] = {0xffff, 0xffff, 0xffff, 0xffff};
    const u16 *st = flat;
    if (world.sunk_set) {
        int set = world.sunk_set[r - world.ramp];
        if (set != 0xff)
            st = (const u16 *)(world.sunk_set + ((world.nramp + 1) & ~1)) + 4 * set;
    }
#define SUNK_SIDE(k, dir, l) , st[k], dir, l
#else
#define SUNK_SIDE(k, dir, l)
#endif
    sunk_side(b10, b11, t11, t10, h10 < h11 ? h10 : h11, h10 < h11 ? h11 : h10, x0 + w + 8, mz, 0, CELL, nz,
              cx > x0 + w, COLOR(m, 1, f) SUNK_SIDE(1, az, 1));
    sunk_side(b00, b01, t01, t00, h00 < h01 ? h00 : h01, h00 < h01 ? h01 : h00, x0 - 8, mz, 0, CELL, nz, cx < x0,
              COLOR(m, 1, f) SUNK_SIDE(3, az, 1));
    sunk_side(b01, b11, t11, t01, h01 < h11 ? h01 : h11, h01 < h11 ? h11 : h01, mx, z0 + d + 8, CELL, 0, nx,
              cz > z0 + d, COLOR(m, 0, f) SUNK_SIDE(2, ax, 0));
    sunk_side(b00, b10, t10, t00, h00 < h10 ? h00 : h10, h00 < h10 ? h10 : h00, mx, z0 - 8, CELL, 0, nx, cz < z0,
              COLOR(m, 0, f) SUNK_SIDE(0, ax, 0));
}

/* ---- road markings and trees ---- */
/* Lamps, benches and trees right in front of the lens, or where the player stands (Payback's
   people walk through its lamps and trees), are left out: a lamp post there was a grey bar
   down the middle of the screen, over the player. p: the object's foot in camera space. */
#ifdef MERGE
/* The box (way_box: world.h) is in camera space, and the camera swings as the man walks and
   turns (and shakes on a hair when he walks into a wall), so an object at its edge was out of one
   picture and back in the next, a flash (tree 873 out at (358, 714), back at (387, 652), three
   times in 12 s of walking). So one left out stays out until it is WAY_HOLD past the box, never
   drawn where the box alone would leave it out. way_held: the objects out, their index in
   world.tree, | 0x8000 once out of this picture; one that finds it full goes by the box alone. */
#define WAY_N 4
static u16 way_held[WAY_N];
static u8 way_n;
static inline int in_the_way(V3 p, s32 halfw, const Tree *t)
{
#ifdef SPD_AB
    if (spd_off & 1u << 30)
        return way_box(p, halfw, 0);               /* (an A/B build: the box alone) */
#endif
    if (!way_box(p, halfw, WAY_HOLD))
        return 0;
    u32 id = t - world.tree;
    int i = 0;
    while (i < way_n && (way_held[i] & 0x7fff) != id)
        i++;
    if (i == way_n) {
        if (!way_box(p, halfw, 0))
            return 0;
        if (i == WAY_N)
            return 1;
        way_n++;
    }
    way_held[i] = id | 0x8000;
    return 1;
}
/* at a picture's start: what was out of the last stays held, the rest goes (a stale one after a
   cut or a new level only holds out what is already near the box: never a flash) */
static void way_frame(void)
{
    int n = 0;
    for (int i = 0; i < way_n; i++)
        if (way_held[i] & 0x8000)
            way_held[n++] = way_held[i] & 0x7fff;
    way_n = n;
}
int way_held_at(s32 x, s32 z)
{
    for (int i = 0; i < way_n; i++) {
        const Tree *t = &world.tree[way_held[i] & 0x7fff];
        s32 ex = (t->x << 2) - x, ez = (t->z << 2) - z;
        if ((way_held[i] & 0x8000) && ex < 16 && ex > -16 && ez < 16 && ez > -16)
            return 1;
    }
    return 0;
}
#else
#define in_the_way(p, halfw) ((p).z < 64)
#endif
#ifdef MERGE
#define DASH_FAR 6000              /* centre line dashes nearer than this */
#define ZEBRA_FAR 3500             /* zebra crossings nearer than this */
/* (TREE_FAR, and PROP_FAR for benches and lamps: world.h, for props.c hit_cell too) */
#else
#define DASH_FAR 8000
#define ZEBRA_FAR 5000
#define TREE_FAR 8000
#endif

/* ground quad x0..x1, z0..z1 (units, relative to camera-space point o at world (ox, 0, oz)) */
static void mark(V3 o, s32 x0, s32 z0, s32 x1, s32 z1, int color)
{
    V3 q[4] = {cadd(o, x0, 2, z0), cadd(o, x1, 2, z0), cadd(o, x1, 2, z1), cadd(o, x0, 2, z1)};
    r_poly(q, 4, color, 0, 1);
}

/* the dashed centre line of a stretch of road; along is the world axis it runs along */
static void draw_line(const Line *ln)
{
#ifdef MERGE
    if (tex_on)
        return;                    /* Payback's road tiles have their own markings */
#endif
    int d = ln->dir & 1;
    s32 at = ln->at * CELL, t0 = ln->from * CELL, t1 = ln->to * CELL;
    s32 ca = d ? cam.pos.z : cam.pos.x, ct = d ? cam.pos.x : cam.pos.z;
    s32 off = at - ca;
    if (off < -DASH_FAR || off > DASH_FAR)
        return;
    /* the part within reach */
    s32 a = ct - DASH_FAR, b = ct + DASH_FAR;
    if (a < t0) a = t0;
    if (b > t1) b = t1;
    if (a >= b)
        return;
    V3 o = r_cam(d ? v3(t0, 0, at) : v3(at, 0, t0));
    int col = COLOR(M_SHIP, 2, 0);
    for (s32 t = (a - t0) & ~1023; t < b - t0; t += CELL) {
        if (d)
            mark(o, t + 256, -24, t + 768, 24, col);
        else
            mark(o, -24, t + 256, 24, t + 768, col);
    }
    /* zebra crossings where the road meets a junction: stripes across both lanes */
    s32 near = off < 0 ? -off : off;
    if (near > ZEBRA_FAR || !(ln->dir & 6))
        return;
    for (int end = 0; end < 2; end++) {
        if (!(ln->dir & (2 << end)))
            continue;
        s32 z0 = end ? t1 - t0 - 448 : 64, z1 = z0 + 384, ce = t0 + z0 + 192 - ct;
        if (ce < -ZEBRA_FAR || ce > ZEBRA_FAR)
            continue;
        for (s32 x = -896; x < 896; x += 320) {
            if (d)
                mark(o, z0, x, z1, x + 160, col);
            else
                mark(o, x, z0, x + 160, z1, col);
        }
    }
}

#ifdef MERGE
/* Payback's railings and walls along cell edges: every edge Payback stops people at where
   nothing else of ours stands (tools/mkworld.py, merged()), on the floor they stand on (t->h,
   units / 32). Drawn as an iron railing along the edge, so no edge stops you unseen. */
#define RAIL_FAR 5000
static void draw_fence(const Tree *t)
{
    int cx = t->x & 127, e = t->kind - 2;
    s32 x0 = cx * CELL, z0 = t->z * CELL;
    s32 dx = x0 + 512 - cam.pos.x, dz = z0 + 512 - cam.pos.z;
    if (dx < -RAIL_FAR || dx > RAIL_FAR || dz < -RAIL_FAR || dz > RAIL_FAR)
        return;
    static const s8 lo[4][4] = {{0, 0, 1, 0}, {1, 0, 1, 1}, {1, 1, 0, 1}, {0, 1, 0, 0}};
    V3 o = r_cam(v3(x0, RAIL_BASE(t), z0));
    V3 b0 = cadd(o, lo[e][0] * CELL, 0, lo[e][1] * CELL), b1 = cadd(o, lo[e][2] * CELL, 0, lo[e][3] * CELL);
    if (!in_view(v3((b0.x + b1.x) >> 1, (b0.y + b1.y) >> 1, (b0.z + b1.z) >> 1), 600))
        return;
    s32 key = (b0.z + b1.z) >> 1;
    int f = fog_of(key > 0 ? key : 0);
    V3 step = v3((b1.x - b0.x) >> 2, (b1.y - b0.y) >> 2, (b1.z - b0.z) >> 2);
    V3 up = v3(ay.x >> 4, ay.y >> 4, ay.z >> 4);                       /* (1024 units: 1.14 >> 4) */
#define UP(p, k) v3((p).x + ((up.x * (k)) >> 10), (p).y + ((up.y * (k)) >> 10), (p).z + ((up.z * (k)) >> 10))
    /* one way (x | 128): Payback stops you only coming from this cell. Seen from the next one,
       where it lets you across, it is its light top rail alone, no posts (a step out of the edge's
       plane first, so a camera on the line does not switch it back and forth) */
    s32 out = e == 0 ? z0 - cam.pos.z : e == 1 ? cam.pos.x - x0 - CELL : e == 2 ? cam.pos.z - z0 - CELL : x0 - cam.pos.x;
    int open = t->x >> 7 & 1 && out > 64;
    /* (the bars by the middle of the part in view, like walls: a railing running past the
       camera must not cover the man) */
    for (int bar = open; bar < 2; bar++) {
        s32 h0 = bar ? 150 : 70, h1 = h0 + 22;
        V3 q[4] = {UP(b0, h0), UP(b1, h0), UP(b1, h1), UP(b0, h1)};
        r_poly(q, 4, COLOR(M_STEEL, bar ? 3 : 2, f), -1, 0);
    }
    if (key < 2500 && !open) {
        V3 side = v3(step.x >> 4, step.y >> 4, step.z >> 4);           /* (16 units wide) */
        for (int k = 0; k <= 4; k++) {
            V3 p = v3(b0.x + step.x * k, b0.y + step.y * k, b0.z + step.z * k);
            V3 q[4] = {p, vadd(p, side), UP(vadd(p, side), 180), UP(p, 180)};
            r_poly(q, 4, COLOR(M_STEEL, 1, f), -1, 0);
        }
    }
#undef UP
}
#endif

#ifdef MERGE
/* Payback's benches, bins and lamps (tools/mkworld.py, street_objects): Payback stops people and
   cars at them, so they must be seen. Little boxes where Payback has them, turned as it turns
   them. */
static void prop_box(s32 cx, s32 cz, s32 y0, s32 y1, s32 hx, s32 hz, s32 c, s32 s, int mat, int f)
{
    V3 ux = v3((c * hx) >> 14, 0, (s * hx) >> 14), uz = v3((-s * hz) >> 14, 0, (c * hz) >> 14);
    V3 w[8];
    static const s8 sg[4][2] = {{-1, -1}, {1, -1}, {1, 1}, {-1, 1}};
    for (int k = 0; k < 4; k++) {
        s32 x = cx + sg[k][0] * ux.x + sg[k][1] * uz.x, z = cz + sg[k][0] * ux.z + sg[k][1] * uz.z;
        w[k] = r_cam(v3(x, y0, z));
        w[k + 4] = r_cam(v3(x, y1, z));
    }
    s32 ex = cam.pos.x - cx, ez = cam.pos.z - cz;
    for (int k = 0; k < 4; k++) {
        int j = (k + 1) & 3;
        /* the side between corners k and j faces out along their average from the centre */
        s32 nx = (sg[k][0] + sg[j][0]) * ux.x + (sg[k][1] + sg[j][1]) * uz.x;
        s32 nz = (sg[k][0] + sg[j][0]) * ux.z + (sg[k][1] + sg[j][1]) * uz.z;
        if ((s64)nx * (ex - (nx >> 1)) + (s64)nz * (ez - (nz >> 1)) <= 0)
            continue;
        V3 q[4] = {w[k], w[j], w[j + 4], w[k + 4]};
        r_poly(q, 4, COLOR(mat, 1 + (k & 1), f), -1, 0);
    }
    if (cam.pos.y > y1) {
        V3 q[4] = {w[4], w[5], w[6], w[7]};
        r_poly(q, 4, COLOR(mat, 3, f), -1, 0);
    }
}

static void draw_prop(const Tree *t)
{
    if (t->kind > 8)
        return;                                            /* (drawn by props.c) */
    s32 cx = t->x << 2, cz = t->z << 2, y = TREE_BASE(t);
    s32 dx = cx - cam.pos.x, dz = cz - cam.pos.z;
    if (dx < -PROP_FAR || dx > PROP_FAR || dz < -PROP_FAR || dz > PROP_FAR)
        return;
    V3 p = r_cam(v3(cx, y, cz));
    /* (benches and bins stop people, so they go only when right at the lens) */
    if (!in_view(cadd(p, 0, 300, 0), 800) || in_the_way(p, t->kind == 8 ? 140 : 0, t))
        return;
    int f = fog_of(p.z);
    /* (Payback turns (x, y) to (c x + s y, c y - s x): the other way round from prop_box) */
    s32 a = -(t->h << 8), c = fcos(a), s = fsin(a);
    if (t->kind == 6) {                                    /* a bench: seat and backrest (Payback's size) */
        prop_box(cx, cz, y, y + 110, 140, 45, c, s, M_PLAZA, f);
        prop_box(cx - ((-s * 36) >> 14), cz - ((c * 36) >> 14), y + 110, y + 240, 140, 10, c, s, M_PLAZA, f);
    } else if (t->kind == 7) {                             /* a bin */
        prop_box(cx, cz, y, y + 200, 80, 80, c, s, M_GLASS, f);
    } else {                                               /* a street lamp, its arm out over the cell's middle */
        prop_box(cx, cz, y, y + 780, 16, 16, c, s, M_STEEL, f);
        prop_box(cx + ((s * 90) >> 14), cz - ((c * 90) >> 14), y + 760, y + 800, 34, 110, c, s, M_CREAM, f);
    }
}
#endif

/* a park tree, drawn as a cut-out facing the camera: trunk, crown and a lit side; one of Payback's
   is as wide as the circle Payback stops people and cars at */
static void draw_tree(const Tree *t, int cap)
{
#ifdef MERGE
    if (t->kind >= 6) {
        draw_prop(t);
        return;
    }
    if (t->kind >= 2) {
        draw_fence(t);
        return;
    }
#endif
    s32 x = t->x << 2, z = t->z << 2, h = t->h << 3;
    s32 dx = x - cam.pos.x, dz = z - cam.pos.z;
    if (dx < -TREE_FAR || dx > TREE_FAR || dz < -TREE_FAR || dz > TREE_FAR)
        return;
    V3 p = r_cam(v3(x, TREE_BASE(t), z));
#ifdef MERGE
    if (p.z > TREE_FAR || !in_view(cadd(p, 0, h >> 1, 0), h) || in_the_way(p, 360, t))
#else
    if (in_the_way(p, 360) || p.z > TREE_FAR || !in_view(cadd(p, 0, h >> 1, 0), h))
#endif
        return;
    int f = fog_of(p.z);
    s32 r = h * 3 >> 3, tw = h >> 4;
    if (r < t->r << 2)
        r = t->r << 2;
    int tz = p.z;
    /* The original distance tiers, optionally capped by Game options.
       Visibility, reach, furniture, fences and collision stay as before. */
    int detail = tree_detail_lod(tz, cap);
    int near = detail == SF_TREE_NORMAL, mid = detail != SF_TREE_SIMPLE;
    /* pieces are submitted last-drawn first (same depth key: the last submitted is drawn first) */
    if (t->kind) {
        /* a fir: three tiers of triangles, each with its left half lit, on a trunk */
        /* {bottom, top (25ths of the height), half width (16ths of the crown), level} of each tier, top first */
        static const u8 tiers3[3][4] = {{16, 25, 8, 2}, {10, 19, 12, 1}, {4, 13, 16, 0}};
        static const u8 tiers2[2][4] = {{11, 25, 10, 2}, {4, 17, 16, 0}};
        static const u8 tiers1[1][4] = {{4, 25, 16, 1}};
        const u8(*tr)[4] = near ? tiers3 : mid ? tiers2 : tiers1;
        for (int k = 0, n = near ? 3 : mid ? 2 : 1; k < n; k++) {
            s32 hw = r * tr[k][2] >> 4, yb = h * tr[k][0] / 25, yt = h * tr[k][1] / 25;
            V3 apex = v3(p.x, p.y + yt, tz);
            V3 bl = v3(p.x - hw, p.y + yb, tz), br = v3(p.x + hw, p.y + yb, tz), bm = v3(p.x, p.y + yb + (hw >> 4), tz);
            V3 tier[3] = {apex, br, bl};
            if (near || mid) {
                V3 lit[3] = {apex, bl, bm};
                r_poly(lit, 3, COLOR(M_GRASS, tr[k][3] + 1, f), tz, 0);
            }
            r_poly(tier, 3, COLOR(M_GRASS, tr[k][3], f), tz, 0);
        }
        s32 th = near || mid ? h * 6 / 25 : h * 5 / 25;
        V3 trunk[4] = {v3(p.x - tw, p.y, tz), v3(p.x + tw, p.y, tz), v3(p.x + tw, p.y + th, tz), v3(p.x - tw, p.y + th, tz)};
        r_poly(trunk, 4, COLOR(M_BRICK, 0, f), tz, 0);
    } else {
        /* a broad tree: a dark crown, two lighter clumps and two lit ones, on a trunk */
        V3 c = v3(p.x, p.y + h - r, tz), top = c;
        static const s8 oct[8][2] = {{0, 16}, {11, 11}, {16, 0}, {11, -11}, {0, -16}, {-11, -11}, {-16, 0}, {-11, 11}};
        static const s8 hex[6][2] = {{0, 16}, {14, 8}, {14, -8}, {0, -16}, {-14, -8}, {-14, 8}};
        V3 q[8];
        if (near) {
            static const s8 clump[4][4] = {{-7, 3, 8, 1}, {5, 2, 8, 1}, {-3, 6, 7, 2}, {4, 7, 5, 3}};   /* {x, y, radius, level} (16ths of the crown) */
            for (int k = 3; k >= 0; k--) {
                const s8 *cl = clump[k];
                for (int i = 0; i < 6; i++)
                    q[i] = v3(c.x + cl[0] * r / 16 + hex[i][0] * cl[2] * r / 256, c.y + cl[1] * r / 16 + hex[i][1] * cl[2] * r / 256, tz);
                r_poly(q, 6, COLOR(M_GRASS, cl[3], f), tz, 0);
            }
        } else if (mid) {
            for (int i = 0; i < 6; i++)
                q[i] = v3(c.x - r / 5 + hex[i][0] * r / 28, c.y + r / 5 + hex[i][1] * r / 28, tz);
            r_poly(q, 6, COLOR(M_GRASS, 2, f), tz, 0);
        }
        if (near || mid) {
            for (int i = 0; i < 8; i++)
                q[i] = v3(c.x + oct[i][0] * r / 16, c.y + oct[i][1] * r / 16, tz);
            r_poly(q, 8, COLOR(M_GRASS, 0, f), tz, 0);
        } else {
            for (int i = 0; i < 6; i++)
                q[i] = v3(c.x - r / 5 + hex[i][0] * r / 28, c.y + r / 5 + hex[i][1] * r / 28, tz);
            r_poly(q, 6, COLOR(M_GRASS, 2, f), tz, 0);
            for (int i = 0; i < 6; i++)
                q[i] = v3(c.x + hex[i][0] * r / 16, c.y + hex[i][1] * r / 16, tz);
            r_poly(q, 6, COLOR(M_GRASS, 0, f), tz, 0);
        }
        V3 trunk[4] = {v3(p.x - tw, p.y, tz), v3(p.x + tw, p.y, tz), v3(top.x + tw, top.y, tz), v3(top.x - tw, top.y, tz)};
        r_poly(trunk, 4, COLOR(M_BRICK, 0, f), tz, 0);
    }
}

/* A loop: a helix of LOOP_SEG quads, sand with every other piece a light level darker. (Red and white
   made bands that flashed across the screen inside it, and a red tone tips in and out of the red-flash
   test as fog and shading change; this one is never red and its two levels differ by under 0.1 of
   luminance, so running through the bands cannot flash.) Its points are worked out once, for the loops
   in view (inside Payback once a frame anyway, so as they are drawn: no RAM for them). */
#ifdef MERGE
static void loop_pair(int k, int i, V3 *a, V3 *b)
{
    const Loop *lp = &world.loop[k];
    loop_point(lp, i, -lp->w / 2, a);
    loop_point(lp, i, lp->w / 2, b);
}
#else
static V3 loop_pts[4][LOOP_SEG + 1][2] SCRATCH;
static int loops_ready;

static void loop_pair(int k, int i, V3 *a, V3 *b)
{
    if (!(loops_ready & 1 << k)) {
        const Loop *lp = &world.loop[k];
        for (int j = 0; j <= LOOP_SEG; j++) {
            loop_point(lp, j, -lp->w / 2, &loop_pts[k][j][0]);
            loop_point(lp, j, lp->w / 2, &loop_pts[k][j][1]);
        }
        loops_ready |= 1 << k;
    }
    *a = loop_pts[k][i][0];
    *b = loop_pts[k][i][1];
}
#endif

static void draw_loop(int k)
{
    V3 p0, p1;
    loop_pair(k, 0, &p0, &p1);
    V3 a0 = r_cam(p0), a1 = r_cam(p1);
    for (int i = 0; i < LOOP_SEG; i++) {
        loop_pair(k, i + 1, &p0, &p1);
        V3 b0 = r_cam(p0), b1 = r_cam(p1);
        s32 z = (a0.z + b1.z) >> 1;
        if (z > -4000) {
            V3 q[4] = {a0, a1, b1, b0};
            r_poly(q, 4, COLOR(M_PLAZA, 2 - (i & 1), fog_of(z)), -2, 0);
        }
        a0 = b0;
        a1 = b1;
    }
}

/* a distant sector's flat patch; p: its corner in camera space, as r_cam_far(corner, 2) */
static void draw_far(int far, V3 p)
{
    s32 e = (8 * CELL) >> 2;
    V3 q[4] = {p, v3(p.x + ((ax.x * e) >> 14), p.y + ((ax.y * e) >> 14), p.z + ((ax.z * e) >> 14)), p, p};
    q[2] = v3(q[1].x + ((az.x * e) >> 14), q[1].y + ((az.y * e) >> 14), q[1].z + ((az.z * e) >> 14));
    q[3] = v3(p.x + ((az.x * e) >> 14), p.y + ((az.y * e) >> 14), p.z + ((az.z * e) >> 14));
    int color;
#ifdef MERGE
    int index = far >> 8;
    if (index)
        color = 0x100 | index;
    else
#endif
    {
        int f = fog_of(((q[0].z + q[2].z) >> 1) << 2);
        color = COLOR(far & 0xff, 3, f < 2 ? 2 : f);
    }
    r_poly(q, 4, color, -1, 1);
}

#ifdef CITY_SPEED
/* a distant sector's patch, k sectors along its row from the row's first, whose middle and corner in camera space
   (<< 14: see world_draw) are c0 and p0: the view test an axis at a time, and the corner only for one in view */
static __attribute__((noinline)) void far_sector(int far, s32 k, const V3 *c0, const V3 *p0)
{
    const s32 rad = 750;                        /* sector half diagonal / 8 */
    s32 rz = cam.m.r.z, uz = cam.m.u.z, fz = cam.m.f.z;
    s32 cz = (c0->z + k * (fz << 10)) >> 14;
    if (cz < -rad)
        return;
    s32 cx = (c0->x + k * (rz << 10)) >> 14;
    if (FOCAL * cx - 121 * cz > rad * FRX || -FOCAL * cx - 121 * cz > rad * FRX)
        return;
    s32 cy = (c0->y + k * (uz << 10)) >> 14;
    if (FOCAL * cy - 81 * cz > rad * FRY || -FOCAL * cy - 81 * cz > rad * FRY)
        return;
    draw_far(far, v3((p0->x + k * (rz << 11)) >> 14, (p0->y + k * (uz << 11)) >> 14, (p0->z + k * (fz << 11)) >> 14));
}
#endif

/* the view's height over the ground (see world_draw), and its eased ground and switches; on foot,
   driving or parked the ground under you (merge.c sets it) */
s32 view_alt, view_floor;
u8 view_floored;
static s32 vg, vg_x, vg_z, vg_floor;
static s16 vg_view;                         /* (units: under 30000 at the farthest draw distance) */
static u8 vg_dark, vg_dw, vg_tick, vg_far;

/* how far round the camera the city's sectors are drawn (units; 0: none, from high up), as the
   last world_draw drew them, coming down KEEP_FALL a picture at most (props.c's bolts meet only what is drawn) */
static s16 vg_drawn;
int world_view(void)
{
    return vg_drawn;
}

#ifdef MERGE
/* The reach by building on the ground, as world_draw last went (0: by sector, or Fast's own by building, or from up
   high, where far sectors are flat patches). (Checks only, EVEN_REACH: each building at its own distance, the same all
   round, as far as the sector's middles went and EVEN_PAST more) */
int world_even(void)
{
    if (!EVEN_REACH || view_cut || vg_far || vg_drawn <= 0 || (pl_cover && view_alt > pl_on && PATCH_CUT))
        return 0;
    return vg_drawn - 4096 + EVEN_PAST;
}

/* By sector on the ground: how far round the camera the buildings of the sectors not drawn are drawn too (0: none) */
int world_near(void)
{
    if (!NEAR_REACH || EVEN_REACH || view_cut || vg_far || vg_drawn <= 0 || (pl_cover && view_alt > pl_on && PATCH_CUT))
        return 0;
    return NEAR_REACH * draw_k >> 8;
}

/* By sector on the ground: the buildings and ramps of the sectors not drawn within this / 256 of their size are drawn
   too (size_out), 0: none */
static int world_size(void)
{
    if (!SIZE_REACH || EVEN_REACH || view_cut || vg_far || vg_drawn <= 0 || (pl_cover && view_alt > pl_on && PATCH_CUT))
        return 0;
    return SIZE_REACH;
}
#endif

/* A sector's centre is (8*s + 4)*CELL. Solve the inclusive reach test
   once per axis so the inner loop visits just the intersecting rectangle. */
static inline void sector_range(s32 camera, int reach, int *first, int *last)
{
    const int width = 8 * CELL, half = width / 2;
    int lo = (camera - reach + half - 1) >> 13;
    int hi = (camera + reach - half) >> 13;
    *first = lo < 0 ? 0 : lo;
    *last = hi >= CITY / 8 ? CITY / 8 - 1 : hi;
}

/* The sectors drawn in full, from one picture to the next: a sector comes in when its middle is within the reach, and
   goes only once that is SECTOR_HOLD past it. (By the reach alone, walking back and forth over the line where one comes
   in, a whole sector of buildings two cells away came, went and came back from picture to picture. The walks that did
   it went 4 to 16 units back over the line; walking backwards over the lines, a hold of 512 drew 6 % more, 128 about 1 %)
   And the reach they are kept by comes down at most KEEP_FALL a picture, and is never more than KEEP_OVER past the reach:
   the view goes down in steps of 384 or more (climbing from the street, it opens up to 13955 at 2429 up and comes back
   to 13384 by 3000), and taking off, a block ahead at the edge went with such a step and came back with the next
   picture, the Arwing flying on towards it. On the side the camera goes to, they are kept to AHEAD_OVER past the reach:
   coming down to land, the view goes from 13955 to 10240 faster than the camera flies on, and a block ahead went as the
   reach came down and came back as the camera flew on, three pictures later (with KEEP_FALL alone, or kept 512 past) */
#define SECTOR_HOLD 128
#define KEEP_FALL 256
#define KEEP_OVER 512
#define AHEAD_OVER 4096
#ifdef SPD_AB
#define HOLD_ON (!(spd_off2 & (1u << 26)))
#define FALL_ON (!(spd_off2 & (1u << 28)))
#define AHEAD_ON (!(spd_off2 & (1u << 29)))
#else
#define HOLD_ON 1
#define FALL_ON 1
#define AHEAD_ON 1
#endif
static u8 held[4];                         /* (last picture's x range, then its z range: first, last + 1; 0 0 none) */
/* the sectors drawn in full this picture, into held: by the reach, and those of last picture's within keep (kept_view's,
   less 4096) and SECTOR_HOLD more, or on the side the camera went to since the last picture (vg_x, vg_z: set here)
   within AHEAD_OVER and SECTOR_HOLD more: half a sector, so one row or column of sectors at most. (None kept going by
   building, cut: a sector kept past the reach would show none of its buildings, each by its own distance, and no flat
   patch from the air either. COLD, and kept_view too: Thumb in ROM, run once a picture. Inlined into world_draw, the
   standalone game's IWRAM had too little room left for the stack) */
static COLD void sectors_held(s32 reach, s32 keep, int cut)
{
    if (keep < reach)
        keep = reach;
    for (int a = 0; a < 2; a++) {
        s32 camera = a ? cam.pos.z : cam.pos.x, went = camera - (a ? vg_z : vg_x);
        u8 *h = held + 2 * a;
        int f, l, fw, lw;
        sector_range(camera, reach, &f, &l);
        if (HOLD_ON && !cut && h[0] < h[1]) {
            sector_range(camera, keep + SECTOR_HOLD, &fw, &lw);
            if (AHEAD_ON && went) {
                int fa, la;
                sector_range(camera, reach + AHEAD_OVER + SECTOR_HOLD, &fa, &la);
                if (went < 0)
                    fw = fa;
                else
                    lw = la;
            }
            if (h[0] < f && h[0] >= fw)
                f = h[0];
            if (h[1] - 1 > l && h[1] - 1 <= lw)
                l = h[1] - 1;
        }
        h[0] = f, h[1] = l + 1;
    }
    vg_x = cam.pos.x, vg_z = cam.pos.z;
}

/* the view the sectors are kept by (vg_drawn): as the view comes down, down KEEP_FALL a picture at most, and at most
   KEEP_OVER over it */
static COLD void kept_view(s32 view)
{
    s32 drawn = view;
    if (FALL_ON && view && vg_drawn > view) {
        drawn = vg_drawn - KEEP_FALL;
        if (drawn < view)
            drawn = view;
        if (drawn > view + KEEP_OVER)
            drawn = view + KEEP_OVER;
    }
    vg_drawn = drawn;
}

void world_draw(void)
{
    ax = v3(cam.m.r.x, cam.m.u.x, cam.m.f.x);
    ay = v3(cam.m.r.y, cam.m.u.y, cam.m.f.y);
    az = v3(cam.m.r.z, cam.m.u.z, cam.m.f.z);
#ifdef MERGE
    way_frame();
#endif
    s32 ccx = cam.pos.x >> 13, ccz = cam.pos.z >> 13;    /* camera sector */
    /* the reach goes by the camera's height over the ground round it: on Real Park's raised
       plaza, 6400 up, you are in the streets (the sky's view there cost 14 fps). That ground is
       the lowest in the 5 x 5 cells round the camera, eased: by the ground straight under it, a
       roof passing under the Arwing switched the reach and the ground's shade at the buildings'
       rhythm, a light and dark strobe over a quarter of the screen. (On foot it is the ground
       under you: the lowest round the camera took Isla Nublar's raised start for the street's
       height, and its view from the sky, 15.5 fps to 12) */
    s32 lo = view_floored ? view_floor : 0x7fffffff;
    for (int i = (cam.pos.x >> 10) - 2; i <= (cam.pos.x >> 10) + 2 && !view_floored; i++)
        for (int j = (cam.pos.z >> 10) - 2; j <= (cam.pos.z >> 10) + 2; j++) {
            s32 h = i < 0 || j < 0 || i >= CITY || j >= CITY ? 0 : world.cell[i * CITY + j].hi;
            if (h < lo) lo = h;
        }
    s32 dx = cam.pos.x - vg_x, dz = cam.pos.z - vg_z;
    if (dx > 4 * CELL || dx < -4 * CELL || dz > 4 * CELL || dz < -4 * CELL) {
        vg = lo;                                        /* (a cut: a new level, a teleport) */
        held[0] = held[1] = held[2] = held[3] = 0;
        vg_drawn = 0;
    }
    vg += (lo - vg) >> 3;
    int alt = cam.pos.y - vg;
    if (alt < 0) alt = 0;
    view_alt = alt;
    /* the ground's far shade by the camera's own height, which only climbing changes, and not
       back and forth on a hair; on foot, driving or parked by its height over the ground under
       you, eased slowly (Real Park's plaza, 6400 up, had the sky's shade on foot; a bounce of
       the gear on landing never takes it back and forth) */
    s32 ft = view_floored ? view_floor : 0;
    if (dx > 4 * CELL || dx < -4 * CELL || dz > 4 * CELL || dz < -4 * CELL)
        vg_floor = ft;
    vg_floor += (ft - vg_floor) >> 5;
    s32 sh = cam.pos.y - vg_floor;
    if (sh > 6400) vg_dw = 2;
    else if (sh < 5600) vg_dw = 0;
    if (vg_dark != vg_dw && !(++vg_tick & 3))
        vg_dark += vg_dark < vg_dw ? 1 : -1;            /* (a shade at a time, not at one go) */
    if (alt > 2800) vg_far = 1;
    else if (alt < 2200) vg_far = 0;
#ifdef MERGE
    ground.tab = world.ctex;
#endif

    /* the island the city stands on, as one big background polygon (from above it: under the
       street, down a road beneath a bridge, it would hang over the sky) */
    if (cam.pos.y > 0 && !pl_cover) {
        const s32 e = CITY * CELL;
#if defined(MERGE) && !defined(PS1)
        int nb = r_bg_count();
#endif
#if defined(MERGE) && !defined(PS1)
#ifdef SPD_AB
        if (tex_on && !(spd_off & 0x10000)) {
#elif defined(LOOK_ISLAND)
        if (tex_on) {
#endif
#ifdef LOOK_ISLAND
            /* The textured island's flat fallback is visible beyond the tile reach.
               Match the actual map's surfaces instead of a nearly black road band.
               Detailed ground, walls, and sector geometry are not changed.
               (r_ground: cut at the screen's sides exactly, not in 1/8 units) */
            r_ground(e, 0x100 | pl_island[world_grid], PT_FLOOR, &ground);
        } else
#endif
#endif
        {
            V3 q[4] = {r_cam_far(v3(0, 0, 0), 3), r_cam_far(v3(e, 0, 0), 3), r_cam_far(v3(e, 0, e), 3),
                       r_cam_far(v3(0, 0, e), 3)};
#ifdef MERGE
            if (tex_on)
                r_poly_tex(q, 4, 0x100 | pl_island[world_grid], 0, 1, PT_FLOOR, &ground);
            else
#endif
            r_poly(q, 4, COLOR(M_ROAD, 2, vg_dark), 0, 1);
        }
#if defined(MERGE) && !defined(PS1)
        if (r_bg_count() == nb + 1)
            r_bg_ground();                              /* (the sky's bands under it are not drawn) */
#endif
    }

    /* from the air you see more of each block, so look a little less far */
    int view = VIEW_CELLS * CELL - (alt < 3000 ? alt : 3000);
#ifdef STREET_CELLS
    /* (and out of the streets it opens up over a few hundred units, not all at once) */
    int sv = STREET_CELLS * CELL + (alt > 1500 ? (alt - 1500) << 2 : 0);
    if (sv < view)
        view = sv;
#endif
    view = view * draw_k >> 8;                          /* (GAME SETTINGS' draw distance) */
    if (view - vg_view > 384 || vg_view - view > 384)
        vg_view = view;                                 /* (a sector's worth of hair: no flicker) */
    view = vg_view;
    if (alt > 30000) view = 0;
    else if (pl_cover && alt > pl_on)
        view = alt >= PL_CITY_OFF ? 0 : view * (PL_CITY_OFF - alt) / (PL_CITY_OFF - pl_on);   /* (the patch is the city from up here: both are not drawn at once) */
    kept_view(view);
    /* (a sector is drawn when its middle is within view - 4096, so whole: with view_cut, when its near edge is within
       view, and each building then goes by its own distance) */
    int slack = view_cut ? 4096 : -4096, fs = far_fs;
    s32 reach = view;                                   /* (each building's, with view_cut) */
    int cut = view_cut, patch = 0;
    if (!view_cut && pl_cover && alt > pl_on && PATCH_CUT) {
        /* Under the planet's patch the city's own view shrinks to nothing (above): there it goes by building, out to
           as far as the sectors' middles would (view - 4096). A whole sector of 8 x 8 cells went at once, its
           buildings and its streets in their tiles over the patch's flat colours, and seen from over it, diving
           down onto a roof, that was the whole screen from one picture to the next */
        cut = patch = 1;
        slack = 0;
        reach = view - 4096;                            /* (and the trees with them) */
    }
#ifdef MERGE
    else if ((reach = world_even()) > 0) {
        /* on the ground by building (world_even): the sectors whose near side is within it, the trees with them */
        cut = patch = 1;
        slack = reach + 4096 - view;
    } else {
        reach = view;
    }
    s32 near = cut ? 0 : world_near(), sizef = cut ? 0 : world_size();
#else
    const s32 near = 0, sizef = 0;
#endif
    /* the sectors drawn in full below (or, cut, gone through by building), kept by sectors_held: the flat patches leave
       them out. (By sector alone the loop below has gone at least 4096 round, the camera's own sector) */
    s32 full = view + slack;
    if (view && !near && !sizef && full < 4096)
        full = 4096;
    sectors_held(full, vg_drawn + slack, cut);
    /* flat patches for distant sectors: only worth it from the air */
    if (vg_far && !pl_cover) {
        /* each sector's centre (and corner) in camera space, as r_cam_far gives them (>> 3 and
           >> 2), stepped by adds: (point - camera) >> shift moves 8192 >> shift a sector, and the
           dot products are summed before their >> 14 */
        int x0 = ccx - fs < 0 ? 0 : ccx - fs, x1 = ccx + fs > 15 ? 15 : ccx + fs;
        int z0 = ccz - fs < 0 ? 0 : ccz - fs, z1 = ccz + fs > 15 ? 15 : ccz + fs;
        const V3 r = cam.m.r, u = cam.m.u, f = cam.m.f;
        s32 dx = (x0 * 8192 + 4096 - cam.pos.x) >> 3, dy = (0 - cam.pos.y) >> 3, dz = (z0 * 8192 + 4096 - cam.pos.z) >> 3;
        s32 ex = (x0 * 8192 - cam.pos.x) >> 2, ey = (0 - cam.pos.y) >> 2, ez = (z0 * 8192 - cam.pos.z) >> 2;
        V3 c0 = v3(r.x * dx + r.y * dy + r.z * dz, u.x * dx + u.y * dy + u.z * dz, f.x * dx + f.y * dy + f.z * dz);
        V3 p0 = v3(r.x * ex + r.y * ey + r.z * ez, u.x * ex + u.y * ey + u.z * ez, f.x * ex + f.y * ey + f.z * ez);
#ifdef CITY_SPEED
        if (CITY_FAST(1u << 19)) {
            /* (the GBA: most sectors are road, or within the reach and drawn in full below. Those are passed over
               with as little as it takes: the reach test solved once for each axis, as sector_range does, and the
               steps along a row taken in far_sector, only for a sector that is a patch) */
            for (int sx = x0; sx <= x1; sx++, c0 = vadd(c0, v3(r.x << 10, u.x << 10, f.x << 10)),
                                              p0 = vadd(p0, v3(r.x << 11, u.x << 11, f.x << 11))) {
                int za = 16, zb = -1;                   /* (this row's sectors drawn in full: none) */
                if (sx >= held[0] && sx < held[1])
                    za = held[2], zb = held[3] - 1;
                const u16 *fp = &world.far[2 * (sx * 16 + z0)];
                for (int sz = z0; sz <= z1; sz++, fp += 2) {
                    int far = *fp, m = far & 0xff;
                    if (!m || m == M_ROAD || (sz >= za && sz <= zb))
                        continue;
                    far_sector(far, sz - z0, &c0, &p0);
                }
            }
        } else
#endif
        for (int sx = x0; sx <= x1; sx++, c0 = vadd(c0, v3(r.x << 10, u.x << 10, f.x << 10)),
                                          p0 = vadd(p0, v3(r.x << 11, u.x << 11, f.x << 11))) {
            V3 c = c0, p = p0;
            for (int sz = z0; sz <= z1; sz++, c = vadd(c, v3(r.z << 10, u.z << 10, f.z << 10)),
                                              p = vadd(p, v3(r.z << 11, u.z << 11, f.z << 11))) {
                int far = world.far[2 * (sx * 16 + sz)];
                int m = far & 0xff;
                if (!m || m == M_ROAD)
                    continue;                   /* the island polygon already looks like road */
                if (sx >= held[0] && sx < held[1] && sz >= held[2] && sz < held[3])
                    continue;                   /* (drawn in full below) */
                s32 cx = c.x >> 14, cy = c.y >> 14, cz = c.z >> 14;
                const s32 rad = 750;                    /* sector half diagonal / 8 */
                if (cz < -rad || FOCAL * cx - 121 * cz > rad * FRX || -FOCAL * cx - 121 * cz > rad * FRX ||
                    FOCAL * cy - 81 * cz > rad * FRY || -FOCAL * cy - 81 * cz > rad * FRY)
                    continue;
                draw_far(far, v3(p.x >> 14, p.y >> 14, p.z >> 14));
            }
        }
    }
    if (!view)
        return;
#ifdef MERGE
    int tree_detail = opt_tree_detail(); /* decode once, outside the object loop */
#else
    int tree_detail = SF_TREE_NORMAL;
#endif
    int x0, x1, z0, z1;
    s32 span = near + 4096 > view + slack ? near + 4096 : view + slack;
    if (sizef && span < view + 4096)
        span = view + 4096;                             /* (the sectors whose near side is within the reach: world_size) */
    sector_range(cam.pos.x, span, &x0, &x1);
    sector_range(cam.pos.z, span, &z0, &z1);
    if (held[0] < x0) x0 = held[0];                     /* (and the sectors kept, sectors_held) */
    if (held[1] - 1 > x1) x1 = held[1] - 1;
    if (held[2] < z0) z0 = held[2];
    if (held[3] - 1 > z1) z1 = held[3] - 1;
    for (unsigned i = 0; i < sizeof seen / sizeof seen[0]; i += 4)
        seen[i] = seen[i + 1] = seen[i + 2] = seen[i + 3] = 0;
    for (int sx = x0; sx <= x1; sx++)
        for (int sz = z0; sz <= z1; sz++) {
            V3 c = r_cam(v3(sx * 8192 + 4096, 1500, sz * 8192 + 4096));
            const s32 rad = 7000;
            if (c.z < -rad || FOCAL * c.x - 121 * c.z > rad * FRX || -FOCAL * c.x - 121 * c.z > rad * FRX ||
                FOCAL * c.y - 81 * c.z > rad * FRY || -FOCAL * c.y - 81 * c.z > rad * FRY)
                continue;
            int scut = cut, spatch = patch, ring = 0, past = 0;
            s32 sreach = reach;
            if (near || sizef) {
                /* (a sector past the reach by sector: only what is near, world_near, and the big buildings and ramps, world_size;
                   not its road's centre lines, which without their road under them, textures off, would hang in the
                   air) */
                if (sx < held[0] || sx >= held[1] || sz < held[2] || sz >= held[3])
                    scut = spatch = past = 1, sreach = near, ring = sizef != 0;
            }
            int s = sx * 16 + sz;
            const u16 *it = &world.item[world.sector[2 * s]];
            for (int k = world.sector[2 * s + 1]; k > 0; k--, it++) {
                int kind = *it >> 13, i = *it & 0x1fff;
                switch (kind) {
                case 0: {
                    /* (one call of draw_box, so that it stays inlined here: as a function of its own, its frame on top
                       of this one's took the stack too deep, and the game stopped as the city came up) */
                    int out;
#ifdef MERGE
                    if (ring) {
                        /* (a deck over open air by its top: a bridge or a gate high over a street is seen from afar) */
                        const Box *bx = &world.box[i];
                        out = size_out((const u8 *)bx, bx->base > 0 ? bx->h : bx->h - bx->base * 64, sreach, sizef, view);
                    } else
#endif
                        out = scut && item_out((const u8 *)&world.box[i], sreach);
                    if (!out && first_visit(i)) draw_box(&world.box[i]);
                    break;
                }
                case 1:
                    if (!(scut && item_out((const u8 *)&world.lot[i], sreach)) && first_visit(SEEN_LOT + i)) draw_lot(&world.lot[i]);
                    break;
                case 2: {
                    /* (one call of draw_ramp too) */
                    const Ramp *rp = &world.ramp[i];
                    int out;
#ifdef MERGE
                    if (ring)
                        out = size_out((const u8 *)rp, rp->h0 > rp->h1 ? rp->h0 : rp->h1, sreach, sizef, view);
                    else
#endif
                        out = scut && item_out((const u8 *)rp, sreach);
                    if (!out && first_visit(SEEN_RAMP + i)) draw_ramp(rp);
                    break;
                }
                case 4:
                    if (!past && first_visit(SEEN_LINE + i)) draw_line(&world.line[i]);
                    break;
                case 5:
                    if (!(spatch && tree_out(&world.tree[i], sreach)) && first_visit(SEEN_TREE + i)) draw_tree(&world.tree[i], tree_detail);
                    break;
                }
            }
        }
    for (int i = 0; i < world.nloop && i < 4; i++) {
        const Loop *lp = &world.loop[i];
        s32 dx = lp->x - cam.pos.x, dz = lp->z - cam.pos.z;
        if (dx > -view && dx < view && dz > -view && dz < view)
            draw_loop(i);
    }
}
