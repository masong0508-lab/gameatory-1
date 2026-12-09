#if defined(PS1) && defined(SFNAT_GPU_FRAME)
#include "sfgpu_api.h"
#endif
/* Flat-shaded polygon renderer. The hot parts (HOT) are ARM code run from IWRAM.

   Polygons are clipped against the view frustum in camera space, projected to 28.4 fixed
   point screen coordinates, bucket-sorted by depth and filled far to near (painter's
   algorithm) into the mode 4 back buffer. */
#include "render.h"
#ifdef MERGE
#include "tex.h"
#endif
#if defined(PS1) && defined(MERGE) && defined(__mips__)
/* PS1 merged disc (ps1/stage19/ps1rt/ppu12.h, "the sky by the GPU"; native build only): the runtime draws the sky's bands behind the page
   as smooth strips in the PS1's own colours, where it finds the palette index SF_SKY_MARK in the page (r_sky below).  sf_sky_page: a new
   picture begins in that page (0: the one at 0x06000000), whatever sky it had is over.  (The MIPS build only: host tests that build this
   file with PS1 defined, stuntfox/tests/build/test_planet_horizon.py, have no runtime and keep r_sky's own bands.) */
#define SF_GPU_SKY
void sf_sky_page(int page);
int sf_sky_open(u32 a, int wr, int wu, u32 wff);
void sf_sky_band(int k, int color, int bound);
#define SF_SKY_PAGE() (back != (u8 *)0x06000000)
#endif

#define NBUCKET 1024
#define MAXBG 640

/* Polygons live in a pool of variable-size records (4 + 4 * n bytes) and are linked by their
   EWRAM word index. */
typedef struct {
    u16 next;
    u8 n, color;                  /* n: vertices, and the kind (PT_*) << 6 */
    s16 xy[];                     /* then, for a textured kind, its TexFloor or TexWall */
} Poly;

#define PIDX(p) ((u16)(((u32)(p) >> 2) & 0xffff))
#define PPTR(i) ((Poly *)(0x02000000 + ((u32)(i) << 2)))

Camera cam;
s32 focal = FOCAL_NORMAL;
void r_set_focal(s32 f)
{
    focal = f;
}
int r_polys;
#ifdef MERGE
const u8 *r_pmap;
#ifdef PS1
/* (the PS1's sky: no colour of ours comes out as the marker, render.h; 0x200 in a colour is r_sky's own "this index as it is") */
#define MAPC(c) ({ int c_ = (c); int v_ = c_ >= 0x100 ? c_ & 0xff : r_pmap ? r_pmap[c_] : c_; (c_ & 0x200) ? v_ : SF_SKY_KEEP(v_); })
#else
#define MAPC(c) ((c) >= 0x100 ? (c) & 0xff : r_pmap ? r_pmap[c] : (c))
#endif
#else
#define MAPC(c) (c)
#endif
static u8 *pool_at;
#ifdef MERGE
extern u8 __pool_a[], __pool_a_end[];          /* (the most a frame was seen to want: 9.8 of its 10.2 KB, Real Park from high up) */
/* poola lies over Payback's copies of the cells it changes (CUBE_BeginModify 0x0803c3bc: 200 slots
   of 64 bytes from 0x02003f24, byte 8 0xff when free, the first free one taken). Most levels use
   one or two, but Freedom City's second changes 56 cells as it starts. So the pool starts past the
   highest slot in use, PB_SPARE free ones left for what Payback changes before our next frame,
   and r_end marks free again the slots it covered: at a frame's start, a slot not free is Payback's.
   Payback takes the lowest free slot, so if it has gone past the spare ones the first slot under
   the pool is taken: only then (and now and again, to give back what it freed) look them all over. */
#define PB_SLOT ((u8 *)0x02003f24)
#define PB_NSLOT 200
#define PB_SPARE 8
static u8 *pool_lo;
static u8 *pool_floor(void)
{
    static u8 n;
    if (pool_lo && PB_SLOT[((pool_lo - PB_SLOT) & ~63) + 8] == 0xff && ++n & 63)
        return pool_lo;
    const u8 *f = PB_SLOT + 64 * PB_NSLOT + 8;
    int k = PB_NSLOT;
    while (k && f[-64] == 0xff)
        f -= 64, k--;
    u8 *lo = PB_SLOT + 64 * (k + PB_SPARE);
    return lo > __pool_a ? lo : __pool_a;
}

#define POOL_END __pool_a_end
#else
static u32 pool[15000] EWRAM_BSS;
#define POOL ((u8 *)pool)
#define POOL_END ((u8 *)(pool + 15000))
#endif
static u16 bucket[NBUCKET] SCRATCH;
static u32 bused[NBUCKET / 32] SCRATCH;     /* a bit for each bucket in use (r_flush_fg empties them as it goes) */
static u8 bage;                             /* frames since the buckets were last cleared whole (0: do it now) */
static u16 bglist[MAXBG] SCRATCH;
static int npoly, nbg;
static int npoly_done;                      /* npoly when the last frame's drawing ended */
#ifdef MERGE
#define MAXWL 64
static u32 wl[MAXWL] SCRATCH;              /* the frame's textured walls: bucket << 16 | index */
static int nwl;
#endif
#if defined(MERGE) && defined(__arm__) && !defined(PS1)
#define RASTER_ASM                                 /* raster.s: raster() by hand */
u8 *back __asm__("r_page");                        /* (the page; raster.s reads it) */
#else
static u8 *back;
#endif
#ifdef MERGE
void r_reset(void) { bage = 0; }
/* bytes for a frame's own tables (planet.c's lattice) from the pool's start, where r_end gives the slots back with the rest;
   0 if the pool is too full for them. (The stack is a poor place for them: the deepest of it is just above a level load's writes) */
void *r_scratch(int bytes)
{
    u8 *p = pool_at;
    bytes = (bytes + 3) & ~3;
    if (p + bytes + 1024 > POOL_END)
        return 0;
    pool_at += bytes;
    return p;
}
void r_end(void)
{
    for (u8 *f = PB_SLOT + 8 + 64 * ((pool_lo - PB_SLOT + 55) >> 6); f < pool_at; f += 64)
        *f = 0xff;
    npoly_done = npoly;
}
#endif
extern const u32 rtab[2048];                /* 2^31 / (2048 + i) (tables.c) */
extern const u32 erecip[2561];              /* (1 << 24) / i, for edge slopes */
static const u16 inv_n[MAXV + 1] = {0, 65535, 32768, 21845, 16384, 13107, 10923, 9362, 8192, 7282, 6554, 5958, 5461, 5041, 4681, 4369, 4096};

void r_init(void)
{
#ifndef MERGE
    /* Hold forced blank until the first complete scene can be shown in VBlank. */
    REG_DISPCNT = 4 | 0x400 | 0x1000 | 0x40 | 0x80;
    back = (u8 *)0x0600a000;
#endif
}

