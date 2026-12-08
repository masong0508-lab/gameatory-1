#include "space.h"
#include "physics.h"
#include "render.h"
#include "palette.h"
#include "model.h"
#include "world.h"
#include "worldwrap.h"
#ifdef MERGE
#include "planet.h"
#endif

#define NSTARS 40
/* The stars, and each asteroid's first turn and spin, come from a small random series. Inside Payback (RAM is
   short) it ran at build time, on this computer (tools/mkconst.py, the host build marked NORMALS_HOST): they
   are ROM const there, bit for bit what space_init gives. rock_m turns every frame, so it stays in RAM. */
#if defined(MERGE) && !defined(NORMALS_HOST)
#define CONST_TABLES
extern const V3 gen_stars[NSTARS], gen_rock_w[NROCK];
extern const u16 gen_rock_yaw[NROCK];
#define stars gen_stars
#define rock_w gen_rock_w
#else
#ifdef NORMALS_HOST
#define HOST_VISIBLE               /* (the dump program reads them) */
#else
#define HOST_VISIBLE static
#endif
HOST_VISIBLE V3 stars[NSTARS] EWRAM_BSS;
HOST_VISIBLE V3 rock_w[NROCK] EWRAM_BSS;
HOST_VISIBLE u16 rock_yaw[NROCK];
#endif
static M3 rock_m[NROCK] EWRAM_BSS;
/* (the ring's turn and its frame are physics.h's station_ring_a and station_ring: what is solid of it turns with what is drawn) */
static int sky_step = -1, sky_pending = -1;

#ifndef CONST_TABLES
static u32 seed = 0x5f0c2b1d;
static s32 rnd(s32 lo, s32 hi)
{
    seed = seed * 1664525 + 1013904223;
    return lo + (s32)((seed >> 8) % (u32)(hi - lo + 1));
}
#endif

/* Where the station hangs, by map (stage2.md 7.1): cells x 2, so a half cell fits; 34000 up. Map 0 is where it always was. */
static const u8 hang[11][2] = {
    {124, 60}, {224, 200}, {60, 60}, {139, 149}, {192, 204}, {90, 40}, {120, 140}, {226, 112}, {128, 128}, {128, 132}, {180, 104},
};
V3 station_at(int map)
{
    if ((unsigned)map >= 11)
        map = 0;
    return v3(hang[map][0] * (CELL / 2), 34000, hang[map][1] * (CELL / 2));
}

u8 sp_map;                                 /* the level's map (planet.c's pl_set) */
/* the one place the station is set, for the planet too (map -1: this level's) */
V3 pl_station(int map)
{
    return station_at(map < 0 ? sp_map : map);
}

/* the asteroids' places round the station */
static const s16 spots[12][4] = {
    {-9000, 2500, 7000, 900}, {8000, -1500, 9000, 1300}, {14000, 3000, -6000, 700},
    {-15000, -2000, -9000, 1500}, {3000, 5000, -15000, 1000}, {-4000, -4000, 16000, 800},
    {20000, 1000, 12000, 1600}, {-21000, 4000, 3000, 1100}, {11000, 6000, 21000, 900},
    {-12000, 7000, -20000, 1400}, {24000, -3000, -18000, 1200}, {0, 9000, 26000, 1500},
};

/* the station, and the asteroids with it, over this map */
void space_station(int map)
{
    station_pos = station_at(map);
    nrocks = NROCK;
    for (int i = 0; i < nrocks; i++) {
        rocks[i].c = world_wrap_point(vadd(station_pos, v3(spots[i][0], spots[i][1], spots[i][2])));
        rocks[i].r = spots[i][3];
    }
}

void space_init(void)
{
#if defined(MERGE) && !defined(NORMALS_HOST)
    space_station(world_grid);
#else
    space_station(0);
#endif
#ifndef CONST_TABLES
    for (int i = 0; i < NSTARS; i++)
        stars[i] = vnorm(v3(rnd(-1000, 1000), rnd(60, 1000), rnd(-1000, 1000)));
#endif
    for (int i = 0; i < nrocks; i++) {
#ifdef CONST_TABLES
        myaw(&rock_m[i], gen_rock_yaw[i]);
#else
        myaw(&rock_m[i], rock_yaw[i] = rnd(0, 65535));
        rock_w[i] = v3(rnd(-60, 60), rnd(-60, 60), rnd(-60, 60));
#endif
    }
    myaw(&station_ring, station_ring_a = 0);
    station_ring_step = 0;
}

