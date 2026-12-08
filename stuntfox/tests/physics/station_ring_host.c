/* Fox Station's ring and spokes are solid: fly the production Arwing at them from every side at a boosted tick's pace,
   ask the space walker's point test all round them, let the ring turn into a hull and into a space walker (who also
   drifts onto them, slides down a spoke's roof and off its edge), and fly through the medal over the beacon. The shapes
   here are worked out again in floating point from physics.h's sizes, not taken from the game's code. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include "../../src/spacegame.c"

#define PI 3.14159265358979323846
#define SQRT_HALF 0.70710678118654752440

u32 frame_count;
u8 sw_moon_near;
void s2_ev(int event, int a, int b) { (void)event; (void)a; (void)b; }
int sw_on(void) { return 0; }
int sw_solid(V3 p, Hit *h) { (void)p; (void)h; return 0; }

static int failures;
static int ring_angle;                       /* how far the ring has turned (65536 a turn) */

static void fail(const char *what, double a, double b)
{
    printf("%s (ring turned %d): %g %g\n", what, ring_angle, a, b);
    failures++;
}

static void turn_ring(int a)
{
    ring_angle = a & 0xffff;
    myaw(&station_ring, station_ring_a = ring_angle);
    station_ring_step = 0;
}

/* the end of a frame of `ticks` ticks, as space.c's space_tick makes it: the ring's turn is left for the next frame's
   first tick (physics.c's station_ring_turn) */
static void frame_turn(int ticks)
{
    station_ring_turn();
    station_ring_step = 24 * ticks;
    ring_angle = (station_ring_a + station_ring_step) & 0xffff;
}

/* ---- the shapes again, in the ring's own frame (turned as the game's table of sines has it: a 4096th of a turn at a time,
   which is what it draws the ring by as well) ---- */
#define COS22 0.92387953251128674
static void to_ring(double wx, double wy, double wz, double *x, double *y, double *z)
{
    double s = station_ring.f.x / 16384.0, c = station_ring.f.z / 16384.0;
    double dx = wx - station_pos.x, dz = wz - station_pos.z;
    *x = c * dx - s * dz, *y = wy - station_pos.y, *z = s * dx + c * dz;
}

/* how deep a point (in the ring's frame, units) is in the ring or a spoke: over 0 inside (to the nearest face), under 0 outside */
static double depth_in_ring(double x, double y, double z)
{
    double q = fmax(fmax(fabs(x), fabs(z)), (fabs(x) + fabs(z)) * SQRT_HALF);
    double best = fmin(fmin(ST_RING_RO * COS22 - q, q - ST_RING_RI * COS22), fmin(ST_RING_Y1 - y, y - ST_RING_Y0));
    for (int axis = 0; axis < 2; axis++) {
        double t = axis ? z : x, r = fabs(axis ? x : z);
        double v = y - (ST_SPOKE_Y0 - (r - ST_SPOKE_R0) * (ST_SPOKE_Y0 - ST_SPOKE_Y1) / (double)(ST_RING_RI - ST_SPOKE_R0));
        double roof = (ST_SPOKE_W * ST_SPOKE_H - ST_SPOKE_H * fabs(t) - ST_SPOKE_W * v) / hypot(ST_SPOKE_W, ST_SPOKE_H);
        best = fmax(best, fmin(fmin(v, roof), fmin(r - ST_SPOKE_R0, ST_RING_RI - r)));
    }
    return best;
}

static double depth(double wx, double wy, double wz)      /* ... a point of the world's */
{
    double x, y, z;
    to_ring(wx, wy, wz, &x, &y, &z);
    return depth_in_ring(x, y, z);
}

static V3 from_ring(double x, double y, double z)         /* a place given in the ring's frame, in the world's (units) */
{
    double s = station_ring.f.x / 16384.0, c = station_ring.f.z / 16384.0;
    return v3(station_pos.x + (s32)lround(c * x + s * z), station_pos.y + (s32)lround(y), station_pos.z + (s32)lround(-s * x + c * z));
}

static void dir_from_ring(double x, double y, double z, double *o)
{
    double s = station_ring.f.x / 16384.0, c = station_ring.f.z / 16384.0, l = sqrt(x * x + y * y + z * z);
    o[0] = (c * x + s * z) / l, o[1] = y / l, o[2] = (-s * x + c * z) / l;
}

/* ---- the Arwing ---- */
static void hull_point(const Ship *s, int i, double *o)
{
    V3 r = i < 10 ? mlocal(&s->b.m, hull_at[i]) : v3(0, 0, 0);
    o[0] = s->b.pos.x / 256.0 + r.x, o[1] = s->b.pos.y / 256.0 + r.y, o[2] = s->b.pos.z / 256.0 + r.z;
}