void r_begin(void)
{
    if (!bage++) {                              /* (the first frame, a new level, and every 256th: scratch held what was in memory, and nothing else may be trusted for long) */
        u32 *b = (u32 *)bucket;
        for (int i = 0; i < NBUCKET / 2; i++)
            b[i] = 0;
        for (int i = 0; i < NBUCKET / 32; i++)
            bused[i] = 0;
    } else if (npoly != npoly_done) {           /* (a polygon added since the last flush: never drawn, and its memory is gone) */
        for (int i = 0; i < NBUCKET / 32; i++)
            for (u32 m = bused[i], b = i * 32; m; m >>= 1, b++)
                if (m & 1)
                    bucket[b] = 0;
        for (int i = 0; i < NBUCKET / 32; i++)
            bused[i] = 0;
    }
    npoly = nbg = 0;
#ifdef MERGE
    pool_at = pool_lo = pool_floor();
    nwl = 0;
    /* draw into the page Payback is not showing */
    back = (REG_DISPCNT & 0x10) ? (u8 *)0x06000000 : (u8 *)0x0600a000;
#ifdef SF_GPU_SKY
    sf_sky_page(SF_SKY_PAGE());
#endif
#else
    pool_at = POOL;
#endif
}

#ifdef MERGE
/* only the target page (the 2D drawing of a menu, before any frame has begun) */
void r_back(void)
{
#if defined(PS1) && defined(SFNAT_GPU_FRAME)
    sf_gpu_materialize_all();
#endif
    back = (REG_DISPCNT & 0x10) ? (u8 *)0x06000000 : (u8 *)0x0600a000;
#ifdef SF_GPU_SKY
    sf_sky_page(SF_SKY_PAGE());
#endif
}
#endif

#if defined(PS1) && defined(SFNAT_GTECAM)
#include "gtecam.h"
#endif
V3 r_cam(V3 p)
{
    V3 d = vsub(p, cam.pos);
#if defined(PS1) && defined(SFNAT_GTECAM)
    return sf_gte_project(&cam.m, d);
#else
    return v3(vdot(cam.m.r, d), vdot(cam.m.u, d), vdot(cam.m.f, d));
#endif
}

V3 r_cam_far(V3 p, int shift)
{
    V3 d = vshr(vsub(p, cam.pos), shift);
#if defined(PS1) && defined(SFNAT_GTECAM)
    return sf_gte_project(&cam.m, d);
#else
    return v3(vdot(cam.m.r, d), vdot(cam.m.u, d), vdot(cam.m.f, d));
#endif
}

int r_nofog;

int fog_of(int z)
{
    if (r_nofog)
        return 0;
    return z < 9000 ? 0 : z < 14000 ? 1 : z < 19000 ? 2 : 3;
}

/* ---- clipping ---- */

/* (n << 12) / d exactly, for 0 <= n <= d < 2^19 and d != 0. The callers scale
   signed plane distances until their absolute sum fits this range. */
HOT8 u32 r_cut12(u32 n, u32 d)
{
#ifdef PS1
    return (n << 12) / d;                     /* native hardware division; no reciprocal search */
#else
    /* The GBA has a slow BIOS divide: table estimate, then exact correction. */
    int e = 0;
    u32 m = d;
    if (m >= 1 << 16) m >>= 4, e += 4;
    if (m >= 1 << 14) m >>= 2, e += 2;
    if (m >= 1 << 13) m >>= 1, e++;
    if (m >= 1 << 12) m >>= 1, e++;
    while (m < 2048) m <<= 1, e--;
    n <<= 12;
    u32 q = (u32)(((u64)n * rtab[m - 2048]) >> (31 + e));
    while (q * d > n) q--;
    while ((q + 1) * d <= n) q++;
    return q;
#endif
}
/* (na << 12) / (na - nb) for na, nb of opposite signs */
#define CUT(na, nb) (s32)r_cut12((na) < 0 ? -(na) : (na), (na) < (nb) ? (nb) - (na) : (na) - (nb))

/* signed distance of v from clip plane k: 0 near, 1 right, 2 left, 3 top, 4 bottom */
#define PLANE(v, k) ((k) == 0 ? (v)->z - NEAR : (k) == 1 ? (v)->z * 121 - (v)->x * fl : \
                     (k) == 2 ? (v)->z * 121 + (v)->x * fl : (k) == 3 ? (v)->z * 81 - (v)->y * fl : \
                     (v)->z * 81 + (v)->y * fl)

#ifdef SPD_AB
__attribute__((minsize)) static int clip(const V3 *in, int n, V3 *out, int k)   /* (in ROM in an A/B build: room in hot, see tex.c tex_hspan_rolled_asm) */
#else
HOT __attribute__((minsize)) static int clip(const V3 *in, int n, V3 *out, int k)
#endif
{
    int m = 0;
    const s32 fl = focal;
    s32 da = PLANE(in, k), db;
    for (int i = 0; i < n; i++, da = db) {
        const V3 *a = &in[i], *b = &in[i + 1 == n ? 0 : i + 1];
        db = PLANE(b, k);
        if (da >= 0)
            out[m++] = *a;
        if ((da >= 0) != (db >= 0)) {
            s32 na = da, nb = db;
            while (na > 262143 || na < -262143 || nb > 262143 || nb < -262143)
                na >>= 1, nb >>= 1;
            s32 t = CUT(na, nb);
            out[m].x = a->x + (((b->x - a->x) * t) >> 12);
            out[m].y = a->y + (((b->y - a->y) * t) >> 12);
            out[m].z = a->z + (((b->z - a->z) * t) >> 12);
            m++;
        }
        if (m >= MAXV - 1)
            break;
    }
    return m;
}

HOT7 static Poly *alloc(int key, int bg, int n, int extra)
{
    u32 size = 4 + 4 * n + extra;
    if (pool_at + size > POOL_END)
        return 0;                               /* (full: the rest of the frame is left out) */
    Poly *p = (Poly *)pool_at;
    if (bg) {
        if (nbg >= MAXBG)
            return 0;
        bglist[nbg++] = PIDX(p);
    } else {
        int b = key >> 5;
        if (b < 0) b = 0;
        if (b >= NBUCKET) b = NBUCKET - 1;
        p->next = bucket[b];
        bucket[b] = PIDX(p);
        bused[b >> 5] |= 1u << (b & 31);
    }
    pool_at += size;
    npoly++;
    return p;
}

