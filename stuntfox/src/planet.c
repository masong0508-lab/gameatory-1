/* The planet under the map: see planet.h.

   The geometry. Under the camera the world is a plane (the streets). Higher up that plane curves away:
   a sphere of radius Re, tangent to it under the camera, centred (cam.x, -Re, cam.z). Re falls from
   infinity (flat, the city as it always was) to 5 << 16 units as the camera climbs from PL_LO to PL_HI, along a
   smooth step, so the curve comes in gradually and the picture never jumps. With u = alt / Re, the
   tangent rays (the limb) leave the nadir at an angle a with sin a = 1 / (1 + u), and an atmosphere
   of height PL_HA reaches out to sin a2 = (1 + u * PL_HA / alt) / (1 + u). The rings are polygons of
   directions (their length does not matter to the projection) round the camera's nadir. */
#include "planet.h"
#include "render.h"
#include "world.h"
#include "physics.h"
#include "settings.h"

#define PL_LO 2500                 /* the curve starts to come in */
#define PL_HI 17500                /* ... and is all there */
#define PL_HA 14000                /* the atmosphere's height */
#define NRING 24
#define ALT_B 8000                 /* below this the limb is a straight edge, one more band of the sky's: the curve in it is a few pixels */
enum { K_NONE, K_BANDS, K_HEMI, K_RINGS };   /* the sky and planet: bands only; the sky's bands down to the horizon, the disc over them
                                                (the atmosphere's cone is a hemisphere while PL_HA is not under us); the full rings */

u8 pl_cover, pl_hide, pl_night;
u16 pl_on;                         /* this map's cover height (pl_set) */
/* By night the air's ring (by day pl_ring's first, a pale blue between the sky and the disc) is the deep blue the night sky
   meets space with (space.c: sky_ramp[sky_space[4]], 0,3,18 in the night palette): a faint glow over the night sky's own
   horizon (0,2,15) low down, and no ring of day's blue round the planet from space. */
#define RING_NIGHT 202

typedef struct { s16 ca, sa; u16 col; } Layer;
/* what one frame's planet needs, from pl_begin to pl_draw: in the polygon pool (r_scratch), not in the keep, which is nearly full */
typedef struct {
    V3 nd, e1, e2;                 /* the world's down, x and z axes in camera space (1.14) */
    Layer lay[2];
    u8 kind, full;                 /* how the sky and planet are drawn (K_*); 0 / 1 / 2: the screen is not / is wholly inside the disc's / the atmosphere's cone */
    s16 dip;                       /* K_BANDS: the limb's sine of dip (1.14), an edge a little over its middle's */
    s32 alt, kq, qmax;             /* the height; the sag's factor (below); the farthest ground drawn, squared (units / 32) */
    s32 dmax;                      /* ... and not squared (units) */
} Fr;
static Fr *fr;
/* (Fields only the GBA game uses go last: the compiler splits this struct into one variable per field it uses (pl.0, pl.1, ...),
   and the PS1 disc keeps its native code's pieces at the GBA build's addresses by those names, so the fields both use must come
   first, in the same order, or the PS1 build stops: ps1/merged/place.py "bigger than its GBA twin".) */
static struct {
    u8 cover;                      /* the patch stands in for the island (with a hair of hysteresis) */
    u32 t;                         /* frames, for the clouds' drift */
    u8 skip;                       /* pl_draw to patch, for the one patch that follows: Lat's skip (GBA only) */
} pl;

static u8 map_now;

extern const u32 rtab[2048];       /* 2^31 / (2048 + i) (tables.c) */
extern const u8 pl_col[11][9][8], pl_ring[11][6], pl_sur[11][25], pl_cld[11][24], pl_rect[][4];
extern const s16 pl_sun[11][3];
extern const s8 pl_jit[11][72];
extern const u16 pl_sb[11][4][65];

extern u8 sp_map;                  /* (space.c: the level's map, for the station) */
void pl_set(int map)
{
    sp_map = map_now = map;
    pl_on = map == 9 ? 10000 : PL_COVER_ON;
}

/* A ring of NRING corners round the nadir (v is used up), queued as one polygon.
   A corner outside the view's side with both its neighbours is left out: what is cut from the polygon is
   the same without it (the long edge stays outside that plane too), and the rest is far less to clip.
   What is left is mostly few enough for r_poly, which runs from fast RAM */
static void ring_put(V3 *v, int color)
{
    u8 oc[NPOLYN];
    const s32 fl = FOCAL;
    int all = 0x1f;
    for (int i = 0; i < NRING; i++)
        all &= oc[i] = r_ocode(&v[i], fl);
    if (all)
        return;                                   /* (all of it outside one plane) */
    int n = 1, last = 0;
    for (int i = 1; i < NRING; i++) {
        if (i < NRING - 1 && (oc[last] & oc[i] & oc[i + 1]))
            continue;
        oc[n] = oc[i];
        v[n++] = v[i];
        last = i;
    }
    if (n < 10)
        r_poly(v, n, color, 0, 1);
    else
        r_polyn(v, oc, n, color, 1);
}

/* camera-space directions that leave the nadir at the cone (ca = cos, sa = sin of its half angle) */
static void ring(const Layer *l)
{
    V3 v[NPOLYN];                                   /* (the kept corners are packed down in it, and r_polyn cuts in it: the stack is short here) */
    s32 k = l->sa * 16525 >> 14;                  /* (the polygon's sides, not its corners, are on the cone) */
    V3 b = vscale(fr->nd, l->ca), p = vscale(fr->e1, k), q = vscale(fr->e2, k);
    const s32 H = NRING / 2;
    for (int i = 0; i < H; i++) {                 /* (the far half of the ring mirrors the near half through b) */
        s32 c = fcos(i * (ANG_TURN / NRING)), s = fsin(i * (ANG_TURN / NRING));
        s32 ux = (p.x * c + q.x * s) >> 14, uy = (p.y * c + q.y * s) >> 14, uz = (p.z * c + q.z * s) >> 14;
        v[i] = v3(b.x + ux, b.y + uy, b.z + uz);
        v[i + H] = v3(b.x - ux, b.y - uy, b.z - uz);
    }
    ring_put(v, 0x100 | l->col);
}

/* is the whole screen inside the cone? (its four corner rays are) */
static int covers(const V3 *nd, s16 ca)
{
    s32 f = FOCAL, len = (s32)isqrt(120 * 120 + 80 * 80 + f * f);
    s32 lim = (ca + 300) * len;
    for (int i = 0; i < 4; i++) {
        s32 x = i & 1 ? 120 : -120, y = i & 2 ? 80 : -80;
        if (nd->x * x + nd->y * y + nd->z * f < lim)
            return 0;
    }
    return 1;
}