/* a ship at `at` flying along `dir` (the world's), nose first, at `speed` units a tick */
static void aim(Ship *s, V3 at, const double *dir, int speed)
{
    ship_reset(s, at, 0);
    s->b.pos = v3(at.x << FX, at.y << FX, at.z << FX);    /* (ship_reset stands it on its gear, 120 up) */
    s->gear = 0;
    V3 f = v3((s32)lround(dir[0] * ONE), (s32)lround(dir[1] * ONE), (s32)lround(dir[2] * ONE));
    V3 up = iabs(f.y) > 15000 ? v3(0, 0, ONE) : v3(0, ONE, 0);
    s->b.m.f = vnorm(f);
    s->b.m.r = vnorm(vcross(up, s->b.m.f));
    s->b.m.u = vcross(s->b.m.f, s->b.m.r);
    s->b.vel = v3((s32)lround(dir[0] * speed * 256), (s32)lround(dir[1] * speed * 256), (s32)lround(dir[2] * speed * 256));
}

/* one tick as the game takes it; then nothing of the hull may be deep in the ring or a spoke, and nothing of it may have
   gone through one on the way (its way from the last tick's place is walked in small steps) */
static double worst_depth, worst_any;
static int hull_points = 11;                 /* (the ten corners and the middle; 10: the corners alone) */
static int advance(Ship *s, u16 keys, const char *what)
{
    double was[11][3], now[3];
    int bad = 0;
    for (int i = 0; i < 11; i++)
        hull_point(s, i, was[i]);
    V3 start = s->b.pos;
    M3 start_m = s->b.m;
    ship_update(s, keys);
    station_parts(s, start, &start_m);
    for (int i = 0; i < hull_points; i++) {
        hull_point(s, i, now);
        double dip = -1e9, end = 0;
        for (int k = 1; k <= 24; k++) {
            double t = k / 24.0;
            end = depth(was[i][0] + (now[0] - was[i][0]) * t, was[i][1] + (now[1] - was[i][1]) * t, was[i][2] + (now[2] - was[i][2]) * t);
            if (end > dip)
                dip = end;
        }
        if (hull_points == 11 && dip > worst_depth)
            worst_depth = dip;
        if (hull_points == 10 && dip > worst_any)
            worst_any = dip;
        /* nose first, nothing of it goes in further than a put back leaves it. Lying any way (the corners alone), two
           corners can close on a part from two sides as the hull turns, and one of them is left in it till the turning
           has stopped: but none goes through the ring's wall (150 to its middle), and none through the thick of a
           spoke (51 to its middle) and out the other side */
        if (!bad && (hull_points == 11 ? dip > 30 : dip > 80 || (dip > 30 && end < -6 && depth(was[i][0], was[i][1], was[i][2]) < -4))) {
            fail(what, i, dip);
            bad = 1;
        }
    }
    return bad;
}

/* fly at a place on the ring or a spoke (given in the ring's frame) from 900 units off along `dir` (the ring's frame too):
   it must be met hard, and (advance) nothing of the ship may go into it or through it. Or, where there is nothing, the
   ship must fly on untouched */
static void fly_at(const char *what, double x, double y, double z, double dx, double dy, double dz, int speed, int hit)
{
    Ship s = {0};
    double dir[3];
    dir_from_ring(dx, dy, dz, dir);
    V3 to = from_ring(x, y, z);
    int back = 900;                               /* (the nose is 400 ahead of the middle) */
    aim(&s, v3(to.x - (s32)lround(dir[0] * back), to.y - (s32)lround(dir[1] * back), to.z - (s32)lround(dir[2] * back)), dir, speed);
    s32 impact = 0;
    double far = -1e9;
    for (int t = 0; t < 30; t++) {
        if (advance(&s, KEY_A, what))
            return;
        if (s.impact > impact)
            impact = s.impact;
        V3 c = ship_at(&s);
        double along = (c.x - to.x) * dir[0] + (c.y - to.y) * dir[1] + (c.z - to.z) * dir[2];
        if (along > far)
            far = along;
    }
    if (hit && impact < (speed < 160 ? speed / 2 : 80) << FX)
        fail(what, impact / 256.0, -1);
    if (!hit && (impact || far < 600))
        fail(what, impact / 256.0, far);
}