void space_tick(int ticks)
{
    if (!ticks) return;
    /* (the turn of the frame before, if no tick of this frame has made it; and this frame's is left for the next one's
       first tick, physics.c's station_ring_turn. A byte holds ten ticks' turn: a frame of more is not one to fly in) */
    station_ring_turn();
    station_ring_step = ticks <= 10 ? 24 * ticks : 240;
}

static u8 lerp8(int a, int b, int t) { return a + (b - a) * t / 16; }

#ifdef MERGE
/* Inside Payback the sky is drawn in Payback's own blues: its palette has a ramp from pale
   sky to the black of night, so the palette never has to change. Higher up, each band steps
   down the ramp, one shade at a time. */
static const u8 sky_ramp[22] = {193, 194, 195, 196, 197, 198, 199, 200, 201, 202, 203, 204, 205, 206, 207,
                                240, 241, 242, 243, 244, 245, 246};
static const u8 sky_day[5] = {5, 4, 3, 2, 1}, sky_space[5] = {21, 19, 15, 12, 9};   /* zenith .. horizon */
/* Existing Payback blues: the deepest band matches the mean water reflection. */
static const u8 sea_ramp[4] = {1, 2, 4, 5};
/* Corona City by night: Payback's night palette makes the ramp above only a little darker, but its
   water then shows a black, starry sky (that reflection averages under 1 of 31). So by night the
   sky goes from black overhead to a deep blue at the horizon (0,0,0 .. 0,2,15 in that palette)
   and the sea bands are the water's black. Climbing, it steps toward space as by day: the two
   ramps are almost the same. */
static const u8 sky_night[5] = {21, 18, 13, 12, 10}, sea_night[4] = {18, 19, 20, 21};
int sf_night(void);                /* merge.c: Payback's night palette is on */
#ifdef SPD_AB
extern u32 spd_off2;               /* (render.c: an A/B build's switches; 4 draws the night in the day's blues, as before) */
#define NIGHT_SKY (!(spd_off2 & 4) && sf_night())
#else
#define NIGHT_SKY sf_night()
#endif
#endif

void sky_draw(s32 alt)
{
    /* how far toward space the sky is, 0..16, with 300 units of slack either way so that
       hovering at the edge of a step does not switch it back and forth */
    int up = (alt - 3300) * 16 / 21000, down = (alt - 2700) * 16 / 21000;
    if (up > 16) up = 16;
    if (down < 0) down = 0;
    int t = sky_step < 0 ? (up > 0 ? up : 0) : sky_step < up ? up : sky_step > down ? down : sky_step;
    if (t != sky_step) {
        sky_step = t;
        sky_pending = t;
    }
#ifdef MERGE
    u16 cols[9];
    int night = NIGHT_SKY;
    const u8 *sky = night ? sky_night : sky_day, *sea = night ? sea_night : sea_ramp;
    for (int k = 0; k < 5; k++)
        cols[k] = 0x100 | sky_ramp[sky[k] + (sky_space[k] - sky[k]) * t / 16];
    for (int k = 0; k < 4; k++)
        cols[5 + k] = 0x100 | sky_ramp[sea[k]];
#else
    static const u16 cols[] = {0, 3, 7, 11, 15, COLOR(M_GLASS, 1, 3), COLOR(M_GLASS, 1, 2), COLOR(M_GLASS, 1, 1),
                               COLOR(M_GLASS, 1, 0)};
#endif
    static const s32 bounds[] = {9000, 5000, 2500, 800, 0, -300, -1200, -3000};
    /* All of the bands, every frame, also the ones the city should cover: wherever it does not
       (past the draw distance, a gap between two faces) the page would otherwise still show
       what was drawn there two frames ago, smeared copies of old frames */
#ifdef MERGE
    /* from a few thousand units up the planet takes over below the horizon: the sky above it, the
       planet's rings (planet.c) over that, the whole screen covered by one or the other */
    pl_night = night;
    if (pl_begin(alt)) {
        pl_draw(cols, bounds);
        return;
    }
#endif
    r_sky(cols, bounds, 9, 9);
}