int pl_begin(s32 alt)
{
    fr = 0;
    pl_cover = 0;
    if (pl_hide || !opt_planet)
        return 0;
    if (alt < pl_on - (PL_COVER_ON - PL_COVER_OFF))
        pl.cover = 0;
    else if (alt >= pl_on)
        pl.cover = 1;
    pl_cover = pl.cover;                                    /* (also looking away: nothing of the ground is in view then) */
    s32 x = alt <= PL_LO ? 0 : alt >= PL_HI ? 1024 : (alt - PL_LO) * 1024 / (PL_HI - PL_LO);
    s32 w = (s32)((u32)x * x * (3072 - 2 * x) >> 20);       /* how far the curve is in, 0 .. 1024: a smooth step */
    if (w < 12)
        return 0;                                           /* (a degree of dip: the city hides it) */
    s32 U = alt * w / 5120, UH = PL_HA * w / 5120;
    if (U > 25000) U = 25000;                               /* (U * (131072 + U) below must fit 32 bits) */
    s32 sa = (1 << 30) / (65536 + U);                       /* sin of the limb's angle from the nadir, 1.14 */
    s32 ca = (s32)((u32)isqrt((u32)U * (131072 + U)) * sa >> 16);
    s32 sa2 = (sa * (65536 + UH)) >> 16, ca2 = 0;
    if (sa2 >= ONE)
        sa2 = ONE;
    else
        ca2 = (s32)isqrt(ONE * ONE - sa2 * sa2);
    V3 nd = v3(-cam.m.r.y, -cam.m.u.y, -cam.m.f.y);
    /* in sight at all? the nadir is within the atmosphere's angle plus the view's half diagonal (47 degrees) of the way we look */
    if (nd.z < (ca2 * 11174 - sa2 * 11983) >> 14)
        return 0;
    Fr *f = r_scratch(sizeof *f);
    if (!f) {
        pl_cover = 0;                                       /* (the pool is full: the flat sky and the island, as ever) */
        return 0;
    }
    f->alt = alt;
    f->nd = nd;
    f->e1 = v3(cam.m.r.x, cam.m.u.x, cam.m.f.x);
    f->e2 = v3(cam.m.r.z, cam.m.u.z, cam.m.f.z);
    const u8 *rc = pl_ring[map_now];
    f->lay[0] = (Layer){ca2, sa2, pl_night ? RING_NIGHT : rc[0]};
    f->lay[1] = (Layer){ca, sa, rc[2]};
    f->full = covers(&nd, ca) ? 1 : alt > PL_HA && covers(&nd, ca2) ? 2 : 0;
    f->kind = alt < ALT_B ? K_BANDS : alt <= PL_HA ? K_HEMI : K_RINGS;
    f->dip = ca * 18350 >> 14;                              /* (the edge's pixels are farther than the middle's: 1.12 of the sine) */
    if (pl.cover) {
        /* the ground: sag = d^2 / 2 Re, in units of 1024 squared; the horizon it ends at, a little short of the limb */
        f->kq = U * 4096 / alt;
        s32 dt = (alt * (s32)isqrt((u32)((131072 << 8) / U)) >> 4) * 15 >> 4;
        f->dmax = dt * 15 >> 4;
        f->qmax = (dt >> 5) * (dt >> 5);
    }
    fr = f;
    return 1;
}

/* what drawing the ground needs, copied to the stack (the fast RAM) from the frame's record and the camera */
typedef struct { V3 e1, nd, e2; s32 alt, kq, qmax, dmax, cx, cz, t1; const s16 *sun; } Ctx;

/* the horizon the ground's tiles are cut by, in units of 32 from the nadir: just outside qmax */
static s32 pl_radius(s32 qmax)
{
    return (((s32)isqrt(qmax) * 16530 + ONE - 1) >> 14) + 2;     /* two grid units cover integer trig/sqrt rounding */
}

static void groundv(const Ctx *c, V3 *o, s32 dx, s32 dz, s32 q, s32 lift)
{
    s32 h = c->alt - lift + (((q >> 9) * c->kq) >> 10);
    dx >>= 3, dz >>= 3, h >>= 3;
    o->x = (c->e1.x * dx + c->nd.x * h + c->e2.x * dz) >> 14;
    o->y = (c->e1.y * dx + c->nd.y * h + c->e2.y * dz) >> 14;
    o->z = (c->e1.z * dx + c->nd.z * h + c->e2.z * dz) >> 14;
}

/* A point (units) in camera space, its height a little over the ground (lift).
   Clouds retain the radial horizon clamp; terrain footprints are clipped below. 1: it was clamped. */
static int gv(const Ctx *c, V3 *o, s32 X, s32 Z, s32 lift)
{
    s32 dx = X - c->cx, dz = Z - c->cz;
    s32 q = (dx >> 5) * (dx >> 5) + (dz >> 5) * (dz >> 5);
    int cl = 0;
    if (q > c->qmax) {
        /* (a length from the larger and smaller sides: a few percent out, and no root to take) */
        s32 ax = dx < 0 ? -dx : dx, az = dz < 0 ? -dz : dz, d = ax > az ? ax + (az >> 2) + (az >> 3) : az + (ax >> 2) + (ax >> 3);
        /* f = (dmax / 32) << 12 / (d / 32), by the reciprocal table (a division is a slow BIOS call) */
        u32 zn = (u32)(d >> 5) | 1;
        int e = 0;
        while (zn < 2048) zn <<= 1, e++;
        while (zn >= 4096) zn >>= 1, e--;
        s32 f = ((c->dmax >> 5) * (s32)(rtab[zn - 2048] >> 5)) >> (14 - e);
        dx = ((dx >> 4) * f) >> 8;
        dz = ((dz >> 4) * f) >> 8;
        q = c->qmax;
        cl = 1;
    }
    groundv(c, o, dx, dz, q, lift);
    return cl;
}

#ifndef PS1
/* The disc over a patch, out to the ground's own horizon: the ring the ground's tiles are cut by (horizon_quad's: the
   same corners on the ground, lifted the same way, so the same points on screen), `radius` out, as one polygon in the
   disc's colour. Every tile of the ground is cut by this ring and flat between corners that stand on the ground, so
   it lies inside it but for a hair: a corner of a tile near the horizon, between two of the ring's corners, stands a
   pixel or two over the ring's straight side. With it under them, tiles in the disc's own colour paint what it has
   painted, and are left out (surround, lq_skip): the far ground is in that colour, half of what is in view from high
   up. What differs from the sphere's disc with every tile over it is at the rim alone: those hairs, where the tiles
   left out reached it; and past the tiles' reach the rim is the ground's horizon, not the sphere's (a pixel or two
   farther out, as it is where the tiles reach). */