static void flights(void)
{
    static const int speeds[3] = {245, 175, 60};
    for (int k = 0; k < 3; k++) {
        int v = speeds[k];
        /* the ring's wall: its roof, its floor, its outer and its inner side; on a flat that faces along x and one half way round */
        for (int flat = 0; flat < 2; flat++) {
            double c = flat ? SQRT_HALF : 1, s = flat ? SQRT_HALF : 0, mid = (ST_RING_RO + ST_RING_RI) * COS22 / 2;
            double out = ST_RING_RO * COS22, in = ST_RING_RI * COS22, y = (ST_RING_Y0 + ST_RING_Y1) / 2.0;
            /* (a little to one side of the flat's middle: the spokes meet the inner wall there) */
            double ox = -s * 700, oz = c * 700;
            fly_at("down onto the ring's roof", c * mid + ox, ST_RING_Y1, s * mid + oz, 0, -1, 0, v, 1);
            fly_at("up under the ring's floor", c * mid + ox, ST_RING_Y0, s * mid + oz, 0, 1, 0, v, 1);
            fly_at("in at the ring's outer wall", c * out + ox, y, s * out + oz, -c, 0, -s, v, 1);
            fly_at("out at the ring's inner wall", c * in + ox, y, s * in + oz, c, 0, s, v, 1);
            fly_at("slanting down onto the ring's roof", c * mid + ox, ST_RING_Y1, s * mid + oz, -c, -1, -s, v, 1);
            fly_at("slanting up and out under the ring's floor", c * mid + ox, ST_RING_Y0, s * mid + oz, c, 1, s, v, 1);
        }
        /* a spoke: across it either way, down onto its ridge, up under it, slanting; at three places along it and on all four */
        for (int arm = 0; arm < 4; arm++)
            for (int at = 0; at < 6; at++) {
                /* (from below only out past the hub and the solar wings, which would be met first) */
                double r = at == 0 ? 1500 : at == 1 ? 3200 : at == 2 ? 5000 : at == 3 ? 3900 : at == 4 ? 4500 : 5100;
                double ax = arm == 1 ? 1 : arm == 3 ? -1 : 0, az = arm == 0 ? 1 : arm == 2 ? -1 : 0;   /* along it */
                double cx = az, cz = -ax;                                                            /* across it */
                double floor = ST_SPOKE_Y0 - (r - ST_SPOKE_R0) * (ST_SPOKE_Y0 - ST_SPOKE_Y1) / (double)(ST_RING_RI - ST_SPOKE_R0);
                double y = floor + ST_SPOKE_H / 2.0;
                if (at < 3) {
                    fly_at("across a spoke", ax * r, y, az * r, cx, 0, cz, v, 1);
                    fly_at("across a spoke the other way", ax * r, y, az * r, -cx, 0, -cz, v, 1);
                    fly_at("down onto a spoke's ridge", ax * r, floor + ST_SPOKE_H, az * r, 0, -1, 0, v, 1);
                    fly_at("slanting down across a spoke", ax * r, y, az * r, cx, -1, cz, v, 1);
                    fly_at("across a spoke and along it", ax * r, y, az * r, cx + ax, 0, cz + az, v, 1);
                } else {
                    fly_at("up under a spoke", ax * r, floor, az * r, 0, 1, 0, v, 1);
                    fly_at("slanting up across a spoke", ax * r, y, az * r, -cx, 1, -cz, v, 1);
                    fly_at("slanting up across a spoke the other way", ax * r, y, az * r, cx, 1, cz, v, 1);
                }
            }
        /* and where there is nothing: down through the ring's middle between two spokes, under the ring, over it, past its
           outside, and between the spokes' ridges and the mast's height */
        fly_at("down between two spokes", 3000, 1000, 3000, 0, -1, 0, v, 0);          /* (out past the solar wings) */
        fly_at("up between two spokes", -3100, 1000, 2900, 0, 1, 0, v, 0);
        fly_at("under the ring", 5700, ST_RING_Y0 - 400, 900, 0, 0, 1, v, 0);
        fly_at("over the ring", 5700, ST_RING_Y1 + 400, 900, 0, 0, 1, v, 0);
        fly_at("past the ring's outside", ST_RING_RO + 500, 850, 0, 0, 0, 1, v, 0);
        fly_at("over a spoke", 0, ST_SPOKE_Y0 + ST_SPOKE_H + 400, 3000, 1, 0, 0, v, 0);
        fly_at("under a spoke", 0, ST_SPOKE_Y1 - 400, 4500, 1, 0, 0, v, 0);
    }
}

/* ---- a hull that lies any way to its flight (belly first, a wing tip first, tail first, turning as it goes): whatever
   corner of it comes to the ring or a spoke is met there, and none goes in. (Only its corners are solid, as against all
   else in the game: a spoke can pass between two of them, so its middle is not asked here) ---- */
static u32 dice = 12345;
static double rnd01(void) { dice = dice * 1664525 + 1013904223; return (dice >> 8) / 16777216.0; }