int palette_commit(void)
{
#ifdef MERGE
    return 0;                      /* (inside Payback the palette is Payback's, never changed) */
#endif
    if (sky_pending < 0)
        return 0;
    int t = sky_pending;
    sky_pending = -1;
    static const u8 zd[3] = {6, 12, 26}, hd[3] = {22, 26, 30}, fd[3] = {22, 26, 30};
    static const u8 zs[3] = {0, 0, 2}, hs[3] = {5, 8, 20}, fs[3] = {9, 11, 20};
    u8 z[3], h[3], f[3];
    for (int k = 0; k < 3; k++) {
        z[k] = lerp8(zd[k], zs[k], t);
        h[k] = lerp8(hd[k], hs[k], t);
        f[k] = lerp8(fd[k], fs[k], t);
    }
    palette_set(z, h, f);
    return 1;
}

#ifdef SPD_AB
extern u32 spd_off;                 /* (render.c: an A/B build's bits that turn speedups off, to check them by) */
#endif

void stars_draw(s32 alt)
{
    if (alt < 9000)
        return;
    int lim = alt > 20000 ? NSTARS : NSTARS * (alt - 9000) / 11000;
    for (int i = 0; i < lim; i++) {
        V3 d = stars[i];
        s32 z = vdot(cam.m.f, d);
        if (z < 3000)
            continue;
        s32 x = vdot(cam.m.r, d), y = vdot(cam.m.u, d), X = FOCAL * x, Y = FOCAL * y;
        /* (off the screen, both pixels, when X / z is 120 or more or -122 or less, or Y / z 81 or more or -80 or less:
           told without the divides, which the BIOS does slowly; z > 0, so exactly the stars r_pixel would leave out) */
#ifdef SPD_AB
        if (!(spd_off & 16))
#endif
        if (X >= 120 * z || X <= -122 * z || Y >= 81 * z || Y <= -80 * z)
            continue;
        int sx = 120 + X / z, sy = 80 - Y / z;
        int c = i & 3 ? COLOR(M_SHIP, 3, 0) : COLOR(M_ACCENT, 3, 0);
        r_pixel(sx, sy, c);
        r_pixel(sx + 1, sy, c);
    }
}

static s32 iabs(s32 v) { return v < 0 ? -v : v; }

/* the station's parts (models.c) */
extern MODEL_ROM Model mdl_hubn, mdl_hubd, mdl_tower, mdl_towerd, mdl_mast, mdl_ringd, mdl_keel, mdl_bayw, mdl_bayf;
#define ST_NEAR 7000               /* nearer than this along every axis: the details, the mouth open on the hangar */
#define ST_RING_NEAR 8700          /* the ring's own band of windows: nearer than this to the middle by the measure of its
                                      walls' flats (they stand 6097 out), whichever way it has turned */
#define ST_HUB_R 3600              /* the hub and what stands on it, round its middle (the wings reach 3500) */
#define ST_BAY_SEEN 5000           /* in front of the mouth nearer than this: what is on the bay's walls and floor */

/* Fox Station: from afar a box with its mouth lit, the tower, the mast, the keel and the ring round them; near, the
   details too, and in front of the mouth the hangar in it; inside, the hangar and the ring alone. A part the hub hides
   from where the camera is (the tower from under the deck, unless far enough out to see over its edge) is left out.
   (Of the faces in one bucket the first drawn ends on top: what stands on another part goes first.) */