static void ground_ring(const Ctx *c, s32 radius, int color)
{
    V3 v[NPOLYN];
    for (int i = 0; i < NRING; i++) {
        int a = i * (ANG_TURN / NRING);
        s32 x = (s16)((radius * fcos(a)) >> 14), z = (s16)((radius * fsin(a)) >> 14);
        groundv(c, &v[i], x * 32, z * 32, x * x + z * z, 0);
    }
    ring_put(v, color);
}
#endif

/* the row of colours for ground at (X, Z), q its squared distance (units / 32) from the camera: by how hazy it is, 0 under
   us .. 2 where the patch gives out (t1: about three heights out), and by the sun, day, dusk (45 cells wide) and night, past a line over the planet */
static int row(const Ctx *c, s32 X, s32 Z, s32 q)
{
    s32 d = ((((X >> 10) - 64) * c->sun[0] + ((Z >> 10) - 64) * c->sun[1]) >> 7) - c->sun[2];
    return (q * 2 < c->t1 ? (q * 6 < c->t1 ? 0 : 1) : 2) + (d < 0 ? 0 : d < 45 ? 3 : 6);
}

/* Ground footprints relative to the camera, in units of 32. The map and its
   surrounding tiles fit s16. A horizon-crossing footprint is intersected with
   a 24-sided horizon, then fanned around an interior point: all four corners
   may be outside while an edge, or even the camera's nadir, is still inside.
   The boundary is just outside qmax (still short of the physical limb), so no
   in-range ground is cut away. Unlike radial clamping, this preserves each
   tile's edges and cannot fold a narrow visible strip back over itself. */
typedef struct { s16 x, z; } Ground2;
#define GROUND_N 32                              /* 24 horizon corners + at most four footprint cuts */
typedef struct { Ground2 p[2][GROUND_N]; s32 radius; } Horizon;

typedef struct {
    s16 pc[3], pr[3];               /* column and row contributions to camera-space position */
    s16 ar, al, br, bl;             /* column and row contributions to the right and left view planes */
    u16 qx, qz;                     /* squared distance along each axis, in units / 32 squared / 512 */
} GridLine;

#define HIGH_PATCH 22000
typedef struct {
    GridLine line[9];               /* high-altitude rectangles use only the 16-cell lines */
    s16 at[9], ab[9], bt[9], bb[9]; /* column and row contributions to the top and bottom view planes */
    Ground2 ring[NRING];            /* immutable after the first horizon-crossing footprint */
    s16 rbox[4];                    /* the ring's box: least and greatest x, then z */
    int ready;
} HighGrid;

typedef struct {
    const Ctx *c;
    GridLine *line;
    s32 qm, t1;
    u32 ux, uz;                     /* which lines have visible blocks within reach */
    Horizon h;
    union {
        GridLine low[17];           /* 8-cell steps for the detailed ground */
        HighGrid high;
    } grid;
#ifndef PS1
    /* tiles in the disc's own colour, left out (surround, lq_skip) */
    u16 dirty[16];                  /* a bit for each square of the map's lattice that a tile in another colour may lie on */
    u16 dcol;                       /* the disc's colour */
    u8 skip;                        /* the disc's colour is under all the ground in view (pl_draw) */
#endif
} Lat;

/* r_scratch retains this allocation until the foreground has also been drawn.
   Both grids fit the original patch reservation, including on the 32-bit target. */
_Static_assert(sizeof(HighGrid) <= sizeof(((Lat *)0)->grid.low), "high grid exceeds low grid");
#ifdef PS1
_Static_assert(sizeof(void *) != 4 || sizeof(Lat) == 692, "planet patch pool budget");
#else
_Static_assert(sizeof(void *) != 4 || sizeof(Lat) == 728, "planet patch pool budget");
#endif

static inline void lattice_v(const Lat *L, V3 *o, int i, int j)
{
    o->x = L->line[i].pc[0] + L->line[j].pr[0];
    o->y = L->line[i].pc[1] + L->line[j].pr[1];
    o->z = L->line[i].pc[2] + L->line[j].pr[2];
}

static void horizon_v(const Ctx *c, const Lat *L, V3 *o, Ground2 p)
{
    if (L) {
        /* Original 16-cell corners use the same rounded column and row
           vectors as the adjacent cells that do not reach the horizon. */
        int x = p.x - (-c->cx >> 5), z = p.z - (-c->cz >> 5);
        if (!((x | z) & 511)) {
            lattice_v(L, o, x >> 9, z >> 9);
            return;
        }
    }
    groundv(c, o, p.x * 32, p.z * 32, p.x * p.x + p.z * p.z, 0);
}

#ifdef SPD_AB
extern u32 spd_off;                 /* (render.c: an A/B build's bits that turn speedups off, to check them by) */
extern u32 spd_off2;                /* (2048: the patch's 8-cell blocks only from PL_CITY_OFF up, as before) */
#endif

static Ground2 ground_cut(Ground2 a, Ground2 b, s32 da, s32 db)
{
    /* halved till both are within +-262143: four at a time while three would not do (x >> 4 is (x >> 3) >> 1) */
    while ((da >> 3) > 262143 || (da >> 3) < -262143 || (db >> 3) > 262143 || (db >> 3) < -262143)
        da >>= 4, db >>= 4;
    while (da > 262143 || da < -262143 || db > 262143 || db < -262143)
        da >>= 1, db >>= 1;
    s32 na = da < 0 ? -da : da, nb = db < 0 ? -db : db;
    s32 t = (s32)r_cut12(na, na + nb);
    Ground2 p = {a.x + (((b.x - a.x) * t) >> 12), a.z + (((b.z - a.z) * t) >> 12)};
    return p;
}

static s32 ground_side(Ground2 p, Ground2 a, Ground2 b)
{
    return (b.x - a.x) * (p.z - a.z) - (b.z - a.z) * (p.x - a.x);
}

/* Clip *in (*n corners) by the count planes (each from its corner to the next): horizon_quad's cut of a footprint by
   the horizon, or of the horizon by a footprint, into h's two lists by turns.
   bx0..bz1, the corners' box: every cut lands between its edge's ends, so the corners of each pass stay in it. Where all of it
   is on the inside of a plane, so is every corner, and that pass would only copy them: it is left out. (Only with
   everything inside +-16383: then no side wraps, and its least over the box is at the one corner tried.) */