static void tumbling(void)
{
    /* (not DOWN: with the nose up ship_update asks how high the ground is, and there is no city here) */
    static const u16 keys[] = {0, KEY_A, KEY_LEFT, KEY_RIGHT, KEY_UP, KEY_A | KEY_LEFT, KEY_R, KEY_L};
    int met = 0, tried = 0;
    hull_points = 10;
    for (int n = 0; n < 6000; n++) {
        turn_ring((int)(rnd01() * 65536));
        double x, y, z;                              /* a place in the ring's wall or in a spoke (the ring's frame) */
        if (n & 1) {
            double a = rnd01() * 2 * PI, r = 5500 + rnd01() * 1000;
            x = r * cos(a), z = r * sin(a), y = ST_RING_Y0 + rnd01() * (ST_RING_Y1 - ST_RING_Y0);
        } else {
            double w = 1000 + rnd01() * 4800, t = (rnd01() - 0.5) * 180;
            int arm = n >> 1 & 3;
            double fl = ST_SPOKE_Y0 - (w - ST_SPOKE_R0) * (ST_SPOKE_Y0 - ST_SPOKE_Y1) / (double)(ST_RING_RI - ST_SPOKE_R0);
            x = arm == 1 ? w : arm == 3 ? -w : t, z = arm == 0 ? w : arm == 2 ? -w : t, y = fl + rnd01() * 60;
        }
        /* flying at it from 600 to 900 off, from any side; lying any way */
        double dir[3], u = rnd01() * 2 - 1, a = rnd01() * 2 * PI, h = sqrt(1 - u * u);
        dir[0] = h * cos(a), dir[1] = u, dir[2] = h * sin(a);
        int speed = n % 3 == 0 ? 245 : n % 3 == 1 ? 120 : 40, off = 600 + (int)(rnd01() * 300);
        V3 to = from_ring(x, y, z);
        Ship s = {0};
        aim(&s, v3(to.x - (s32)lround(dir[0] * off), to.y - (s32)lround(dir[1] * off), to.z - (s32)lround(dir[2] * off)), dir, speed);
        double fu = rnd01() * 2 - 1, fa = rnd01() * 2 * PI, fh = sqrt(1 - fu * fu), roll = rnd01() * 2 * PI;
        V3 f = vnorm(v3((s32)lround(fh * cos(fa) * ONE), (s32)lround(fu * ONE), (s32)lround(fh * sin(fa) * ONE)));
        V3 up = iabs(f.y) > 15000 ? v3(0, 0, ONE) : v3(0, ONE, 0);
        V3 r0 = vnorm(vcross(up, f)), u0 = vcross(f, r0);
        s.b.m.f = f;
        s.b.m.r = vnorm(vadd(vscale(r0, (s32)lround(cos(roll) * ONE)), vscale(u0, (s32)lround(sin(roll) * ONE))));
        s.b.m.u = vcross(s.b.m.f, s.b.m.r);
        int clear = 1;
        for (int i = 0; i < 10 && clear; i++) {
            double o[3];
            hull_point(&s, i, o);
            clear = depth(o[0], o[1], o[2]) < -6;
        }
        if (!clear)
            continue;                                /* (it would start in something) */
        tried++;
        int hit = 0;
        for (int t = 0; t < 14; t++) {
            if (advance(&s, keys[n % (sizeof keys / sizeof keys[0])], "a hull lying any way to its flight went into the ring or a spoke"))
                break;
            hit |= s.impact > 0;
        }
        met += hit;
    }
    hull_points = 11;
    if (tried < 3000 || met < 800)
        fail("the hulls lying any way did not try enough", tried, met);
}

/* ---- the cheap looks that spare the work: where one says "not by the ring", nothing within what it was asked about may
   be in the ring or a spoke; and the hull's reach up and down holds every corner, however it lies ---- */
static void looks(void)
{
    for (int n = 0; n < 300000; n++) {
        double x = (rnd01() - 0.5) * 15000, z = (rnd01() - 0.5) * 15000, y = 200 + rnd01() * 1600;
        if (n & 1) {                                 /* (half of them by a spoke) */
            double r = 300 + rnd01() * 6000, t = (rnd01() - 0.5) * 900;
            int arm = n >> 1 & 3;
            x = arm == 1 ? r : arm == 3 ? -r : t, z = arm == 0 ? r : arm == 2 ? -r : t;
        }
        s32 m = (s32)(rnd01() * (n % 7 ? 120 : 900)), up = (s32)(rnd01() * (n % 5 ? 150 : 700)), dn = (s32)(rnd01() * (n % 5 ? 150 : 700));
        V3 l = v3((s32)lround(x), (s32)lround(y), (s32)lround(z));
        if (ring_near(l, m, up, dn))
            continue;
        for (int k = 0; k < 12; k++) {               /* (sideways no further than m, any way; up and down as far as said) */
            double a = rnd01() * 2 * PI, r = (k < 4 ? 1 : rnd01()) * m, dy = k & 1 ? rnd01() * up : -rnd01() * dn;
            if (k == 2) dy = up;
            if (k == 3) dy = -dn;
            double d = depth_in_ring(l.x + r * cos(a), l.y + dy, l.z + r * sin(a));
            if (d > 0.5) {
                printf("(at %d %d %d, %d sideways, %d up, %d down) ", l.x, l.y, l.z, m, up, dn);
                fail("the cheap look says nothing is near, and something is", d, k);
                return;
            }
        }
    }
    for (int n = 0; n < 20000; n++) {
        double fu = rnd01() * 2 - 1, fa = rnd01() * 2 * PI, fh = sqrt(1 - fu * fu), roll = rnd01() * 2 * PI;
        M3 m;
        m.f = vnorm(v3((s32)lround(fh * cos(fa) * ONE), (s32)lround(fu * ONE), (s32)lround(fh * sin(fa) * ONE)));
        V3 ref = iabs(m.f.y) > 15000 ? v3(0, 0, ONE) : v3(0, ONE, 0);
        V3 r0 = vnorm(vcross(ref, m.f)), u0 = vcross(m.f, r0);
        m.r = vnorm(vadd(vscale(r0, (s32)lround(cos(roll) * ONE)), vscale(u0, (s32)lround(sin(roll) * ONE))));
        m.u = vcross(m.f, m.r);
        s32 up, dn;
        hull_reach(&m, &up, &dn);
        for (int i = 0; i < 10; i++) {
            V3 r = mlocal(&m, hull_at[i]);
            if (r.y > up || r.y < -dn || (double)r.x * r.x + (double)r.z * r.z > 440.0 * 440.0) {
                fail("a corner of the hull stands further out than its reach says", i, r.y);
                return;
            }
        }
    }
}