HOT static void poly(const V3 *v, int n, int color, int key, int bg, int type, const void *info, int isize)
{
    V3 a[MAXV], b[MAXV];
    int outcode_all = 0x1f, outcode_any = 0;
    const s32 fl = focal;
    for (int i = 0; i < n; i++) {
        const V3 *p = &v[i];
        s32 zx = p->z * 121, zy = p->z * 81, x = p->x * fl, y = p->y * fl;
        int oc = (p->z < NEAR) | ((zx < x) << 1) | ((zx < -x) << 2) | ((zy < y) << 3) | ((zy < -y) << 4);
        outcode_all &= oc;
        outcode_any |= oc;
    }
    if (outcode_all)
        return;                                  /* entirely outside one plane */
    const V3 *cur = v;                           /* (the first cut reads v itself) */
    V3 *tmp = a, *o = b;
    for (int k = 0; k < 5 && n >= 3; k++) {
        if (!(outcode_any & (1 << k)))
            continue;
        n = clip(cur, n, tmp, k);
        cur = tmp, tmp = o, o = (V3 *)cur;
    }
    if (n < 3)
        return;
    if (key == -1) {
        s32 sum = 0;
        for (int i = 0; i < n; i++) sum += cur[i].z;
        key = (s32)(((s64)sum * inv_n[n]) >> 16);
    } else if (key < 0) {                       /* -2: the farthest point (driving surfaces) */
        key = cur[0].z;
        for (int i = 1; i < n; i++) if (cur[i].z > key) key = cur[i].z;
    }
    Poly *p = alloc(key, bg, n, isize);
    if (!p)
        return;
#ifdef MERGE
    if (type == PT_WALL && !bg && nwl < MAXWL)
        wl[nwl++] = (u32)(key < 0 ? 0 : key >= NBUCKET << 5 ? NBUCKET - 1 : key >> 5) << 16 | PIDX(p);
#endif
    p->n = n | type << 6;
    p->color = MAPC(color);
    for (int i = 0; i < isize >> 2; i++)
        ((u32 *)&p->xy[2 * n])[i] = ((const u32 *)info)[i];
    for (int i = 0; i < n; i++) {
        s32 z = cur[i].z, s = 0;
        u32 zn = (u32)z;
        while (zn < 2048) zn <<= 1, s++;
        while (zn >= 4096) zn >>= 1, s--;
        s64 inv = rtab[zn - 2048];
        int sh = 31 - s;
        s32 sx, sy;
#if defined(MERGE) && !defined(PS1)
        /* The reciprocal is at most 2^20. For these focal lengths the
           common factor fits u32, leaving one wide product per axis. */
        if ((u32)fl <= 255u) {
            u32 scale = (u32)fl * 16 * (u32)inv;
            sx = 1920 + (s32)(((s64)cur[i].x * scale) >> sh);
            sy = 1280 - (s32)(((s64)cur[i].y * scale) >> sh);
        } else {
            sx = 1920 + (s32)(((s64)cur[i].x * (fl * 16) * inv) >> sh);
            sy = 1280 - (s32)(((s64)cur[i].y * (fl * 16) * inv) >> sh);
        }
#else
        sx = 1920 + (s32)(((s64)cur[i].x * (FOCAL * 16) * inv) >> sh);
        sy = 1280 - (s32)(((s64)cur[i].y * (FOCAL * 16) * inv) >> sh);
#endif
        if (sx < 0) sx = 0;
        if (sx > 3840) sx = 3840;
        if (sy < 0) sy = 0;
        if (sy > 2560) sy = 2560;
        p->xy[2 * i] = sx;
        p->xy[2 * i + 1] = sy;
    }
}

#ifdef MERGE
/* the key a polygon gets from key -1 (the middle of what is in view), for a part of it that is drawn
   on its own: it keeps its place among the rest as if it were whole */
int r_key(const V3 *v, int n)
{
    V3 a[MAXV], b[MAXV];
    int all = 0x1f, any = 0;
    for (int i = 0; i < n; i++) {
        const V3 *p = &v[i];
        s32 zx = p->z * 121, zy = p->z * 81, x = p->x * focal, y = p->y * focal;
        int oc = (p->z < NEAR) | ((zx < x) << 1) | ((zx < -x) << 2) | ((zy < y) << 3) | ((zy < -y) << 4);
        all &= oc, any |= oc;
    }
    if (all)
        return 0;
    const V3 *cur = v;
    V3 *tmp = a, *o = b;
    for (int k = 0; k < 5 && n >= 3; k++) {
        if (!(any & (1 << k)))
            continue;
        n = clip(cur, n, tmp, k);
        cur = tmp, tmp = o, o = (V3 *)cur;
    }
    s32 sum = 0;
    for (int i = 0; i < n; i++) sum += cur[i].z;
    return n < 3 ? 0 : (s32)(((s64)sum * inv_n[n]) >> 16);
}
#endif

HOT4 void r_poly(const V3 *v, int n, int color, int key, int bg)
{
    poly(v, n, color, key, bg, 0, 0, 0);
}

#ifdef MERGE
/* A convex polygon of up to NPOLYN - 6 vertices, for a planet's limb, which a 12-gon draws in
   facets (r_poly's lists hold MAXV): clipped, projected and queued as poly does, from Thumb in
   ROM (no 64-bit variable shift there, so the divide-by-depth shift is done on 32 bits). */
/* One plane's cut of a convex corner list: its corners' sides are in oi (bit K set: outside, as r_ocode gives them), and the
   ones inside are one run, from the edge that comes in to the one that goes out, which are all that is worked out (a distance
   to the plane for each end, and the new corner's own sides). */
#define XPT(w, p, q, K)                                                                \
    {                                                                                  \
        s32 na = PLANE(p, K), nb = PLANE(q, K), m = (na < 0 ? -na : na) | (nb < 0 ? -nb : nb);   \
        for (; m > 262143; m >>= 1)                                                    \
            na >>= 1, nb >>= 1;                                                        \
        s32 t = CUT(na, nb);                                                           \
        (w)->x = (p)->x + ((((q)->x - (p)->x) * t) >> 12);                             \
        (w)->y = (p)->y + ((((q)->y - (p)->y) * t) >> 12);                             \
        (w)->z = (p)->z + ((((q)->z - (p)->z) * t) >> 12);                             \
    }
#define CLIPFN(name, K)                                                                \
    static int name(const V3 *in, const u8 *oi, int n, V3 *out, u8 *oo)                 \
    {                                                                                  \
        const s32 fl = focal;                                                          \
        int s = 0, e, cnt = 1, pv = oi[n - 1] >> K & 1;                                \
        for (; s < n; s++) {                                                           \
            int cu = oi[s] >> K & 1;                                                   \
            if (pv && !cu)                                                             \
                break;                                                                 \
            pv = cu;                                                                   \
        }                                                                              \
        if (s == n)                                                                    \
            return 0;                                                                  \
        for (e = s; cnt < NPOLYN - 3;) {                                                 \
            int j = e + 1 == n ? 0 : e + 1;                                            \
            if (oi[j] >> K & 1)                                                        \
                break;                                                                 \
            e = j, cnt++;                                                              \
        }                                                                              \
        const V3 *p = &in[s ? s - 1 : n - 1], *q = &in[s];                             \
        XPT(&out[0], p, q, K)                                                          \
        oo[0] = r_ocode(&out[0], fl);                                                  \
        for (int i = 1, j = s; i <= cnt; i++, j = j + 1 == n ? 0 : j + 1) {            \
            out[i] = in[j];                                                            \
            oo[i] = oi[j];                                                             \
        }                                                                              \
        p = &in[e], q = &in[e + 1 == n ? 0 : e + 1];                                   \
        XPT(&out[cnt + 1], p, q, K)                                                    \
        oo[cnt + 1] = r_ocode(&out[cnt + 1], fl);                                      \
        return cnt + 2;                                                                \
    }