static void hq_clip(Horizon *h, const Ground2 **pin, int *pn, const Ground2 *planes, int count, int lattice,
                    s32 bx0, s32 bx1, s32 bz0, s32 bz1)
{
    const Ground2 *in = *pin;
    int n = *pn;
    s32 big = 0;
    for (int k = 0; k < count; k++)
        big |= (planes[k].x + 16383) | (16383 - planes[k].x) | (planes[k].z + 16383) | (16383 - planes[k].z);
    big |= (bx0 + 16383) | (16383 - bx1) | (bz0 + 16383) | (16383 - bz1);
    for (int k = 0; k < count && n >= 3; k++) {
        Ground2 a = planes[k], b = planes[k + 1 == count ? 0 : k + 1], prev = in[n - 1];
        if (big >= 0) {
            Ground2 w = {b.z < a.z ? bx0 : bx1, b.x < a.x ? bz1 : bz0};   /* (the box's corner least inside) */
            if (ground_side(w, a, b) >= 0)
                continue;
        }
        Ground2 *out = in == h->p[0] ? h->p[1] : h->p[0];
        s32 da = ground_side(prev, a, b);
        int m = 0;
        for (int i = 0; i < n; i++) {
            Ground2 next = in[i];
            s32 db = ground_side(next, a, b);
            if ((da >= 0) != (db >= 0)) {
                /* Start a lattice cut at its inside endpoint on both sides
                   of the shared edge, so fixed-point rounding agrees. */
                out[m++] = lattice && da < 0 ? ground_cut(next, prev, db, da)
                                      : ground_cut(prev, next, da, db);
            }
            if (db >= 0)
                out[m++] = next;
            prev = next, da = db;
        }
        in = out, n = m;
    }
    *pin = in, *pn = n;
}

/* Would poly() leave out every triangle of the fan a footprint off the lattice (box x0..x1, z0..z1) gives? Its corners
   lie in the box and in the horizon's (r: the ring's corners, and every cut falls between two corners; give each box
   four units for a cut's rounding), the fan's middle among them; their heights, h(q) for q their X^2 + Z^2, between
   the nearest point's and the farthest's (h grows with q). groundv makes each point (E u) >> 14 of u = (4 X, h >> 3,
   4 Z): a unit or less under the exact one along each axis. So a view plane, a . o < k, that all eight corners of that
   box in u are outside of by the sum of |a| or more has every point of the fan outside it, and poly() culls each
   triangle whole. */
static int hq_hidden(const Ctx *c, s32 x0, s32 x1, s32 z0, s32 z1, s32 r)
{
    r += 4, x0 -= 4, x1 += 4, z0 -= 4, z1 += 4;
    if (x0 < -r) x0 = -r;
    if (x1 > r) x1 = r;
    if (z0 < -r) z0 = -r;
    if (z1 > r) z1 = r;
    if (x0 > x1 || z0 > z1)
        return 0;
    s32 nx = x0 > 0 ? x0 : x1 < 0 ? -x1 : 0, nz = z0 > 0 ? z0 : z1 < 0 ? -z1 : 0;
    s32 fx = -x0 > x1 ? -x0 : x1, fz = -z0 > z1 ? -z0 : z1;
    s32 h0 = (c->alt + ((((nx * nx + nz * nz) >> 9) * c->kq) >> 10)) >> 3;
    s32 h1 = (c->alt + ((((fx * fx + fz * fz) >> 9) * c->kq) >> 10)) >> 3;
    const s32 fl = focal, m1 = fl + 121, m2 = fl + 81;
    /* each corner's E u before the shift: the first corner's, plus a step along x, along z and in height for the
       others (the same whole numbers as each corner's own products: every partial sum is a corner's, and fits) */
    s32 X = x0 * 4, Z = z0 * 4, dX = (x1 - x0) * 4, dZ = (z1 - z0) * 4, dH = h1 - h0;
    s32 sx = c->e1.x * X + c->nd.x * h0 + c->e2.x * Z, ax = c->e1.x * dX, bx = c->e2.x * dZ, hx = c->nd.x * dH;
    s32 sy = c->e1.y * X + c->nd.y * h0 + c->e2.y * Z, ay = c->e1.y * dX, by = c->e2.y * dZ, hy = c->nd.y * dH;
    s32 sz = c->e1.z * X + c->nd.z * h0 + c->e2.z * Z, az = c->e1.z * dX, bz = c->e2.z * dZ, hz = c->nd.z * dH;
    int all = 0x1f;
    for (int k = 0; k < 8 && all; k++) {
        s32 ox = (sx + (k & 1 ? ax : 0) + (k & 2 ? bx : 0) + (k & 4 ? hx : 0)) >> 14;
        s32 oy = (sy + (k & 1 ? ay : 0) + (k & 2 ? by : 0) + (k & 4 ? hy : 0)) >> 14;
        s32 oz = (sz + (k & 1 ? az : 0) + (k & 2 ? bz : 0) + (k & 4 ? hz : 0)) >> 14;
        s32 zx = oz * 121, zy = oz * 81, x = ox * fl, y = oy * fl;
        all &= (oz - NEAR <= -1) | (zx - x <= -m1) << 1 | (zx + x <= -m1) << 2 | (zy - y <= -m2) << 3 |
               (zy + y <= -m2) << 4;
    }
    return all != 0;
}