/* ---- the space walker's question: is this point in something, how deep, which way out ---- */
/* (a point that stays where it is: in the ring or a spoke by the same question as his points' ways, else in the tower,
   the mast, a wing or the keel) */
static int felt(V3 fine, Hit *h) { return sg_ring_came(fine, fine, 0, h) || sg_station_hit(fine, h); }

/* a point 10 inside a face (given in the ring's frame, with the way out of that face there): felt, 10 deep, that way out */
static void a_face(const char *what, double x, double y, double z, double nx, double ny, double nz)
{
    double n[3];
    dir_from_ring(nx, ny, nz, n);
    V3 w = from_ring(x - 10 * nx, y - 10 * ny, z - 10 * nz);
    Hit h;
    if (!felt(v3(w.x << FX, w.y << FX, w.z << FX), &h)) {
        fail(what, 0, 0);
        return;
    }
    double dot = (h.n.x * n[0] + h.n.y * n[1] + h.n.z * n[2]) / 16384.0;
    if (dot < 0.999 || fabs(h.dist / 256.0 - 11) > 2.5)
        fail(what, dot, h.dist / 256.0);
}

static void points(void)
{
    /* each face: a little inside it, the way out is that face's and the depth is right */
    double mid = (ST_RING_RO + ST_RING_RI) * COS22 / 2, out = ST_RING_RO * COS22, in = ST_RING_RI * COS22, h2 = SQRT_HALF;
    a_face("the ring's roof", mid, ST_RING_Y1, 900, 0, 1, 0);
    a_face("the ring's floor", -900, ST_RING_Y0, -mid, 0, -1, 0);
    a_face("the ring's outer wall, a flat along x", out, 850, 1200, 1, 0, 0);
    a_face("the ring's outer wall, a flat along z", -1200, 850, -out, 0, 0, -1);
    a_face("the ring's outer wall, a flat half way", out * h2 + 300, 850, out * h2 - 300, h2, 0, h2);
    a_face("the ring's outer wall, another flat half way", -out * h2 + 300, 850, out * h2 + 300, -h2, 0, h2);
    a_face("the ring's inner wall, a flat along x", -in, 850, 900, 1, 0, 0);
    a_face("the ring's inner wall, a flat half way", in * h2 - 200, 850, -in * h2 - 200, -h2, 0, h2);
    for (int arm = 0; arm < 4; arm++) {
        double r = 2000 + 900 * arm, ax = arm == 1 ? 1 : arm == 3 ? -1 : 0, az = arm == 0 ? 1 : arm == 2 ? -1 : 0, cx = az, cz = -ax;
        double floor = ST_SPOKE_Y0 - (r - ST_SPOKE_R0) * (ST_SPOKE_Y0 - ST_SPOKE_Y1) / (double)(ST_RING_RI - ST_SPOKE_R0);
        double su = ST_SPOKE_H / hypot(ST_SPOKE_W, ST_SPOKE_H), sv = ST_SPOKE_W / hypot(ST_SPOKE_W, ST_SPOKE_H);
        a_face("a spoke's underside", ax * r + cx * 20, floor, az * r + cz * 20, 0, -1, 0);
        /* (half way up one side of its roof, and the other) */
        a_face("a spoke's roof, one side", ax * r + cx * ST_SPOKE_W / 2, floor + ST_SPOKE_H / 2.0, az * r + cz * ST_SPOKE_W / 2, cx * su, sv, cz * su);
        a_face("a spoke's roof, the other side", ax * r - cx * ST_SPOKE_W / 2, floor + ST_SPOKE_H / 2.0, az * r - cz * ST_SPOKE_W / 2, -cx * su, sv, -cz * su);
        a_face("a spoke's inner end", ax * ST_SPOKE_R0, ST_SPOKE_Y0 + 50, az * ST_SPOKE_R0, -ax, 0, -az);
    }
    /* all round them: what is inside is felt, what is outside is not, and what is felt is let out again the way the space
       walker is (pushed 32 units a tick at most), in a few ticks and not far */
    int inside = 0, outside = 0;
    for (int n = 0; n < 60000; n++) {
        double x, y, z;
        if (n % 3 == 0) {                         /* round the ring's wall */
            double a = rnd01() * 2 * PI, r = 5200 + rnd01() * 1700;
            x = r * sin(a), z = r * cos(a), y = ST_RING_Y0 - 200 + rnd01() * 700;
        } else if (n % 3 == 1) {                  /* along the spokes */
            double r = 600 + rnd01() * 5200, t = (rnd01() - 0.5) * 500;
            int arm = n / 3 & 3;
            x = arm == 1 ? r : arm == 3 ? -r : t, z = arm == 0 ? r : arm == 2 ? -r : t, y = 700 + rnd01() * 700;
        } else {
            x = (rnd01() - 0.5) * 14000, z = (rnd01() - 0.5) * 14000, y = 520 + rnd01() * 1100;   /* (over the solar wings) */
        }
        V3 w = from_ring(x, y, z);
        double d = depth(w.x, w.y, w.z);
        Hit h;
        V3 fine = v3(w.x << FX, w.y << FX, w.z << FX);
        int got = felt(fine, &h);
        V3 rel = vsub(w, station_pos);
        if (iabs(rel.x) < 1100 && iabs(rel.z) < 1100 && rel.y < ST_MAST_Y)
            continue;                             /* (the tower and the mast: the mast test's) */
        if (d > 4 && !got)
            fail("a point in the ring or a spoke is not felt", d, y);
        else if (d < -4 && got)
            fail("a point outside is felt", d, y);
        else if (got && d > 4) {
            double len = sqrt((double)h.n.x * h.n.x + (double)h.n.y * h.n.y + (double)h.n.z * h.n.z) / 16384;
            if (fabs(len - 1) > 0.01)
                fail("the way out is not a unit long", len, 0);
            double went = 0;
            int ticks = 0;
            for (; ticks < 12 && got && h.dist; ticks++) {      /* (felt and no way to go: it lies on the face) */
                s32 push = h.dist > 8192 ? 8192 : h.dist;
                fine = vadd(fine, vscale(h.n, push));
                went += push / 256.0;
                got = felt(fine, &h);
            }
            double left = depth(fine.x / 256.0, fine.y / 256.0, fine.z / 256.0);
            if ((got && h.dist) || left > 4)      /* (4: the same band as for felt or not; the game's flats are whole units) */
                fail("a point inside is not let out", d, left);
            else if (went > 2.5 * d + 80 || ticks > d / 32 + 5)
                fail("a point inside is let out a long way round", d, went);
            inside++;
        } else if (!got)
            outside++;
    }
    if (inside < 2000 || outside < 20000)
        fail("the points did not try both", inside, outside);
    /* what stood out of the hub before is felt as before */
    Hit h;
    V3 tower = vadd(station_pos, v3(300, 800, 200)), wing = vadd(station_pos, v3(2500, 460, 100));
    if (!sg_station_hit(v3(tower.x << FX, tower.y << FX, tower.z << FX), &h) || !sg_station_hit(v3(wing.x << FX, wing.y << FX, wing.z << FX), &h))
        fail("the tower or a solar wing is not felt any more", 0, 0);
}