CLIPFN(clip0, 0)
CLIPFN(clip1, 1)
CLIPFN(clip2, 2)
CLIPFN(clip3, 3)
CLIPFN(clip4, 4)
static int (*const clipf[5])(const V3 *, const u8 *, int, V3 *, u8 *) = {clip0, clip1, clip2, clip3, clip4};

void r_polyn(V3 *v, u8 *oc, int n, int color, int bg)
{
    V3 a[NPOLYN];
    u8 ca[NPOLYN];
    V3 *buf[2] = {a, v};                        /* (the cuts go to a and back to v: the corners given are used up) */
    u8 *obuf[2] = {ca, oc};
    int any = 0, w = 0;
    for (int i = 0; i < n; i++)
        any |= oc[i];
    const V3 *cur = v;
    const u8 *co = oc;
    for (int k = 0; k < 5 && n >= 3; k++) {
        if (!(any & (1 << k)))
            continue;
        n = clipf[k](cur, co, n, buf[w], obuf[w]);
        cur = buf[w], co = obuf[w], w ^= 1;
        /* Earlier cuts can remove every outlier of a later plane. Its
           fast cutter expects a crossing, so skip it when now all inside. */
        any = 0;
        for (int i = 0; i < n; i++)
            any |= co[i];
    }
    if (n < 3)
        return;
    Poly *p = alloc(0, bg, n, 0);
    if (!p)
        return;
    p->n = n;
    p->color = MAPC(color);
    for (int i = 0; i < n; i++) {
        s32 z = cur[i].z, s = 0;
        u32 zn = (u32)z;
        while (zn < 2048) zn <<= 1, s++;
        while (zn >= 4096) zn >>= 1, s--;
        /* x * F16 * (2^31 / zn) >> (31 - s), kept in 32 bits: 15 bits of each factor (a limb's points are far from the
           camera, a few px of rounding at the near plane are clamped away anyway) */
        s32 inv = (s32)(rtab[zn - 2048] >> 5);
        int sh = 15 - s;
        s32 tx = (((cur[i].x * (FOCAL * 16)) >> 11) * inv) >> sh, ty = (((cur[i].y * (FOCAL * 16)) >> 11) * inv) >> sh;
        s32 sx = 1920 + tx;
        s32 sy = 1280 - ty;
        if (sx < 0) sx = 0;
        if (sx > 3840) sx = 3840;
        if (sy < 0) sy = 0;
        if (sy > 2560) sy = 2560;
        p->xy[2 * i] = sx;
        p->xy[2 * i + 1] = sy;
    }
}
#endif

#ifdef MERGE
#if defined(SPD_AB) && defined(__arm__) && !defined(PS1)
extern u32 spd_off;
#endif
void r_poly_tex(const V3 *v, int n, int color, int key, int bg, int type, const void *info)
{
    if (type != PT_WALL && (cam.pos.y > TEX_TOP
                            || (cam.pos.y < 16 && (type == PT_GROUND || ((const TexFloor *)info)->k == 65536))))
        type = 0;                  /* (no tiles on floors from up there: flat, see tex_frame; from under
                                      the street, only on the floors down there) */
    if (type == PT_FLOOR && tex_floor_far < 1 << 30) {   /* (GAME SETTINGS' speed: roofs wholly past it are flat) */
        s32 z = v[0].z;
        for (int i = 1; i < n; i++)
            if (v[i].z < z)
                z = v[i].z;
        if (z > tex_floor_far)
            type = 0;
    }
#if defined(__arm__) && !defined(PS1)
    /* A lot's polygon (PT_GROUND, in the background) paints only its rows too far for tiles: the ground under it has
       the tiles of the near ones. With every row near it paints nothing, and raster and tex_rows went down its rows for
       that: it is left out of the list (its record stays in the pool, so the pool fills as before). Looked for only
       from low down (view_alt, citydraw.c: the camera's height over the ground round it): from the air nearly every
       lot has a far row and is kept, and the look cost more than the few that were not (the picture is the same
       either way). */
    extern s32 view_alt;
    if (type == PT_GROUND && bg && view_alt < 5000
#ifdef SPD_AB
        && !(spd_off & 32768)
#endif
        ) {
        int nb = nbg;
        poly(v, n, color, key, bg, type, info, sizeof(TexFloor));
        if (nbg == nb + 1) {
            const Poly *p = PPTR(bglist[nb]);
            if (tex_ground_none(p->xy, p->n & 0x3f))
                nbg = nb;
        }
        return;
    }
#endif
    poly(v, n, color, key, bg, type, info, type == PT_WALL ? sizeof(TexWall) : type ? sizeof(TexFloor) : 0);
}
#endif

void r_poly2d(const s32 *xy, int n, int color, int key, int bg)
{
    Poly *p = alloc(key, bg, n, 0);
    if (!p)
        return;
    p->n = n;
    p->color = MAPC(color);
    for (int i = 0; i < 2 * n; i++)
        p->xy[i] = xy[i];
}

#if defined(MERGE) && !defined(PS1)
#ifdef SPD_AB
extern u32 spd_off;
#endif
/* The background list's latest polygon is the city's ground: the island, a floor or flat. From which row down is every
   row of it painted from side to side? Its lower part must be the screen's sides and bottom, (0, ya) (0, 2560)
   (3840, 2560) (3840, yb) in turn, its corners running down to them on both sides: then each row whose middle is
   below ya and yb has those sides for its ends, pixels 0 to 239, and whatever the row is made of (its tiles, its
   cells' flat colours, water, the flat far rows, or nothing where the cover says a wall will stand: tex.c) all of it is
   painted over. A floor's tiles go on by pairs of rows from an even row, with the upper row's ends: so from an even row.
   160: none. */