/* (1: its fan went to the renderer; 0: none of it is in reach or in view) */
static int horizon_quad(Lat *L, const Ground2 *q, int color, int lattice)
{
    const Ctx *c = L->c;
    Horizon *h = &L->h;
    s32 x0 = q[0].x, x1 = x0, z0 = q[0].z, z1 = z0;
    for (int i = 1; i < 4; i++) {
        if (q[i].x < x0) x0 = q[i].x;
        if (q[i].x > x1) x1 = q[i].x;
        if (q[i].z < z0) z0 = q[i].z;
        if (q[i].z > z1) z1 = q[i].z;
    }
    s32 dx = x0 > 0 ? x0 : x1 < 0 ? -x1 : 0, dz = z0 > 0 ? z0 : z1 < 0 ? -z1 : 0;
    if (dx * dx + dz * dz > h->radius * h->radius)
        return 0;                                  /* a lower bound for the whole footprint, not its corners */
#ifdef SPD_AB
    if (!(spd_off & 8))
#endif
    if (!lattice && hq_hidden(c, x0, x1, z0, z1, h->radius))
        return 0;                                  /* (none of it in view: what follows would draw nothing) */
    /* Low ground clips a fresh ring from p[1] into p[0], as in the original
       patch. High ground has spare space for a shared ring outside both buffers. */
    HighGrid *high = c->alt >= HIGH_PATCH ? &L->grid.high : 0;
    Ground2 *ring = high ? high->ring : h->p[1];
    s32 rx0, rx1, rz0, rz1;                      /* (the ring's box, for the clip) */
    if (!high || !high->ready) {
        rx0 = rz0 = 32767, rx1 = rz1 = -32768;
        for (int i = 0; i < NRING; i++) {
            int a = i * (ANG_TURN / NRING);
            ring[i] = (Ground2){(h->radius * fcos(a)) >> 14, (h->radius * fsin(a)) >> 14};
            if (ring[i].x < rx0) rx0 = ring[i].x;
            if (ring[i].x > rx1) rx1 = ring[i].x;
            if (ring[i].z < rz0) rz0 = ring[i].z;
            if (ring[i].z > rz1) rz1 = ring[i].z;
        }
        if (high)
            high->ready = 1, high->rbox[0] = rx0, high->rbox[1] = rx1, high->rbox[2] = rz0, high->rbox[3] = rz1;
    } else
        rx0 = high->rbox[0], rx1 = high->rbox[1], rz0 = high->rbox[2], rz1 = high->rbox[3];
    /* Adjacent lattice cells cut their common edge against the same horizon
       planes in the same order. Other footprints clip the ring as before. */
    const Ground2 *in = lattice ? q : ring;
    const Ground2 *planes = lattice ? ring : q;
    int n = lattice ? 4 : NRING, count = lattice ? NRING : 4;
#ifdef SPD_AB
    if (spd_off & 4) {                           /* A/B: the clip as it was, to check the one below by */
        for (int k = 0; k < count && n >= 3; k++) {
            Ground2 *out = h->p[k & 1];
            Ground2 a = planes[k], b = planes[k + 1 == count ? 0 : k + 1], prev = in[n - 1];
            s32 da = ground_side(prev, a, b);
            int m = 0;
            for (int i = 0; i < n; i++) {
                Ground2 next = in[i];
                s32 db = ground_side(next, a, b);
                if ((da >= 0) != (db >= 0))
                    out[m++] = lattice && da < 0 ? ground_cut(next, prev, db, da) : ground_cut(prev, next, da, db);
                if (db >= 0)
                    out[m++] = next;
                prev = next, da = db;
            }
            in = out, n = m;
        }
    } else
#endif
    if (lattice)
        hq_clip(h, &in, &n, planes, count, 1, x0, x1, z0, z1);
    else
        hq_clip(h, &in, &n, planes, count, 0, rx0, rx1, rz0, rz1);
    if (n < 3)
        return 0;
    s32 sx = 0, sz = 0;
    for (int i = 0; i < n; i++)
        sx += in[i].x, sz += in[i].z;
    sx = fdiv(sx, n), sz = fdiv(sz, n);
    V3 v[3];
    groundv(c, &v[0], sx * 32, sz * 32, sx * sx + sz * sz, 0);
    horizon_v(c, lattice ? L : 0, &v[1], in[n - 1]);
    for (int i = 0; i < n; i++) {
        horizon_v(c, lattice ? L : 0, &v[2], in[i]);
        r_poly(v, 3, color, 0, 1);
        v[1] = v[2];
    }
    return 1;
}

/* Mode 2 fills the compact 16-cell grid. On the 8-cell grid, compute vectors
   only within reach, skipping the middle lines for coarse blocks in mode 1. */
static void lat(Lat *L, const Ctx *c, int mode)
{
    L->c = c;
    L->qm = c->qmax >> 9;
    L->t1 = c->t1 >> 9;
    L->ux = L->uz = mode == 2 ? 0x1ff : 0;
    const s32 fl = FOCAL;
    const int count = mode == 2 ? 9 : 17, shift = mode == 2 ? 14 : 13;
    for (int k = 0; k < count; k++) {
        s32 dx = (k << shift) - c->cx, dz = (k << shift) - c->cz;
        u32 qx = (u32)((dx >> 5) * (dx >> 5)) >> 9, qz = (u32)((dz >> 5) * (dz >> 5)) >> 9;
        L->line[k].qx = qx > 65535 ? 65535 : qx;
        L->line[k].qz = qz > 65535 ? 65535 : qz;
        if (mode != 2 && (k & 1)) {                                   /* (a square's middle line: its distance is the sum of the two) */
            u32 mk = mode ? 5u : 7u;
            if (qx < L->t1)
                L->ux |= mk << (k - 1);
            if (qz < L->t1)
                L->uz |= mk << (k - 1);
        }
    }
    for (int k = 0; k < count; k += mode == 1 ? 2 : 1) {
        GridLine *line = &L->line[k];
        if (L->ux >> k & 1) {
            s32 dx = (k << shift) - c->cx;
            u32 qx = (u32)((dx >> 5) * (dx >> 5)) >> 9;
            s32 hx = (s32)(qx * c->kq >> 10) >> 3;
            dx >>= 3;
            line->pc[0] = (c->e1.x * dx + c->nd.x * hx) >> 14;
            line->pc[1] = (c->e1.y * dx + c->nd.y * hx) >> 14;
            line->pc[2] = (c->e1.z * dx + c->nd.z * hx) >> 14;
            line->ar = (121 * line->pc[2] - fl * line->pc[0]) >> 8;
            line->al = (121 * line->pc[2] + fl * line->pc[0]) >> 8;
        }
        if (L->uz >> k & 1) {
            s32 dz = (k << shift) - c->cz;
            u32 qz = (u32)((dz >> 5) * (dz >> 5)) >> 9;
            s32 hz = ((s32)(qz * c->kq >> 10) + c->alt) >> 3;
            dz >>= 3;
            line->pr[0] = (c->e2.x * dz + c->nd.x * hz) >> 14;
            line->pr[1] = (c->e2.y * dz + c->nd.y * hz) >> 14;
            line->pr[2] = (c->e2.z * dz + c->nd.z * hz) >> 14;
            line->br = (121 * line->pr[2] - fl * line->pr[0]) >> 8;
            line->bl = (121 * line->pr[2] + fl * line->pr[0]) >> 8;
        }
    }
}

static inline s32 mx(s32 a, s32 b) { return a > b ? a : b; }

/* Is the rectangle of the lattice (i0, j0) .. (i1, j1) wholly behind us or out at the view's right or left? Only
   judged where none of it is near the horizon: the clipped footprint is not described by these corner sums. */