/* ---- the ring turns: a spoke and the ring's wall come at a hull that hangs still, and carry it along ---- */
static void carried(void)
{
    for (int part = 0; part < 2; part++) {
        Ship s = {0};
        double dir[3];
        turn_ring(5000);
        dir_from_ring(0, 0, 1, dir);
        /* (the ring turns from its z toward its x: just ahead of the spoke along z, at its height; or inside a corner of
           the ring's inner wall, which sweeps inward there as it turns) */
        V3 at = part ? from_ring(2100, 850, 5000) : from_ring(480, 1010, 4200), first = at;
        aim(&s, at, dir, 0);
        double deepest = 0, turned = 0;
        for (int frame = 0; frame < 140; frame++) {
            frame_turn(2 + frame % 2);            /* (a frame is two or three ticks) */
            for (int t = 0; t < 2 + frame % 2; t++) {
                s.b.vel = s.b.w = v3(0, 0, 0);
                station_parts(&s, s.b.pos, &s.b.m);
                for (int i = 0; i < 10; i++) {    /* (after every tick: the first since the turn has put it back already) */
                    double p[3];
                    hull_point(&s, i, p);
                    double d = depth(p[0], p[1], p[2]);
                    if (d > deepest)
                        deepest = d;
                }
            }
            if (s.impact)
                fail("a hull that hangs still is knocked", s.impact, part);
        }
        V3 now = ship_at(&s);
        turned = hypot(now.x - first.x, now.z - first.z);
        if (deepest > 6)
            fail(part ? "the ring's wall turned into the hull and stayed in it" : "a spoke turned into the hull and stayed in it", deepest, turned);
        if (turned < 300)
            fail(part ? "the ring's wall did not move the hull" : "a spoke did not carry the hull along", turned, deepest);
    }
}

/* ---- the space walker: his three points (feet, middle, head) and the line of his body, as spacewalk.c's sw_tick moves
   and tests them, the ring turning under him once a frame. Whatever he drifts onto, no point of his may be in it after a
   tick, and none may have gone through it on the way (its way through the tick, in the ring's own frame, is walked in
   small steps) ---- */