static int ground_from(const Poly *o)
{
    int n = o->n & 0x3f, kind = o->n >> 6, i0 = -1, i1 = -1, top = 0;
    const s16 *xy = o->xy;
    if ((kind != PT_FLAT && kind != PT_FLOOR) || n < 4)
        return 160;
    for (int i = 0; i < n; i++) {
        if (xy[2 * i + 1] == 2560 && xy[2 * i] == 0) i0 = i;
        if (xy[2 * i + 1] == 2560 && xy[2 * i] == 3840) i1 = i;
        if (xy[2 * i + 1] < xy[2 * top + 1]) top = i;
    }
    if (i0 < 0 || i1 < 0)
        return 160;
    /* i0 and i1 next to each other (the bottom edge); u0 and u1 the corners before them, on the screen's sides */
    int f = i0 + 1 == n ? 0 : i0 + 1, b = i0 ? i0 - 1 : n - 1, dir = f == i1 ? -1 : b == i1 ? 1 : 0;
    if (!dir)
        return 160;
    int u0 = dir > 0 ? f : b, u1 = dir > 0 ? (i1 ? i1 - 1 : n - 1) : (i1 + 1 == n ? 0 : i1 + 1);
    if (xy[2 * u0] != 0 || xy[2 * u1] != 3840)
        return 160;
    /* from the top corner down to i0 one way and to i1 the other, y never goes back up */
    int back = dir > 0 ? n - 1 : 1, on = dir > 0 ? 1 : n - 1;
    for (int i = top, k = 0; i != i0; k++) {
        int j = i + back >= n ? i + back - n : i + back;
        if (k > n || j == i1 || xy[2 * j + 1] < xy[2 * i + 1])
            return 160;
        i = j;
    }
    for (int i = top, k = 0; i != i1; k++) {
        int j = i + on >= n ? i + on - n : i + on;
        if (k > n || j == i0 || xy[2 * j + 1] < xy[2 * i + 1])
            return 160;
        i = j;
    }
    s32 ya = (xy[2 * u0 + 1] + 7) >> 4, yb = (xy[2 * u1 + 1] + 7) >> 4;
    return ((ya > yb ? ya : yb) + 1) & ~1;
}

/* The flat background polygons before the latest (the sky's bands, drawn whole every frame so that no old frame shows
   through a gap) under the rows the ground paints from side to side (ground_from) would only be painted over: one
   wholly in those rows shrinks to nothing, and one whose sides run straight down into them stops at the first of
   them (its corners below move up along those upright sides, which leaves every row above as it was: the same sides,
   so the same ends). Others are left whole. On foot the ground covers the screen's lower half: about a third of
   the sky's 27 000 cycles a frame. */
void r_bg_ground(void)
{
#ifdef SPD_AB
    if (spd_off & 4096)
        return;
#endif
    if (nbg < 2)
        return;
    int Y = ground_from(PPTR(bglist[nbg - 1]));
    if (Y >= 160)
        return;
    s32 cut = Y * 16;
    for (int k = 0; k < nbg - 1; k++) {
        Poly *p = PPTR(bglist[k]);
        int n = p->n & 0x3f, low = 0, ok = !(p->n >> 6) && n >= 3;
        s16 *xy = p->xy;
        for (int i = 0; i < n && ok; i++) {
            if (xy[2 * i + 1] <= cut)
                continue;
            low++;
            int a = i + 1 == n ? 0 : i + 1, b = i ? i - 1 : n - 1;      /* (a side up to a corner not below: upright) */
            if ((xy[2 * a + 1] <= cut && xy[2 * a] != xy[2 * i]) || (xy[2 * b + 1] <= cut && xy[2 * b] != xy[2 * i]))
                ok = 0;
        }
        if (!ok || !low)
            continue;
        for (int i = 0; i < n; i++)
            if (xy[2 * i + 1] > cut)
                xy[2 * i + 1] = cut;
    }
}
#endif

/* clip a screen-space polygon (28.4) by a*x + b*y + c >= 0 */
#ifdef SPD_AB
static int clip2d(const s32 *in, int n, s32 *out, s32 a, s32 b, s32 c)   /* (in ROM in an A/B build: room in hot for tex_wall's checks) */
#else
HOT static int clip2d(const s32 *in, int n, s32 *out, s32 a, s32 b, s32 c)
#endif
{
    int m = 0;
    for (int i = 0; i < n; i++) {
        const s32 *p = &in[2 * i], *q = &in[2 * (i + 1 == n ? 0 : i + 1)];
        s32 dp = (a * p[0] + b * p[1] + c) >> 8;          /* |a|, |b| <= 16384: fits in 32 bits */
        s32 dq = (a * q[0] + b * q[1] + c) >> 8;
        if (dp >= 0) {
            out[2 * m] = p[0];
            out[2 * m + 1] = p[1];
            m++;
        }
        if ((dp >= 0) != (dq >= 0)) {
            s32 na = dp, nb = dq;
            while (na > 262143 || na < -262143 || nb > 262143 || nb < -262143)
                na >>= 1, nb >>= 1;
            s32 t = CUT(na, nb);
            out[2 * m] = p[0] + (((q[0] - p[0]) * t) >> 12);
            out[2 * m + 1] = p[1] + (((q[1] - p[1]) * t) >> 12);
            m++;
        }
    }
    return m;
}

#ifdef LOOK_ISLAND
/* The level ground from (0, 0) to (e, e) at height 0 (the island the city stands on) as a background
   polygon of the given floor type, found on the screen itself: the screen's rectangle cut by the four
   lines the square's sides project to. The ray through screen point (X, Y) (pixels from the middle, Y
   up) is d = r X + u Y + f FOCAL and meets the ground at cam + d * cam.y / -d.y; that is at x >= 0 where
   cam.y * d.x - cam.x * d.y >= 0, which is linear in X and Y (so are the other three sides' tests, and
   the four together hold only below the horizon). The camera is above the ground.
   (As a polygon of four world corners its cuts at the screen's sides were rounded to 1/8 unit, and close
   to the camera that left a strip of the sea's blue two to four pixels wide down a side of the screen.) */
void r_ground(s32 e, int color, int type, const void *info)
{
    static const s32 rect[8] = {0, 0, 3840, 0, 3840, 2560, 0, 2560};
    s32 t1[2 * MAXV], t2[2 * MAXV];
    const s32 *src = rect;
    int n = 4;
    const s32 h = cam.pos.y, fl = FOCAL;
    for (int k = 0; k < 4; k++) {
        /* the side's test is P * d.(x or z) + Q * d.y >= 0; P and Q scaled together to 15 bits, so
           that the sums of two products below fit 32 bits and keep 15 bits of the line's direction */
        s32 P = k < 2 ? h : -h;
        s32 Q = k == 0 ? -cam.pos.x : k == 1 ? -cam.pos.z : k == 2 ? cam.pos.x - e : cam.pos.z - e;
        s32 m = (P < 0 ? -P : P) | (Q < 0 ? -Q : Q);
        for (; m >= 32768; m >>= 1)
            P >>= 1, Q >>= 1;
        for (; m < 16384; m <<= 1)
            P <<= 1, Q <<= 1;
        s32 cx, cy, cf;
        if (k & 1)
            cx = P * cam.m.r.z, cy = P * cam.m.u.z, cf = P * cam.m.f.z;
        else
            cx = P * cam.m.r.x, cy = P * cam.m.u.x, cf = P * cam.m.f.x;
        cx = (cx + Q * cam.m.r.y) >> 14, cy = (cy + Q * cam.m.u.y) >> 14, cf = (cf + Q * cam.m.f.y) >> 14;
        /* in 28.4 screen coordinates: a * sx + b * sy + c >= 0 (|a|, |b|, |cf| < 2^16) */
        s32 a = cx, b = -cy, c = -1920 * cx + 1280 * cy + 16 * fl * cf;
        s32 lo = c + (a < 0 ? 3840 * a : 0) + (b < 0 ? 2560 * b : 0);
        s32 hi = c + (a > 0 ? 3840 * a : 0) + (b > 0 ? 2560 * b : 0);
        if (hi < 0)
            return;                              /* this side has all of the screen outside it */
        if (lo >= 0)
            continue;                            /* ... or all of it inside */
        while (a > 16384 || a < -16384 || b > 16384 || b < -16384)
            a >>= 1, b >>= 1, c >>= 1;           /* (clip2d's range; the line crosses the screen, so c is in step) */
        s32 *dst = src == t1 ? t2 : t1;
        n = clip2d(src, n, dst, a, b, c);
        if (n < 3)
            return;
        src = dst;
    }
    if (cam.pos.y > TEX_TOP || cam.pos.y < 16)
        type = 0;                                /* (as r_poly_tex has it) */
    int isize = type ? sizeof(TexFloor) : 0;
    Poly *p = alloc(0, 1, n, isize);
    if (!p)
        return;
    p->n = n | type << 6;
    p->color = MAPC(color);
    for (int i = 0; i < isize >> 2; i++)
        ((u32 *)&p->xy[2 * n])[i] = ((const u32 *)info)[i];
    for (int i = 0; i < 2 * n; i++)
        p->xy[i] = src[i];
}
#endif