static inline int off(const Lat *L, int i0, int j0, int i1, int j1)
{
    if (mx(L->line[i0].qx, L->line[i1].qx) + mx(L->line[j0].qz, L->line[j1].qz) > L->qm)
        return 0;
    return mx(L->line[i0].pc[2], L->line[i1].pc[2]) + mx(L->line[j0].pr[2], L->line[j1].pr[2]) < NEAR ||
           mx(L->line[i0].ar, L->line[i1].ar) + mx(L->line[j0].br, L->line[j1].br) < -2 ||
           mx(L->line[i0].al, L->line[i1].al) + mx(L->line[j0].bl, L->line[j1].bl) < -2;
}

/* r3 records the rectangle's terrain class (bits 0-2) and sunlight band.
   Pick its haze from the original corners even when it spans several cells. */
static inline int lq_color(const Lat *L, int m, int i0, int j0, int i1, int j1, int r3)
{
    s32 q = (L->line[i0].qx + L->line[i1].qx + L->line[j0].qz + L->line[j1].qz) >> 1;
    return 0x100 | pl_col[m][(q * 2 < L->t1 ? (q * 6 < L->t1 ? 0 : 1) : 2) + 3 * (r3 >> 3)][r3 & 7];
}

#ifndef PS1
#ifdef SPD_AB
extern u16 spd_cnt[8];              /* (render.c: an A/B build's counts) */
#define CNT(k) (spd_cnt[k]++)
#else
#define CNT(k) ((void)0)
#endif
/* Tiles in the disc's own colour are left out where the disc is under the ground (Lat's skip) and nothing in another
   colour lies between: they would paint what is painted. The far ground is in that colour (the haze has taken its
   own), so from high up that is half of what is in view.
   What may lie between is a tile drawn earlier, in another colour. Tiles are flat between corners that stand on the
   curved ground, so a ray from us to a point of a tile meets the ground first: the tile is seen where the ground
   between that point and the nadir is, from the point itself to no nearer the nadir than 1 / (1 + (r / D)^2) of the
   way out, r the horizon ring's radius and D the tangent distance: more than half, as r is 0.946 D (the sums are in
   tests/build/test_planet_disc.py).
   - A tile of the map, 16 cells or less, is seen within less than a square of the lattice toward the nadir of its
     own squares, at any height the patch is drawn from: two of them whose squares are not neighbours share no pixel.
     One in another colour marks its squares (dirty), and one in the disc's colour is left out only with no mark on
     its own squares or on a neighbour of them.
   - A tile round the map, 128 cells, is seen far under the map: one in another colour that is drawn marks the squares
     it may be seen on (surround_mark). */

/* A tile round the map (corners X, Z in units) has been drawn in another colour than the disc's: mark the squares of
   the map's lattice that it may be seen on. That is its footprint drawn in toward the nadir by a factor of 1/2 to 1
   (above): the boxes of its corners at factors k / 8 and (k + 1) / 8, k = 4 .. 7, each pair's own box. */
static void surround_mark(Lat *L, const s32 *X, const s32 *Z)
{
    const Ctx *c = L->c;
    const int shift = c->alt >= HIGH_PATCH ? 14 : 13;
    s32 x0 = X[0], x1 = x0, z0 = Z[0], z1 = z0;
    for (int k = 1; k < 4; k++) {
        if (X[k] < x0) x0 = X[k];
        if (X[k] > x1) x1 = X[k];
        if (Z[k] < z0) z0 = Z[k];
        if (Z[k] > z1) z1 = Z[k];
    }
    x0 -= c->cx, x1 -= c->cx, z0 -= c->cz, z1 -= c->cz;
    for (int k = 4; k < 8; k++) {
        /* (a side beyond the nadir comes nearest at the smaller factor, one short of it at the larger) */
        s32 xa = c->cx + ((x0 * (x0 > 0 ? k : k + 1)) >> 3), xb = c->cx + ((x1 * (x1 > 0 ? k + 1 : k) + 7) >> 3);
        s32 za = c->cz + ((z0 * (z0 > 0 ? k : k + 1)) >> 3), zb = c->cz + ((z1 * (z1 > 0 ? k + 1 : k) + 7) >> 3);
        /* (a tile of the map at its edge is seen up to a square off the map, toward a nadir out there: what is
           within a square of the map marks the squares at its edge) */
        const s32 sq = 1 << shift;
        if (xb < -sq || zb < -sq || xa >= 131072 + sq || za >= 131072 + sq)
            continue;
        int i0 = xa < 0 ? 0 : xa > 131071 ? 131071 >> shift : xa >> shift, i1 = xb < 0 ? 0 : (xb > 131071 ? 131071 : xb) >> shift;
        int j0 = za < 0 ? 0 : za > 131071 ? 131071 >> shift : za >> shift, j1 = zb < 0 ? 0 : (zb > 131071 ? 131071 : zb) >> shift;
        u32 m = (2u << i1) - (1u << i0);
        for (int j = j0; j <= j1; j++)
            L->dirty[j] |= m;
    }
    CNT(2);
}

/* Is the map's tile (i0, j0) .. (i1, j1), about to be drawn in `color`, left out? (One in another colour marks its
   squares.) */
static int lq_skip(Lat *L, int i0, int j0, int i1, int j1, int color)
{
    if (!L->skip)
        return 0;
    if (color != L->dcol) {
        u32 m = (1u << i1) - (1u << i0);
        for (int j = j0; j < j1; j++)
            L->dirty[j] |= m;
        return 0;
    }
    u32 m = (2u << (i1 > 15 ? 15 : i1)) - (1u << (i0 ? i0 - 1 : 0));
    for (int j = j0 ? j0 - 1 : 0, e = j1 > 15 ? 15 : j1; j <= e; j++)
        if (L->dirty[j] & m) {
            CNT(4);
            return 0;
        }
    CNT(3);
    return 1;
}
#endif

/* Inline both map submissions so their four vertices share pl_draw's stack
   frame with the earlier surround pass. Horizon fans call into the renderer. */
static inline __attribute__((always_inline)) void lq_draw(Lat *L, int i0, int j0, int i1, int j1, int color)
{
    if (mx(L->line[i0].qx, L->line[i1].qx) + mx(L->line[j0].qz, L->line[j1].qz) > L->qm) {
        const Ctx *c = L->c;
        int high = c->alt >= HIGH_PATCH, shift = high ? 14 : 13;
        s32 x0 = ((i0 << shift) - c->cx) >> 5, x1 = ((i1 << shift) - c->cx) >> 5;
        s32 z0 = ((j0 << shift) - c->cz) >> 5, z1 = ((j1 << shift) - c->cz) >> 5;
        Ground2 p[4] = {{x0,z0}, {x1,z0}, {x1,z1}, {x0,z1}};
        horizon_quad(L, p, color, high);
        return;
    }
    V3 v[4];
    lattice_v(L, &v[0], i0, j0);
    lattice_v(L, &v[1], i1, j0);
    lattice_v(L, &v[2], i1, j1);
    lattice_v(L, &v[3], i0, j1);
    r_poly(v, 4, color, 0, 1);
}