static double walker_deepest;
static int walk_from;                        /* the ring's turn at the start of each of his drifts */
/* rests: 1 he must touch something, 0 he must not, -1 either (a roof can turn away from under a slow drift) */
static void walk_at(const char *what, double x, double y, double z, double vx, double vy, double vz, int rests)
{
    double dir[3], speed = sqrt(vx * vx + vy * vy + vz * vz);
    turn_ring(walk_from);
    V3 at = from_ring(x, y, z), p = v3(at.x << FX, at.y << FX, at.z << FX);
    dir_from_ring(vx, vy, vz, dir);
    V3 v = speed > 0 ? v3((s32)lround(dir[0] * speed * 256), (s32)lround(dir[1] * speed * 256), (s32)lround(dir[2] * speed * 256)) : v3(0, 0, 0);
    int bad = 0, touched = 0;
    double deepest = 0;
    for (int i = 0; i < 3; i++)
        if (depth(p.x / 256.0, p.y / 256.0 + (i - 1) * 100, p.z / 256.0) > -1) {
            printf("(from %d: %g %g %g) the test puts the walker into something at its start\n", walk_from, x, y, z);
            failures++;
            return;
        }
    for (int frame = 0; frame < 400 && !bad; frame++) {
        int ticks = 2 + frame % 2;
        double before[3][3];
        for (int i = 0; i < 3; i++)                /* (where his points are in the ring's frame before it turns) */
            to_ring(p.x / 256.0, p.y / 256.0 + (i - 1) * 100, p.z / 256.0, &before[i][0], &before[i][1], &before[i][2]);
        frame_turn(ticks);
        for (int t = 0; t < ticks && !bad; t++) {
            if (t)
                for (int i = 0; i < 3; i++)
                    to_ring(p.x / 256.0, p.y / 256.0 + (i - 1) * 100, p.z / 256.0, &before[i][0], &before[i][1], &before[i][2]);
            p = vadd(p, v);
            V3 was_p = vsub(p, v);
            /* (sw_tick's own two loops: spacewalk.c's ring_walk if he is by the ring, then sg_station_hit for all that
               penetrate asks) */
            int back, ring = sg_ring_by(p, 100 + 24 + ((iabs(v.x) + iabs(v.y) + iabs(v.z)) >> FX), &back);
            for (int i = ring ? -1 : 3; i < 6; i++) {
                V3 off = v3(0, (i % 3 - 1) * (100 << FX), 0), q = vadd(p, off);
                Hit h;
                int came = i >= 3 ? sg_station_hit(q, &h) : i < 0 ? 2 * sg_spoke_side(was_p, p, back, 100, &h) : sg_ring_came(vadd(was_p, off), q, back, &h);
                if (!came)
                    continue;
                touched = 1;
                s32 d = h.dist > 8192 && came != 2 ? 8192 : h.dist;
                p = vadd(p, vscale(h.n, d));
                s32 vn = vdot(v, h.n);
                if (vn < 0)
                    v = vsub(v, vscale(h.n, vn));
            }
            v = v3(v.x - (v.x >> 8), v.y - (v.y >> 8), v.z - (v.z >> 8));        /* (he drifts, slowing a little) */
            for (int i = 0; i < 3 && !bad; i++) {
                double now[3];
                to_ring(p.x / 256.0, p.y / 256.0 + (i - 1) * 100, p.z / 256.0, &now[0], &now[1], &now[2]);
                for (int k = 1; k <= 16; k++) {
                    double s = k / 16.0;
                    double d = depth_in_ring(before[i][0] + (now[0] - before[i][0]) * s, before[i][1] + (now[1] - before[i][1]) * s,
                                             before[i][2] + (now[2] - before[i][2]) * s);
                    if (d > deepest)
                        deepest = d;
                    /* (on the way a point may dip in as far as it is put back, a tick's drift and turn; after the tick it is out) */
                    if (d > (k == 16 ? 8 : 60)) {
                        printf("(from %d: %g %g %g, drifting %g %g %g) ", walk_from, x, y, z, vx, vy, vz);
                        fail(what, i + frame * 10, d);
                        bad = 1;
                        break;
                    }
                }
            }
        }
    }
    if (deepest > walker_deepest)
        walker_deepest = deepest;
    if (rests >= 0 && rests != touched) {
        printf("(from %d: %g %g %g, drifting %g %g %g) ", walk_from, x, y, z, vx, vy, vz);
        fail(rests ? "the walker never touched what he drifted at" : "the walker touched something where nothing is", x, z);
    }
}

/* a spoke's roof at `across` from its ridge, `along` out from the middle: the height (in the ring's frame) of a walker's
   middle whose feet are `over` above it */
static double over_roof(double along, double across, double over)
{
    return ST_SPOKE_Y0 - (along - ST_SPOKE_R0) * (ST_SPOKE_Y0 - ST_SPOKE_Y1) / (double)(ST_RING_RI - ST_SPOKE_R0)
           + ST_SPOKE_H * (fabs(across) < ST_SPOKE_W ? 1 - fabs(across) / ST_SPOKE_W : 0) + 100 + over;
}