/* Sky and ground as bands parallel to the horizon. bounds[] holds nbands - 1 sines of
   elevation (1.14), descending; band k lies between bounds[k] (below) and bounds[k - 1].
   Only the first ndraw bands are drawn (the rest is known to be covered). */
void r_sky(const u16 *colors, const s32 *bounds, int nbands, int ndraw)
{
    /* world up in camera space; the ray through screen point (sx, sy) (28.4) is
       ((sx - 1920) / 16, (1280 - sy) / 16, FOCAL), and its elevation test against level L is
       (sx - 1920) * wr + (1280 - sy) * wu + 16 * FOCAL * (wf - L) >= 0 */
    s32 wr = cam.m.r.y, wu = cam.m.u.y, wf = cam.m.f.y;
    s32 a = wr, b = -wu, c0 = -1920 * wr + 1280 * wu + 16 * FOCAL * wf;
    static const s32 rect[8] = {0, 0, 3840, 0, 3840, 2560, 0, 2560};
#ifdef SF_GPU_SKY
    /* The runtime takes the bands (if its switch is on) and the page gets the marker in their place. Nine bands are the city's sky and
       sea, which all blend into each other; fewer are planet.c's five of the sky over the planet's rim and ground, which keep their
       edges. */
    if (ndraw == nbands && sf_sky_open((u32)SF_SKY_PAGE() | (u32)nbands << 8 | (u32)(nbands == 9 ? 9 : nbands < 5 ? nbands : 5) << 16,
                                       wr, wu, ((u32)wf & 0xffff) | (u32)FOCAL << 16)) {
        for (int k = 0; k < nbands; k++)
            sf_sky_band(k, MAPC(colors[k]), k < nbands - 1 ? bounds[k] : 0);
        r_poly2d(rect, 4, 0x300 | SF_SKY_MARK, 0, 1);
        return;
    }
#endif
    s32 t1[2 * MAXV], t2[2 * MAXV];
    /* the test is linear, so its least and greatest value over the screen are at corners */
    s32 lo = c0 + (a < 0 ? 3840 * a : 0) + (b < 0 ? 2560 * b : 0);
    s32 hi = c0 + (a > 0 ? 3840 * a : 0) + (b > 0 ? 2560 * b : 0);
    for (int k = 0; k < ndraw; k++) {
        int n = 4;
        const s32 *src = rect;
        if (k < nbands - 1) {                       /* d >= bounds[k] */
            s32 c = c0 - 16 * FOCAL * bounds[k], o = c - c0;
            if (hi + o < 0)
                continue;                           /* all of the screen is below this band */
            if (lo + o < 0) {
                n = clip2d(src, n, t1, a, b, c);
                src = t1;
            }
        }
        if (n >= 3 && k > 0) {                      /* d <= bounds[k - 1] */
            s32 c = c0 - 16 * FOCAL * bounds[k - 1], o = c - c0;
            if (lo + o > 0)
                continue;                           /* all of it is above */
            if (hi + o > 0) {
                n = clip2d(src, n, src == t1 ? t2 : t1, -a, -b, -c);
                src = src == t1 ? t2 : t1;
            }
        }
        if (n >= 3)
            r_poly2d(src, n, colors[k], 0, 1);
    }
}

/* ---- rasteriser ---- */

void fill_trap(u8 *row, int rows, s32 xl, s32 sl, s32 xr, s32 sr, u32 color4);

/* Fill a convex polygon: walk the two chains down from the top vertex and fill each run of
   rows between vertex events in one go (fill.s). raster.s has it by hand for the GBA game:
   the two must give the same pixels (an A/B build, -DSPD_AB, keeps this one to check it by). */