static void lq(Lat *L, int m, int i0, int j0, int i1, int j1, int r3)
{
    if (off(L, i0, j0, i1, j1))
        return;
    int color = lq_color(L, m, i0, j0, i1, j1, r3);
#ifndef PS1
    if (lq_skip(L, i0, j0, i1, j1, color))
        return;
#endif
    lq_draw(L, i0, j0, i1, j1, color);
}

/* The rest of the planet round the map: eight tiles with nudged corners. Tiles
   meeting the horizon share the same clipped boundary as the map's rectangles. */
static void surround(Lat *L)
{
    const Ctx *c = L->c;
    const int m = map_now;
    const s8 *jt = pl_jit[m];
    for (int tz = 1; tz < 4; tz++)
        for (int tx = 1; tx < 4; tx++) {
            if (tx == 2 && tz == 2)
                continue;
            Ground2 p[4];
            s32 X[4], Z[4], mx = 0, mz = 0;
            int inside = 1;
            for (int k = 0; k < 4; k++) {
                int i = tx + (k == 1 || k == 2), j = tz + (k >= 2);
                X[k] = ((i - 2) * 128 + jt[2 * (j * 6 + i)]) * 1024;
                Z[k] = ((j - 2) * 128 + jt[2 * (j * 6 + i) + 1]) * 1024;
                p[k] = (Ground2){(X[k] - c->cx) >> 5, (Z[k] - c->cz) >> 5};
                inside &= p[k].x * p[k].x + p[k].z * p[k].z <= c->qmax;
                mx += X[k], mz += Z[k];
            }
            mx >>= 2, mz >>= 2;
            s32 dx = (mx - c->cx) >> 5, dz = (mz - c->cz) >> 5;
            int color = 0x100 | pl_col[m][row(c, mx, mz, dx * dx + dz * dz)][pl_sur[m][tz * 5 + tx]];
#ifndef PS1
            if (L->skip && color == L->dcol) {
                CNT(1);
                continue;                             /* (the disc is under it, in its colour: see lq_skip) */
            }
#endif
            if (!inside) {
                if (horizon_quad(L, p, color, 0)) {
#ifndef PS1
                    if (L->skip)
                        surround_mark(L, X, Z);
#endif
                }
                continue;
            }
            V3 v[4];
            for (int k = 0; k < 4; k++)
                gv(c, &v[k], X[k], Z[k], 0);
            r_poly(v, 4, color, 0, 1);
#ifndef PS1
            if (L->skip)
                surround_mark(L, X, Z);
#endif
        }
}

/* The vertical planes are separable just like the sides in off(). Scale to
   signed 16 bits even with the wider lens and a full-range lattice component. */
static void lat_vertical(Lat *L)
{
    const s32 fl = FOCAL;
    for (int i = 0; i < 9; i++) {
        const s16 *col = L->line[i].pc, *row = L->line[i].pr;
        s32 cz = 81 * col[2], cy = fl * col[1], rz = 81 * row[2], ry = fl * row[1];
        L->grid.high.at[i] = (cz - cy) >> 9;
        L->grid.high.ab[i] = (cz + cy) >> 9;
        L->grid.high.bt[i] = (rz - ry) >> 9;
        L->grid.high.bb[i] = (rz + ry) >> 9;
    }
}

static inline int off_vertical(const Lat *L, int i, int j)
{
    /* A clipped footprint can reach the view even when all corners miss it. */
    if (mx(L->line[i].qx, L->line[i + 1].qx) + mx(L->line[j].qz, L->line[j + 1].qz) > L->qm)
        return 0;
    /* Allow for rounding both line contributions down before adding them. */
    return mx(L->grid.high.at[i], L->grid.high.at[i + 1]) + mx(L->grid.high.bt[j], L->grid.high.bt[j + 1]) < -2 ||
           mx(L->grid.high.ab[i], L->grid.high.ab[i + 1]) + mx(L->grid.high.bb[j], L->grid.high.bb[j + 1]) < -2;
}

static void patch(const Ctx *c)
{
    const int m = map_now;
    Lat *L = r_scratch(sizeof *L);
#ifndef PS1
    const int skip = pl.skip;
    pl.skip = 0;                                         /* (pl_draw's word is for this patch alone) */
#endif
    if (!L)
        return;
#ifndef PS1
    L->skip = skip;
    if (skip) {
        L->dcol = 0x100 | fr->lay[1].col;
        for (int i = 0; i < 16; i++)
            L->dirty[i] = 0;
    }
#endif
    const int hi = c->alt >= HIGH_PATCH;
    L->line = hi ? L->grid.high.line : L->grid.low;
    if (hi)
        L->grid.high.ready = 0;
    /* The 8-cell blocks near us at every height the patch is drawn from, under the city's own buildings as they come in
       (world_draw). They were 16-cell blocks only from PL_CITY_OFF down, as if the city hid them, but its streets are the
       patch there: diving past 12000 the ground under us went from 8-cell blocks (a river's blue) to 16-cell ones (the
       land's grey) in one picture, the whole screen from over it */
    int fine = 1;
#ifdef SPD_AB
    if (spd_off2 & 2048)
        fine = c->alt >= PL_CITY_OFF;
#endif
    lat(L, c, hi ? 2 : !fine);
    L->h.radius = pl_radius(c->qmax);
    surround(L);
    /* the map's rectangles. From 22000 up the 16-cell blocks merged across the map, looked at one at a time (all of it
       is in reach); lower, the squares within reach (three heights, c->t1, where the haze has taken the ground's own
       colour for the disc's), finer the nearer */
    const s32 far = ((c->dmax + 16000) >> 5) * ((c->dmax + 16000) >> 5) >> 9;
    if (hi) {
        lat_vertical(L);
        const u16 *sb = pl_sb[m][3];
        for (int i = sb[0]; i < sb[1]; i++) {
            const u8 *r = pl_rect[i];
            int i0 = r[0], j0 = r[1], i1 = i0 + (r[2] >> 4), j1 = j0 + (r[2] & 15);
            /* A long rectangle can cross the horizon with every corner far
               away. Only its nearest point can prove the whole patch is out. */
            int nx = c->cx < (i0 << 14) ? i0 : c->cx > (i1 << 14) ? i1 : -1;
            int nz = c->cz < (j0 << 14) ? j0 : c->cz > (j1 << 14) ? j1 : -1;
            if ((nx < 0 ? 0 : L->line[nx].qx) + (nz < 0 ? 0 : L->line[nz].qz) > far)
                continue;
            /* Neighbors share each 16-cell edge, including its curved height.
               Frustum culling uses cell corners so it sees the interior sag. */
            int color = lq_color(L, m, i0, j0, i1, j1, r[3]);
            for (int x = i0; x < i1; x++)
                for (int z = j0; z < j1; z++)
                    if (!off(L, x, z, x + 1, z + 1) && !off_vertical(L, x, z)) {
#ifndef PS1
                        if (lq_skip(L, x, z, x + 1, z + 1, color))
                            continue;
#endif
                        lq_draw(L, x, z, x + 1, z + 1, color);
                    }
        }
        return;
    }
    s32 a = c->alt >> 5, t0 = (a * 13 / 10 * (a * 13 / 10)) >> 9;
    for (int sz = 0; sz < 8; sz++) {
        int sj = sz * 2;
        if (L->line[sj + 1].qz >= L->t1)
            continue;
        for (int sx = 0; sx < 8; sx++) {
            int si = sx * 2;
            s32 q = L->line[si + 1].qx + L->line[sj + 1].qz;
            if (q >= L->t1 || off(L, si, sj, si + 2, sj + 2))
                continue;
            int lod = fine && q < t0 ? 1 : 2, sh = lod - 1;           /* (a block of 8 or 16 cells: 1 or 2 lattice steps) */
            const u16 *sb = &pl_sb[m][lod][sz * 8 + sx];
            for (int i = sb[0], e = sb[1]; i < e; i++) {
                const u8 *r = pl_rect[i];
                int i0 = r[0] << sh, j0 = r[1] << sh;
                lq(L, m, i0, j0, i0 + ((r[2] >> 4) << sh), j0 + ((r[2] & 15) << sh), r[3]);
            }
        }
    }
}

