/* Rigid bodies and the surfaces they touch.

   Positions and velocities are in world units << 8 ("fine" units, per tick at 60 ticks a
   second); accelerations in fine units per tick squared. Angular velocity is a world-frame
   vector in 1.18 radians per tick. Mass is 1: forces are accelerations. */
#ifndef PHYSICS_H
#define PHYSICS_H
#include "fx.h"

#define FX 8
#define G_ACC 128                  /* gravity at street level, about 1.4 g */
#define SPACE_LO 12000             /* gravity and air start fading here (units of altitude) */
#define SPACE_HI 24000             /* ... and are gone here: space */

typedef struct {
    V3 pos, vel;
    M3 m;
    V3 w;
    s32 inv_i[3];                  /* 2^24 / moment of inertia (units^2), local x, y, z */
    V3 acc;                        /* force accumulator */
    V3 alpha;                      /* local angular acceleration accumulator, 1.18 */
} Body;

/* f (fine/tick^2) applied at offset r (units, world frame) from the centre of mass */
void body_force(Body *b, V3 r, V3 f);
/* impulse j (fine/tick) at offset r: changes velocity and spin at once */
void body_impulse(Body *b, V3 r, V3 j);
V3 body_point_vel(const Body *b, V3 r);
/* effective mass (256 = 1) of the body at offset r along unit normal n */
s32 body_eff_mass(const Body *b, V3 r, V3 n);
void body_integrate(Body *b);
/* resolve contact of the body point at offset r (units) against solid geometry: returns 1
   on contact and the impact speed (fine/tick) in *impact */
int body_collide(Body *b, V3 r, s32 bounce, s32 friction, s32 *impact);

/* 0 at street level .. 16384 in space */
s32 space_factor(s32 y_units);

enum { SURF_NONE, SURF_GROUND, SURF_LOOP, SURF_DECK, SURF_ROCK, SURF_RAMP, SURF_BRIDGE_RAMP };

typedef struct {
    s32 dist;                      /* fine units */
    V3 n;                          /* surface normal, 1.14 */
    u8 kind;
    u8 idx;                        /* loop: which one */
    u16 ang;                       /* loop: angle around the loop where we touched */
} Hit;

/* the body point at offset r (units) touching the surface h: push it out, bounce and rub;
   returns the impact speed (fine/tick) */
s32 body_contact(Body *b, V3 r, const Hit *h, s32 bounce, s32 friction);
/* Cast from p (fine) along -up up to max (fine) and return the nearest surface hit. */
int ray_surface(V3 p, V3 up, s32 max, Hit *h);
/* If p (fine) is inside solid geometry: depth (fine) and the way out. */
int penetrate(V3 p, Hit *h);
s32 ground_fine(s32 x, s32 z);
/* water (Payback's) bears nothing: a car goes in and sinks. Set, its surface is solid: the
   Arwing's hull skims it (its landing gear never touches it, so it never lands on water) */
extern u8 water_floats;
/* set while the Arwing's hull is tested: Payback's edge walls stop it only where we draw them */
extern u8 ship_hull;
/* Payback's cars go up any slope of its ramps: set (merge.c), so does ours (car.c, ramp_follow).
   A ramp lifts what comes into it straight up, never out through its side. ramp_pass: penetrate
   leaves out ramps (1), and the floors either side of one (2) */
extern u8 ramp_grip, ramp_pass;
/* the surface under p (fine): the ground, or the top of a deck (a bridge) p is above */
s32 surface_fine(V3 p);

/* the space station and asteroids, positioned by space.c */
typedef struct { V3 c; s32 r; } Rock;
extern V3 station_pos;             /* units: centre of the hub */
#define NROCK 12           /* (space.c lays them out) */
extern Rock rocks[NROCK];
extern int nrocks;
#define HUB_HX 1600
#define HUB_HY 500
#define HUB_HZ 1600
/* the docking bay: a hangar inside the hub, open at its front (+z) face */
#define BAY_HX 800
#define BAY_Y0 (-420)
#define BAY_Y1 140
#define BAY_Z0 (-900)                 /* its back wall */
#define BAY_PAD_Z 250                 /* the landing pad's centre */
/* what stands out of the hub's box (models.c draws it; spacegame.c's sg_station_hit makes it solid as the hub is): */
#define ST_TOWER_R 1000               /* the drum on the deck: six sides, corners this far from the middle (flats 866) */
#define ST_TOWER_Y 1110               /* ... its roof */
#define ST_MAST_R 80                  /* the mast on it (it tapers) */
#define ST_MAST_Y 2450                /* ... the top of its beacon */
#define ST_WING_X 3500                /* the solar wings, either side, out to here */
#define ST_WING_Z 430                 /* ... this deep either way */
#define ST_WING_Y0 420                /* ... from here up to the deck (HUB_HY) */
#define ST_KEEL_X 650                 /* the module under the hub: this wide either way */
#define ST_KEEL_Y (-780)              /* ... down to here */
#define ST_KEEL_Z0 (-1500)            /* ... from here */
#define ST_KEEL_Z1 (-980)             /* ... to here */
/* the ring round the hub and its four spokes (models.c builds them from these; spacegame.c makes them solid too): */
#define ST_RING_RO 6600               /* the ring's outer wall: its eight corners this far from the middle (its flats 6097) */
#define ST_RING_RI 5900               /* ... its inner wall's (flats 5450) */
#define ST_RING_Y0 700                /* ... its floor */
#define ST_RING_Y1 1000               /* ... its roof */
#define ST_SPOKE_R0 880               /* a spoke: from this far out (over the tower's roof) to the inner wall's corners' reach */
#define ST_SPOKE_W 110                /* ... this wide either way at its underside */
#define ST_SPOKE_H 130                /* ... its ridge this far over its underside */
#define ST_SPOKE_Y0 (ST_TOWER_Y + 10) /* ... its underside at its inner end */
#define ST_SPOKE_Y1 (ST_RING_Y1 - 150)   /* ... and at its outer end */
extern M3 station_ring;            /* the ring's and the spokes' own frame, as far as they have turned (space.c turns it) */
extern u16 station_ring_a;         /* ... how far that is (65536 a turn) */
extern u8 station_ring_step;       /* ... and the turn the last frame left it to make (space.c's space_tick) */
int station_ring_turn(void);       /* makes that turn, and says how far it was: the first tick of a frame that has to do with the ring */
/* p (fine) inside one of those parts: the depth (fine) and the way out, as for the hub's box (spacegame.c) */
int sg_station_hit(V3 p, Hit *h);
/* ... and the ring and its spokes, which turn and are thin (spacegame.c): the space walker's questions, once a tick and
   then of each of his points' way through it */
int sg_ring_by(V3 p, int reach, int *back);
int sg_ring_came(V3 from, V3 to, int back, Hit *h);
int sg_spoke_side(V3 from, V3 to, int back, int reach, Hit *h);
/* ... and the chase camera's boom, from p out by span (units): how much of it keeps clear of them, of 16384 (all of it when
   both its ends are no higher than ST_CAM_LOW over the hub's centre: merge.c asks that first) */
#define ST_CAM_LOW (ST_RING_Y0 - 100)
s32 sg_cam_reach(V3 p, V3 span);

#endif