#ifdef RASTER_ASM
void raster(const Poly *p);
#endif
#if !defined(RASTER_ASM) || defined(SPD_AB)
#ifdef RASTER_ASM
#define raster raster_ref
static void raster(const Poly *p)
#else
HOT static void raster(const Poly *p)
#endif
{
    int n = p->n & 0x3f;
    const s16 *xy = p->xy;
#if defined(PS1) && defined(SFNAT_GPU_FRAME)
    if (!(p->n >> 6) && sf_gpu_flat(xy,n,p->color)) return;
#endif
#ifdef MERGE
    int type = p->n >> 6, done = -1;
    const void *info = &xy[2 * n];
    if (type == PT_WALL) {
        tex_wall(back, xy, n, info, p->color);
        return;
    }
#endif
    int top = 0;
    s32 ymin = xy[1], ymax = xy[1];
    for (int i = 1; i < n; i++) {
        s32 y = xy[2 * i + 1];
        if (y < ymin) ymin = y, top = i;
        if (y > ymax) ymax = y;
    }
    int y = (ymin + 7) >> 4, ye = (ymax + 7) >> 4;
    int ia = top, ib = top, enda = y, endb = y, guard = 2 * n;
    s32 xa = 0, sa = 0, xb = 0, sb = 0;
    u32 c = p->color * 0x01010101u;
    while (y < ye) {
        while (y >= enda) {
            if (--guard < 0)
                return;
            int j = ia + 1 == n ? 0 : ia + 1;
            s32 y0 = xy[2 * ia + 1], y1 = xy[2 * j + 1], x0 = xy[2 * ia];
            enda = (y1 + 7) >> 4;
            if (enda > y) {
                sa = (s32)(((s64)(xy[2 * j] - x0) * erecip[y1 - y0]) >> 8);
                xa = (x0 << 12) + (s32)(((s64)(y * 16 + 8 - y0) * sa) >> 4);
            }
            ia = j;
        }
        while (y >= endb) {
            if (--guard < 0)
                return;
            int j = ib == 0 ? n - 1 : ib - 1;
            s32 y0 = xy[2 * ib + 1], y1 = xy[2 * j + 1], x0 = xy[2 * ib];
            endb = (y1 + 7) >> 4;
            if (endb > y) {
                sb = (s32)(((s64)(xy[2 * j] - x0) * erecip[y1 - y0]) >> 8);
                xb = (x0 << 12) + (s32)(((s64)(y * 16 + 8 - y0) * sb) >> 4);
            }
            ib = j;
        }
        int y1 = enda < endb ? enda : endb;
        if (y1 > ye) y1 = ye;
        int rows = y1 - y;
#ifdef MERGE
        if (type) {
            if (xa + sa * (rows >> 1) <= xb + sb * (rows >> 1))
                tex_rows(back, y, rows, xa, sa, xb, sb, type, info, p->color, &done);
            else
                tex_rows(back, y, rows, xb, sb, xa, sa, type, info, p->color, &done);
        } else
#endif
        if (xa + sa * (rows >> 1) <= xb + sb * (rows >> 1))
            fill_trap(back + y * 240, rows, xa, sa, xb, sb, c);
        else
            fill_trap(back + y * 240, rows, xb, sb, xa, sa, c);
        xa += sa * rows;
        xb += sb * rows;
        y = y1;
    }
}
#ifdef RASTER_ASM
#undef raster
#endif
#endif
#if defined(RASTER_ASM) && defined(SPD_AB)
u32 spd_off;                       /* A/B: bits turn speedups off (1 raster.s, 2 glyph.s, 4 planet clip, 8 tile cull, 16 star skip, 32 table roots, 64 sky cut, 128 rock list, 256 rocks out of sight spin, 512 the planet's disc out to the ground's horizon and its colour's tiles left out,
                                      1024 Payback's traffic waits while the player is in space (merge.c));
                                      the city's look (render.h LOOK_*): 0x10000 the island by r_ground, 0x20000 a building's corners exact, 1 << 28 a wall's far end grown, 1 << 29 a deck's underside in its tiles' shade,
                                      1 << 30 what is in the way left out by the box alone (citydraw.c in_the_way);
                                      the city's speed: 0x800 flat ground runs by fill_trap, 0x1000 the sky's bands end at the ground, 0x2000 the rows' tables kept,
                                      0x4000 wall_split in fast RAM, 0x8000 lots that paint nothing left out, 0x80000 the far sectors' loop, 0x100000 ramps out of view,
                                      0x200000 corners an axis at a time, 0x400000 a wall's record copied to the stack (and, only with -DSPD_COVER, bits 23..25: a proposal, see occlude),
                                      0x40000 a flat wall column four rows a turn, 1 << 26 the ground rows' tables by hand (tex.c tex_rows_asm),
                                      1 << 27 a rolled span's pieces by hand (tex.c tex_hspan_rolled_asm) */
u32 spd_off2;                      /* A/B: more of them (1 a column's piece of tiles in one call, tex.c tex_vcol; 2 the chase camera's rules, merge.c CAM_RULES;
                                      4 Corona City's night sky, space.c NIGHT_SKY; 8 the sunk walls' tiles, render.h LOOK_SUNK, and
                                      checks of them: 16 to the walls' whole reach, 32 to half of it, 64 their colour only;
                                      128 the Arwing's camera kept clear of buildings, merge.c CAM_ROOMY; 256 the Arwing left out with
                                      the camera in it, merge.c CAM_HIDE; 512 smoke turning slowly and smoke and the wreck's pieces kept
                                      small up close, spacegame.c NEAR_SMOKE; 1024 the reach by building under the planet's patch,
                                      citydraw.c PATCH_CUT; 2048 the patch's 8-cell blocks only from PL_CITY_OFF up, planet.c;
                                      4096 the shot-down Arwing's camera eased and turned to the bay, merge.c DEAD_CAM; 8192 the tow
                                      along from the start, not first up over the roofs, spacegame.c TOW_CLEAR; 16384 the
                                      camera held over the roofs while the tow lifts a wreck up out of a street, merge.c TOW_HOLD;
                                      32768 the shot-down Arwing's camera turned back up round by its side, merge.c DEAD_UP;
                                      65536 a far wall's columns from its tiles' averages, tex.c LOOK_WALLMIP; 131072 a car in the air:
                                      its camera turned the way it flies only if that is ahead, merge.c CAR_AHEAD; 262144 the tow up to
                                      the bay's height first, not under the station to the last of the way, spacegame.c TOW_UNDER;
                                      524288 a car's camera as steep as the car, not 30 degrees at most, merge.c CAR_PITCH;
                                      1048576 a car's camera out from the walls at once, not over half a second, merge.c CAR_EASE;
                                      2097152 a car's camera down with it all the way when it goes steeply down, merge.c CAR_HOLD;
                                      bits 22 to 25 (checks only) the city's reach on the ground, a row of citydraw.c
                                      reach_ab: row 0 as released; by building (world_even); by 8-cell sector with the
                                      buildings near by (world_near) or the tall ones (world_size) of the sectors not drawn
                                      at any draw distance; row 9 (37748736) by sector alone at any draw distance;
                                      1 << 26 the sectors drawn kept until 128 units past the reach, citydraw.c
                                      sectors_held; 1 << 27 a deck's side left out by the ground at its edge with 4 to
                                      spare, not 8 out with none, citydraw.c buried; 1 << 28 the reach they are kept by
                                      coming down 256 a picture at most, not at once, citydraw.c KEEP_FALL; 1 << 29 on
                                      the side the camera goes to, kept to 4096 past the reach, citydraw.c AHEAD_ON) */
u16 spd_cnt[8] SCRATCH2;           /* A/B: counts for the checks (planet.c; in scratch RAM, out of the memory guard's keep: read them within a frame) */
static void raster_ab(const Poly *p)
{
    if (spd_off & 1)
        raster_ref(p);
    else
        raster(p);
}
#define RASTER raster_ab
#else
#define RASTER raster
#endif

#ifdef MERGE
/* which parts of walls nearer walls hide: the walls go to tex_occlude nearest first, the
   reverse of the order r_flush_fg draws them in (buckets near to far, and in a bucket as
   submitted, as each bucket's list starts with its last) */