/* a few slow clouds, a little over the ground, drifting east a cell in 16 frames */
static void clouds(const Ctx *c)
{
    static const s8 hx[6] = {16, 8, -8, -16, -8, 8}, hz[6] = {0, 14, 14, 0, -14, -14};
    const u8 *cd = pl_cld[map_now];
    for (int i = 0; i < 4; i++, cd += 3) {
        s32 X = (((cd[0] + (pl.t >> 4)) & 255) - 64) << 10, Z = ((cd[1] & 255) - 64) << 10, r = cd[2] << 5;
        s32 dx = (X - c->cx) >> 5, dz = (Z - c->cz) >> 5;
        if (dx * dx + dz * dz > c->qmax)
            continue;
        V3 v[6];
        for (int k = 0; k < 6; k++)
            gv(c, &v[k], X + (hx[k] * r >> 4), Z + (hz[k] * r >> 4), 700);
        s32 d = ((((X >> 10) - 64) * c->sun[0] + ((Z >> 10) - 64) * c->sun[1]) >> 7) - c->sun[2];
        r_poly(v, 6, 0x100 | pl_ring[map_now][d < 0 ? 3 : d < 45 ? 4 : 5], 0, 1);
    }
}

void pl_draw(const u16 *cols, const s32 *bounds)
{
    static const s32 rect[8] = {0, 0, 3840, 0, 3840, 2560, 0, 2560};
    u16 sc[7];
    s32 sb[6];
    int k;
    const Fr *f = fr;
    if (!f)
        return;
    for (k = 0; k < 5; k++)
        sc[k] = cols[k], sb[k] = bounds[k];
    sc[5] = 0x100 | f->lay[0].col, sc[6] = 0x100 | f->lay[1].col;
    if (f->kind == K_BANDS) {
        sb[5] = -f->dip;
        r_sky(sc, sb, 7, 7);
        return;
    }
    Ctx c;
    if (pl.cover) {
        s32 a = f->alt >> 5;
        c = (Ctx){f->e1, f->nd, f->e2, f->alt, f->kq, f->qmax, f->dmax, cam.pos.x, cam.pos.z, a * 3 * a * 3, pl_sun[map_now]};
    }
#ifndef PS1
    /* over a patch the disc is the ground's own horizon, and the tiles in its colour are left out (ground_ring, lq_skip) */
    int ground = pl.cover, skip = 0, d0 = r_bg_count();
#ifdef SPD_AB
    if (spd_off & 512)
        ground = 0;                                      /* (A/B: the sphere's disc and every tile, as it was) */
#endif
#endif
    if (f->full == 1) {
        r_poly2d(rect, 4, sc[6], 0, 1);                  /* (the screen is inside the disc: all of it) */
#ifndef PS1
        skip = ground && r_bg_count() > d0;
#endif
    } else {
#ifndef PS1
        int first = r_bg_count();
#endif
        if (f->kind == K_HEMI)
            r_sky(sc, sb, 6, 6);                          /* (the atmosphere below the horizon) */
        else if (f->full == 2)
            r_poly2d(rect, 4, sc[5], 0, 1);
        else {
            /* the last band of the sky runs on under the whole planet, the rings over it: stopped at the atmosphere's rim, its
               straight edge left the corners between it and the round limb unpainted, and whatever had been drawn there (our
               HUD's letters) stayed on screen. (What of it a ring fills from side to side is left out: r_bg_cut.) */
            r_sky(sc, sb, 5, 5);
            ring(&f->lay[0]);
#ifndef PS1
            r_bg_cut(first);
#endif
        }
#ifndef PS1
        if (ground) {
            d0 = r_bg_count();
            ground_ring(&c, pl_radius(f->qmax), sc[6]);
            skip = r_bg_count() == d0 + 1;                /* (it is there, as one polygon) */
        } else
#endif
        ring(&f->lay[1]);
#ifndef PS1
        r_bg_cut(first);
#endif
    }
    if (!pl.cover)
        return;
    pl.t++;
#ifndef PS1
#ifdef SPD_AB
    CNT(0), spd_cnt[7] += skip;
#endif
    pl.skip = skip;
#endif
    patch(&c);
    if (f->alt > 14000 && f->alt < 30000)
        clouds(&c);
}

s32 pl_drop_alt(int t, s32 pad_alt)
{
    if (t < 0) t = 0;
    if (t > 256) t = 256;
    s32 g = 65536 - ((t * t * (768 - 2 * t)) >> 8);         /* 1 - smooth step, 16 bits */
    return pad_alt + (s32)(((s64)(34000 - pad_alt) * g) >> 16);
}
