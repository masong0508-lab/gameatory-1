/* Flat-shaded polygon renderer for mode 4 (240x160, 8 bits per pixel, page flipped). */
#ifndef RENDER_H
#define RENDER_H
#include "fx.h"

#define FOCAL_NORMAL 136
#define FOCAL_MAX 176             /* (first person) */
#define FRX 214                   /* cull margins: sqrt(FOCAL_MAX^2 + 121^2) and sqrt(FOCAL_MAX^2 + 81^2), good for every lens (a little wide for the normal one) */
#define FRY 194
extern s32 focal;                         /* the projection scale now: FOCAL_NORMAL, or narrower in first person */
void r_set_focal(s32 f);
#define FOCAL focal               /* projection scale: screen x = 120 + FOCAL * x / z */
#define NEAR 24                   /* near clip plane, units */
#define MAXV 16

typedef struct {
    V3 pos;
    M3 m;
} Camera;

extern Camera cam;
extern u32 frame_count;           /* vblanks, counted by the IRQ handler */
extern int r_polys;               /* polygons drawn last frame */

/* palette index of material m at light 0..3 and fog 0..3 */
#define COLOR(m, l, f) ((m) * 16 + (l) * 4 + (f))

void r_init(void);
void r_begin(void);               /* start a frame: clears the polygon lists */
V3 r_cam(V3 world);               /* world point -> camera space (|d| < 40000) */
V3 r_cam_far(V3 world, int shift);/* same, with the offset scaled down by 2^shift first */
/* camera-space polygon. key: depth for sorting (-1: the average z, -2: the farthest point,
   for surfaces things stand on); bg: draw before everything else, in submission order (sky,
   ground, lots) */
void r_poly(const V3 *v, int n, int color, int key, int bg);
/* Exact clipping fraction (n << 12) / d, for 0 <= n <= d < 2^19 and d != 0. */
u32 r_cut12(u32 n, u32 d);
#ifdef MERGE
/* a convex polygon of up to 26 vertices (a planet's limb); background only, no sort key. Its corners come with their sides
   (r_ocode: bit 0 the near plane, 1 .. 4 the view's right, left, top and bottom; fl: the projection's scale), in buffers of
   NPOLYN of each that are used up in the cutting */
static inline u8 r_ocode(const V3 *p, s32 fl)
{
    s32 zx = p->z * 121, zy = p->z * 81, x = p->x * fl, y = p->y * fl;
    return ((p->z - NEAR) >> 31 & 1) | ((zx - x) >> 31 & 2) | ((zx + x) >> 31 & 4) | ((zy - y) >> 31 & 8) | ((zy + y) >> 31 & 16);
}
#define NPOLYN 32
void r_polyn(V3 *v, u8 *oc, int n, int color, int bg);
void *r_scratch(int bytes);
/* a polygon with Payback's tiles on it (type PT_*, info its TexFloor or TexWall, copied) */
void r_poly_tex(const V3 *v, int n, int color, int key, int bg, int type, const void *info);
/* The city's look (round 3): ONE switch for each change to the picture. On in the GBA game only: the PS1 disc keeps
   the picture it had until each is checked there (define it for the PS1 here; what each needs is said where it is
   used), and the tests that build this for the host check the old submissions: without the switches every line is
   the one it was. In an A/B build (-DSPD_AB) a bit of spd_off turns a change off again: 0x10000 LOOK_ISLAND, 0x20000
   LOOK_CORNERS, 1 << 28 LOOK_WALL_END, 1 << 29 LOOK_UNDERSIDE (render.c's list at spd_off names every bit), and spd_off2's
   8 LOOK_SUNK and 65536 LOOK_WALLMIP. */
#if defined(MERGE) && defined(__arm__) && !defined(PS1)
#define LOOK_ISLAND               /* the island's ground cut exactly at the screen's sides (r_ground; citydraw.c world_draw) */
#define LOOK_CORNERS              /* a building's eight corners, each from one sum (citydraw.c draw_box, wall) */
#define LOOK_WALL_END             /* a wall's end past the tiles' reach grown half a pixel (citydraw.c wall) */
#define LOOK_UNDERSIDE            /* a deck's underside in the dark shade of its own tiles, not its material's (citydraw.c draw_box) */
#define LOOK_SUNK                 /* the walls round a floor below the street in Payback's tiles for them (citydraw.c sunk_wall; world.c) */
#define LOOK_WALLMIP              /* a far wall's columns from its tiles' averages across 8 or 32 texels (tex.c tex_wall) */
#endif
#if defined(MERGE) && defined(PS1)
/* PS1 test disc 12: the two that change what the picture shows, not how the GBA's own pixels are cut. Their code (about 1.9 KB
   of MIPS) has its room in native Stunt Fox's resident code from six helpers that only the ground's set of code calls
   (ps1/merged/natbuild.py OVERLAYS 2). */
#define LOOK_UNDERSIDE
#define LOOK_SUNK
#endif
#ifdef LOOK_ISLAND
/* the level ground from (0, 0) to (e, e) at height 0 as a background floor polygon (type PT_FLOOR, info its TexFloor),
   cut exactly at the screen's sides; the camera is above it */
void r_ground(s32 e, int color, int type, const void *info);
#endif
void r_reset(void);              /* the next frame clears the buckets whole (they carry over between frames) */
int r_key(const V3 *v, int n);   /* the sort key key -1 would give */
extern const u8 *r_pmap;          /* our colours -> the palette on screen (0: the same); colours
                                     from 0x100 up are that palette's own indices */
#endif
#if defined(PS1) && defined(MERGE)
/* The PS1's sky (render.c r_sky; ps1/stage19/ps1rt/ppu12.h): SF_SKY_MARK is the palette index that stands for "sky" in a page, which the
   PS1 shows as its own smooth strips.  Nothing else of ours may put that index into a page: a colour that comes out as it is drawn with
   SF_SKY_TWIN, the index that holds the same colour (SF_SKY_KEEP: render.c's MAPC, draw2d.c's pal_of). */
#define SF_SKY_MARK 224
#define SF_SKY_TWIN 168
#define SF_SKY_KEEP(v) ((v) == SF_SKY_MARK ? SF_SKY_TWIN : (v))
#endif
/* screen-space polygon in 28.4 fixed point (already inside the screen) */
void r_poly2d(const s32 *xy, int n, int color, int key, int bg);
void r_sky(const u16 *colors, const s32 *bounds, int nbands, int ndraw);
void r_back(void);                /* (MERGE) the target page only, for a menu's 2D drawing */
void r_flush_bg(void);            /* draw the background list into the back buffer */
int r_bg_count(void);             /* how many background polygons so far */
void r_bg_cut(int first);         /* leave out of those from first on what the latest fills side to side under them */
#if defined(MERGE) && !defined(PS1)
void r_bg_ground(void);           /* the latest is the city's ground: leave out of the flat ones before it what it paints over */
#endif
void r_flush_fg(void);            /* then everything else, far to near */
#ifdef MERGE
void r_end(void);                 /* the frame's polygons are drawn: give the pool's RAM back */
#endif
void r_flip(void);
void r_pixel(int x, int y, int color);
u8 *r_target(void);                /* the page being drawn */
int fog_of(int z);
extern int r_nofog;               /* fog_of gives 0 (in space) */

#endif