static void station_draw(V3 d, s32 far)
{
    static const M3 still = {{ONE, 0, 0}, {0, ONE, 0}, {0, 0, ONE}};
    Place pl;
    s32 cx = -d.x, cy = -d.y, cz = -d.z;           /* the camera, from the station's middle */
    int near = !far && iabs(cx) < ST_NEAR && iabs(cy) < ST_NEAR && iabs(cz) < ST_NEAR;
    int inside = iabs(cx) < HUB_HX && iabs(cy) < HUB_HY && iabs(cz) < HUB_HZ;
    model_body = M_CAR;                            /* (the solar wings: M_CAR's own blues) */
    /* (from the back of the bay, the docked camera, the ring is behind the bay's ceiling) */
    if (!(inside && cz < 0) && model_place(&pl, station_pos, &station_ring, 256, far, mdl_ring.radius)) {
        /* its band of windows: by how far out the camera is from the ring's wall, not by ST_NEAR's box. The box's sides
           are 900 units off a wall of the ring that faces along x or z, which is where the camera is when the Arwing is at
           that wall (it is solid): the band came and went as the Arwing bumped it */
        s32 ax = iabs(cx), az = iabs(cz), out = ax > az ? ax : az, dg = (ax + az) * 11585 >> 14;
        if (!far && !inside && iabs(cy) < ST_NEAR && (out > dg ? out : dg) < ST_RING_NEAR)
            model_draw(&mdl_ringd, &pl);
        model_draw(&mdl_ring, &pl);
    }
    if (!model_place(&pl, station_pos, &still, 256, far, ST_HUB_R))
        return;
    if (inside) {                                  /* in the hangar, or flying through its mouth */
        model_draw(&mdl_bayf, &pl);
        model_draw(&mdl_bayw, &pl);
        model_draw(&mdl_bay, &pl);
        return;
    }
    s32 span = iabs(cx) + iabs(cz);                /* (at least as far out as the camera is) */
    int above = cy > HUB_HY;
    /* over the deck's edge (the hub's half width out) to the tower's roof, the mast's top; under the hub's to the keel */
    int tower = above || (ST_TOWER_Y - cy) * (HUB_HX - ST_TOWER_R) <= (ST_TOWER_Y - HUB_HY) * (span - ST_TOWER_R);
    int mast = above || (ST_MAST_Y - cy) * HUB_HX <= (ST_MAST_Y - HUB_HY) * span;
    int keel = cy < -HUB_HY || (cy + HUB_HY) * (HUB_HX + ST_KEEL_Z0) <= (-HUB_HY - ST_KEEL_Y) * (span - HUB_HX);
    if (above) {
        if (mast)
            model_draw(&mdl_mast, &pl);
        if (near)
            model_draw(&mdl_towerd, &pl);
        model_draw(&mdl_tower, &pl);
    } else if (keel)
        model_draw(&mdl_keel, &pl);
    if (near) {
        model_draw(&mdl_hubd, &pl);
        model_draw(&mdl_hubn, &pl);
    } else
        model_draw(&mdl_hub, &pl);
    if (above) {
        if (keel)
            model_draw(&mdl_keel, &pl);
    } else {
        if (tower) {
            if (near)
                model_draw(&mdl_towerd, &pl);
            model_draw(&mdl_tower, &pl);
        }
        if (mast)
            model_draw(&mdl_mast, &pl);
    }
    if (near && cz > HUB_HZ) {                     /* the hangar, seen through its mouth (what is on its walls and floor */
        if (cz < HUB_HZ + ST_BAY_SEEN) {          /* only from nearer: further out the mouth is a few pixels high) */
            model_draw(&mdl_bayf, &pl);
            model_draw(&mdl_bayw, &pl);
        }
        model_draw(&mdl_bay, &pl);
    }
}

void space_draw(void)
{
    if (cam.pos.y < 6000)
        return;
    Place pl;
    V3 d = vsub(station_pos, cam.pos);
    s32 far = (d.x > 40000 || d.x < -40000 || d.y > 40000 || d.y < -40000 || d.z > 40000 || d.z < -40000) ? 2 : 0;
    station_draw(d, far);
    for (int i = 0; i < nrocks; i++) {
        V3 e = vsub(rocks[i].c, cam.pos);
        if (e.x > 30000 || e.x < -30000 || e.y > 30000 || e.y < -30000 || e.z > 30000 || e.z < -30000)
            continue;
#ifdef SPD_AB
        if (spd_off & 256) {                                /* (every rock in reach spins, seen or not, as before) */
            mrotate(&rock_m[i], rock_w[i]);
            if (model_place(&pl, rocks[i].c, &rock_m[i], rocks[i].r, 0, mdl_rock.radius))
                model_draw(&mdl_rock, &pl);
            continue;
        }
#endif
        /* a rock out of sight keeps still till it is seen, as a far one does (whether it is in sight goes by where it is
           and how big, not how it is turned): its spin, two square roots and two divides, is for the ones drawn */
        if (!model_place(&pl, rocks[i].c, &rock_m[i], rocks[i].r, 0, mdl_rock.radius))
            continue;
        mrotate(&rock_m[i], rock_w[i]);
        model_place(&pl, rocks[i].c, &rock_m[i], rocks[i].r, 0, mdl_rock.radius);
        model_draw(&mdl_rock, &pl);
    }
}