static void walker(void)
{
    static const int angles[] = {5000, 21000, 40000, 61234};
    for (unsigned k = 0; k < sizeof angles / sizeof angles[0]; k++) {
        walk_from = angles[k];
        /* down onto a spoke's roof from 30 over it: all across it, fast and slow. (In the ring's frame a point at rest
           goes round the middle, from the frame's x toward its z, 8 units a tick 3500 out: a roof that turns away
           falls faster than a slow drift follows, one that turns toward him comes up to meet him) */
        for (int across = -105; across <= 105; across += 15)
            for (int speed = 4; speed <= 40; speed += 12) {
                walk_at("the walker went into a spoke's roof (the x spoke)", 3500, over_roof(3500, across, 30), across, 0, -speed, 0, across < -15 || (speed > 30 && across < 60) ? 1 : -1);
                walk_at("the walker went into a spoke's roof (the -z spoke)", across, over_roof(4300, across, 30), -4300, 0, -speed, 0, across < -15 || (speed > 30 && across < 60) ? 1 : -1);
            }
        walk_at("the walker went into a spoke's roof, slanting", 3000, over_roof(3000, 0, 60), 20, 0, -12, -9, -1);
        walk_at("the walker went into a spoke's roof, along it", 2400, over_roof(2400, -70, 40), -70, 9, -12, 0, 1);
        /* a spoke's inner end, over the tower's roof: down onto its roof there, and out from the middle at its end */
        walk_at("the walker went into a spoke's roof at its inner end", 940, over_roof(940, -40, 30), -40, 0, -12, 0, 1);
        walk_at("the walker went into a spoke's roof at its very end", 890, over_roof(890, -30, 30), -30, 0, -20, 0, -1);
        for (int lead = -60; lead <= 60; lead += 30)
            walk_at("the walker went into a spoke's inner end", 700, 1215, lead, 9, 0, 0, -1);
        /* up under a spoke */
        for (int speed = 8; speed <= 40; speed += 16)
            walk_at("the walker went into a spoke's underside", 3500, over_roof(3500, 200, -230), -40 - 8.05 * (30.0 / speed + 1), 0, speed, 0, 1);
        /* a spoke that turns into a walker who hangs still beside it: at every height by it, his body reaching over it,
           under it, both, or neither (then it goes by under or over him) */
        for (int high = -330; high <= 260; high += 20) {
            double over = over_roof(3600, 200, high);
            walk_at("a spoke turned into the walker and went through him", 3600, over, -260, 0, 0, 0, high > -200 && high < 130 ? 1 : high < -200 || high > 130 ? 0 : -1);
            walk_at("a spoke turned into the walker and went through him (far out)", -280, over_roof(5200, 200, high), -5200, 0, 0, 0, -1);
        }
        /* the ring: down onto its roof, up under its floor, out at its inner wall and in at its outer, and a corner of
           its inner wall that turns into him; and out along its inner wall into where a spoke joins it */
        walk_at("the walker went into the ring's roof", 4080, 1500, 4080, 0, -12, 0, 1);
        walk_at("the walker went into the ring's roof (fast)", -4080, 1500, 4080, 0, -40, 0, 1);
        walk_at("the walker went into the ring's floor", 4080, 300, -4080, 0, 25, 0, 1);
        walk_at("the walker went into the ring's outer wall", 4800, 850, 4800, -9, 0, -9, 1);
        walk_at("the walker went into the ring's inner wall", 3500, 850, 3500, 9, 0, 9, 1);
        walk_at("the walker went into the ring's inner wall by a spoke", 3500, 1000, 3500, 9, 0, 9, 1);
        walk_at("the ring's inner corner turned into the walker and went through him", 2150, 850, 5300, 0, 0, 0, 1);
        /* and where there is nothing: down between two spokes inside the ring, and past the ring outside it */
        walk_at("the walker", 2600, 1500, 2600, 0, -12, 0, 0);
        walk_at("the walker", 5200, 1500, 5200, 0, -12, 0, 0);
    }
}

/* ---- the medal over the station: reachable from every side without touching the beacon under it ---- */
static void medal(void)
{
    medals_init();
    V3 m = medal_at[0], want = vadd(station_pos, v3(0, ST_MAST_Y + 900, 0));
    if (m.x != want.x || m.y != want.y || m.z != want.z)
        fail("the station's medal is not 900 over the beacon's top", m.y - station_pos.y, ST_MAST_Y + 900);
    for (int heading = 0; heading < 8; heading++)
        for (int low = 0; low < 2; low++)
            for (int side = -1; side <= 1; side++) {
                Ship s = {0};
                double a = heading * PI / 4, dir[3] = {sin(a), 0, cos(a)};
                /* (through its middle, and as far off as still picks it up: 400 to a side, 400 under it) */
                V3 at = v3(m.x - (s32)lround(dir[0] * 3000 - dir[2] * 400 * side), m.y - 400 * low, m.z - (s32)lround(dir[2] * 3000 + dir[0] * 400 * side));
                aim(&s, at, dir, 245);
                int got = 0;
                for (int t = 0; t < 26; t++) {
                    V3 start = s.b.pos;
                    M3 start_m = s.b.m;
                    ship_update(&s, KEY_A);
                    station_parts(&s, start, &start_m);
                    V3 d = vsub(m, ship_at(&s));
                    got |= iabs(d.x) < 420 && iabs(d.y) < 420 && iabs(d.z) < 420;
                    if (s.impact)
                        fail("flying through the station's medal touched something", heading, s.impact / 256.0);
                }
                if (!got)
                    fail("a pass at the station's medal did not come within its reach", heading, side);
            }
}

int main(void)
{
    station_pos = v3(63488, 34000, 30720);
    ship_engine = 2;
    static const int angles[] = {0, 1, 3000, 4096, 8192, 12345, 16384, 30000, 32768, 49152, 54321, 65535};
    for (unsigned k = 0; k < sizeof angles / sizeof angles[0]; k++) {
        turn_ring(angles[k]);
        flights();
        points();
    }
    looks();
    carried();
    tumbling();
    walker();
    turn_ring(777);
    medal();
    printf("deepest any hull point got on the way, nose first: %.1f; lying any way: %.1f; any of the walker's: %.1f\n", worst_depth, worst_any, walker_deepest);
    if (failures)
        printf("%d failures\n", failures);
    return failures != 0;
}