static void occlude(void)
{
    tex_cover_clear();
    for (int i = 1; i < nwl; i++) {
        u32 w = wl[i];
        int k = i;
        for (; k > 0 && wl[k - 1] > w; k--)
            wl[k] = wl[k - 1];
        wl[k] = w;
    }
    for (int i = 0; i < nwl; i++) {
        Poly *p = PPTR(wl[i] & 0xffff);
        int n = p->n & 0x3f;
#if defined(SPD_AB) && defined(SPD_COVER)
        /* PROPOSAL (cityspeed; a measuring build only, -DSPD_AB -DSPD_COVER): a wall under so many rows tall casts no
           cover. Bits 23..25 of spd_off choose the height (0: every wall, as released). NOT the same picture: where a
           span of ground starts decides how its cells round, so a pixel or two here and there differs */
        static const u8 hmin[8] = {0, 16, 24, 32, 48, 64, 96, 161};
        int hm = hmin[spd_off >> 23 & 7];
        if (hm) {
            s32 ylo = p->xy[1], yhi = ylo;
            for (int k = 1; k < n; k++) {
                s32 y = p->xy[2 * k + 1];
                if (y < ylo) ylo = y;
                if (y > yhi) yhi = y;
            }
            if (((yhi + 7) >> 4) - ((ylo + 7) >> 4) < hm)
                continue;
        }
#endif
        tex_occlude(p->xy, n, (TexWall *)&p->xy[2 * n]);
    }
    tex_cover_done();
}
#endif

void r_flush_bg(void)
{
#ifdef MERGE
    occlude();
    tex_bg = 1;
#endif
    for (int i = 0; i < nbg; i++)
        RASTER(PPTR(bglist[i]));
#ifdef MERGE
    tex_bg = 0;
#endif
}

int r_bg_count(void) { return nbg; }

#ifndef PS1
/* The background list's latest polygon, drawn flat: from which row down does raster() fill every row from side to
   side? Where its lower part is the screen's sides and bottom ((0, ya) (0, 2560) (3840, 2560) (3840, yb) in turn) and
   its corners run down to them on both sides, each row whose middle is below ya and yb has those sides for its ends:
   pixels 0 to 239. 160: none. */
static int full_from(const Poly *o)
{
    int n = o->n & 0x3f, i0 = -1, i1 = -1, top = 0;
    const s16 *xy = o->xy;
    if (o->n >> 6 || n < 3)
        return 160;
    for (int i = 0; i < n; i++) {
        if (xy[2 * i + 1] == 2560 && xy[2 * i] == 0) i0 = i;
        if (xy[2 * i + 1] == 2560 && xy[2 * i] == 3840) i1 = i;
        if (xy[2 * i + 1] < xy[2 * top + 1]) top = i;
    }
    if (i0 < 0 || i1 < 0)
        return 160;
    /* i0 and i1 next to each other (the bottom edge), and from the top down to them y never goes back up */
    int f = i0 + 1 == n ? 0 : i0 + 1, b = i0 ? i0 - 1 : n - 1, dir = f == i1 ? -1 : b == i1 ? 1 : 0;
    if (!dir)
        return 160;
    int u0 = dir > 0 ? f : b, u1 = dir > 0 ? (i1 ? i1 - 1 : n - 1) : (i1 + 1 == n ? 0 : i1 + 1);
    if (xy[2 * u0] != 0 || xy[2 * u1] != 3840)
        return 160;
    /* (top to i0 the way that misses i1, then top to i1 the other way: a step of n - 1 is one back, wrapped by a
       subtraction, not %, which calls the BIOS's slow divide) */
    int back = dir > 0 ? n - 1 : 1, on = dir > 0 ? 1 : n - 1;
    for (int i = top, k = 0; i != i0; k++) {
        int j = i + back >= n ? i + back - n : i + back;
        if (k > n || j == i1 || xy[2 * j + 1] < xy[2 * i + 1])
            return 160;
        i = j;
    }
    for (int i = top, k = 0; i != i1; k++) {
        int j = i + on >= n ? i + on - n : i + on;
        if (k > n || j == i0 || xy[2 * j + 1] < xy[2 * i + 1])
            return 160;
        i = j;
    }
    s32 ya = (xy[2 * u0 + 1] + 7) >> 4, yb = (xy[2 * u1 + 1] + 7) >> 4;
    return ya > yb ? ya : yb;
}

/* The background polygons from first on, before the latest: the rows the latest fills from side to side
   (full_from) would only be painted over, so each polygon drawn flat whose sides run straight down into those rows
   stops at the first of them: its corners below that row move up to it, along those upright sides, which leaves
   every row above it as it was (raster: the same sides, so the same ends). Others are left whole. The sky under the
   planet's rim, the rim under the planet. */
void r_bg_cut(int first)
{
#ifdef SPD_AB
    if (spd_off & 64)
        return;
#endif
    if (nbg - 1 <= first)
        return;
    int Y = full_from(PPTR(bglist[nbg - 1]));
    if (Y >= 160)
        return;
    s32 cut = Y * 16;
    for (int k = first; k < nbg - 1; k++) {
        Poly *p = PPTR(bglist[k]);
        int n = p->n & 0x3f, low = 0, ok = !(p->n >> 6) && n >= 3;
        s16 *xy = p->xy;
        for (int i = 0; i < n && ok; i++) {
            if (xy[2 * i + 1] <= cut)
                continue;
            low++;
            int a = i + 1 == n ? 0 : i + 1, b = i ? i - 1 : n - 1;      /* (a side up to a corner not below: upright) */
            if ((xy[2 * a + 1] <= cut && xy[2 * a] != xy[2 * i]) || (xy[2 * b + 1] <= cut && xy[2 * b] != xy[2 * i]))
                ok = 0;
        }
        if (!ok || !low || low == n)
            continue;
        for (int i = 0; i < n; i++)
            if (xy[2 * i + 1] > cut)
                xy[2 * i + 1] = cut;
    }
}
#endif

/* far to near: the buckets in use, the highest first, found a word of bits at a time */
#ifdef SPD_AB
void r_flush_fg(void)              /* (in ROM: hot6b has no room for the A/B call's veneer) */
#else
HOT6B void r_flush_fg(void)
#endif
{
    for (int w = NBUCKET / 32 - 1; w >= 0; w--) {
        u32 m = bused[w];
        bused[w] = 0;
        for (int b = w * 32 + 31; m; b--, m <<= 1) {
            if (!(m >> 31))
                continue;
            for (int i = bucket[b]; i; i = PPTR(i)->next)
                RASTER(PPTR(i));
            bucket[b] = 0;
        }
    }
    r_polys = npoly;
}

u8 *r_target(void) { return back; }

void r_pixel(int x, int y, int color)
{
    if ((unsigned)x >= 240 || (unsigned)y >= 160)
        return;
    u16 *p = (u16 *)(back + y * 240 + (x & ~1));
    color = MAPC(color);
    *p = x & 1 ? (*p & 0xff) | (color << 8) : (*p & 0xff00) | color;
}

#ifndef MERGE
void r_flip(void)
{
    vblank_wait();
    REG_DISPCNT = (REG_DISPCNT ^ 0x10) & ~0x80;
    back = (REG_DISPCNT & 0x10) ? (u8 *)0x06000000 : (u8 *)0x0600a000;
}
#endif
