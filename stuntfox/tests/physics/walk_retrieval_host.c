/* Run the production walker and Arwing pickup loop in empty space. Only the
   surrounding world, campaign and drawing are mocked; motion uses fx.c. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../../src/spacewalk.c"
#include "../../src/worldwrap.h"
#include "../../src/space.h"

Prog cp_prog;
S2Frame s2f;
Rag rags[RAG_N];
V3 station_pos;
Rock rocks[NROCK];
int nrocks;
u8 sw_pack;
int sg_state;
u32 frame_count;
static int automatic = 1, checks, failures;
static Ship craft;
Camera cam;
s32 focal = FOCAL_NORMAL;
u8 model_body;
Model mdl_rock, mdl_gate;
static int polygons, far_vertex, placed_n;
static V3 placed[16];
static u8 placed_paint[16];

V3 r_cam(V3 p)
{
    V3 d = vsub(p, cam.pos);
    far_vertex |= iabs(d.x) > 40000 || iabs(d.y) > 40000 || iabs(d.z) > 40000;
    return v3(vdot(d, cam.m.r), vdot(d, cam.m.u), vdot(d, cam.m.f));
}
void r_poly(const V3 *v, int n, int color, int key, int bg)
{ (void)v; (void)n; (void)color; (void)key; (void)bg; polygons++; }
void r_poly2d(const s32 *v, int n, int color, int key, int bg)
{ (void)v; (void)n; (void)color; (void)key; (void)bg; polygons++; }
int fog_of(int z) { (void)z; return 0; }
int model_place(Place *pl, V3 p, const M3 *m, s32 scale, int shift, s32 radius)
{
    (void)pl; (void)m; (void)scale; (void)shift; (void)radius;
    if (placed_n < 16) {
        placed[placed_n] = p;
        placed_paint[placed_n++] = model_body;
    }
    return 1;
}
void model_draw(const Model *m, const Place *p) { (void)m; (void)p; }
void model_poly(const Place *p, const MVert *v, int n, int color)
{ (void)p; (void)v; (void)n; (void)color; }

int opt_auto_retrieval(void) { return automatic; }
int cp_active(void) { return 0; }
int ms_state(void) { return MS_IDLE; }
int sg_job_active(void) { return 0; }
int sg_credit(int amount) { return amount; }
void s2_ev(int event, int a, int b) { (void)event; (void)a; (void)b; }
int s2_put_player(V3 p, int heading, int mode) { (void)p; (void)heading; (void)mode; return 0; }
int penetrate(V3 p, Hit *h) { (void)p; (void)h; return 0; }
int station_ring_turn(void) { return 0; }
int sg_ring_by(V3 p, int reach, int *back) { (void)p; (void)reach; *back = 0; return 0; }
int sg_ring_came(V3 from, V3 to, int first, Hit *h) { (void)from; (void)to; (void)first; (void)h; return 0; }
int sg_spoke_side(V3 from, V3 to, int first, int reach, Hit *h) { (void)from; (void)to; (void)first; (void)reach; (void)h; return 0; }
s32 space_factor(s32 height) { (void)height; return ONE; }
void ship_settle(Ship *s) { (void)s; }
void rag_pose(Rag *r, const M3 *m, V3 at, int s)
{
    (void)m; (void)s;
    r->o[0] = at.x; r->o[1] = at.y; r->o[2] = at.z;
    r->state = RAG_UP;
}

#define CHECK(test, label) do { checks++; if (!(test)) { fprintf(stderr, "FAIL: %s\n", label); failures++; } } while (0)

static void reset(int on, int pack)
{
    sw_reset();
    memset(&craft, 0, sizeof craft);
    memset(rags, 0, sizeof rags);
    station_pos = v3(90000, 30000, 90000);
    nrocks = 0;
    automatic = on;
    sw_pack = pack;
    frame_count = 0;
    myaw(&craft.b.m, 0);
    craft.b.pos = v3(66500 << FX, 30100 << FX, 64000 << FX);
    CHECK(sw_begin(&craft, 0, v3(64000, 30000, 64000), 0, 1), "walk begins");
    swk.v = v3(0, 0, 0);
}

static void ticks(int count)
{
    while (count--) {
        frame_count++;
        sw_tick(0, 0);
    }
}

static void timed(void)
{
    reset(1, 0);
    ticks(479);
    CHECK(!swk.call, "default no-pack rescue waits its existing 480 ticks");
    ticks(1);
    CHECK((swk.call & 3) == 1, "default no-pack rescue still calls for boarding");
    CHECK(((sw_dbg(81, 0) >> 8) & 15) == 0, "automatic pickup does not corrupt diagnostic objective bits");
    reset(0, 0);
    ticks(1200);
    CHECK(!swk.call && !swk.board && sw_on(), "Off leaves a helpless floating player in control");
    CHECK(!swk.away, "Off does not accumulate a delayed automatic rescue");
    automatic = 1;
    ticks(479);
    CHECK(!swk.call, "reenabling retrieval starts a fresh rescue delay");
    ticks(1);
    CHECK((swk.call & 3) == 1, "reenabled rescue eventually comes");
}

static void distant(void)
{
    reset(1, 1);
    craft.b.pos.x += 30000 << FX;
    ticks(899);
    CHECK(!swk.call, "distant Arwing keeps its existing 900-tick delay");
    ticks(1);
    CHECK((swk.call & 3) == 2, "distant pickup comes and waits rather than forcing boarding");
    reset(0, 1);
    craft.b.pos.x += 30000 << FX;
    ticks(1800);
    CHECK(!swk.call && sw_on(), "Off suppresses the distant-Arwing automatic pickup");
}

static void cancel(void)
{
    V3 at, vel;
    s32 yaw;
    reset(1, 0);
    ticks(480);
    automatic = 0;
    sw_flies(&craft);
    CHECK(!swk.call && !swk.board, "switching Off cancels an automatic Arwing approach");
    reset(1, 0);
    craft.b.pos = v3(64000 << FX, 30100 << FX, 64000 << FX);
    ticks(480);
    CHECK(swk.board, "nearby automatic rescue has queued boarding");
    automatic = 0;
    CHECK(sw_frame(1, &at, &vel, &yaw) == SWF_KEEP && sw_on(),
          "switching Off cancels automatic boarding before the frame commits it");
    reset(1, 0);
    ticks(480);
    sw_ship_gone();
    automatic = 0;
    CHECK(sw_frame(1, &at, &vel, &yaw) == SWF_KEEP,
          "Off cannot spawn a replacement for a cancelled automatic rescue");
}

static void manual(void)
{
    V3 at, vel;
    s32 yaw;
    reset(0, 0);
    sw_call();
    int action = SWF_KEEP;
    for (int i = 0; i < 180 && action == SWF_KEEP; i++) {
        ticks(1);
        sw_flies(&craft);
        action = sw_frame(1, &at, &vel, &yaw);
    }
    CHECK(action == SWF_BOARD && !sw_on(), "manual pickup approaches and boards with automatic retrieval Off");
    reset(1, 0);
    ticks(480);
    automatic = 0;
    sw_call();
    ticks(1);
    CHECK((swk.call & 3) == 1, "manual call takes over an automatic approach even after Off");
    reset(0, 0);
    sw_ship_gone();
    sw_call();
    CHECK(sw_frame(1, &at, &vel, &yaw) == SWF_NEWSHIP,
          "manual call can still replace a lost Arwing with retrieval Off");
    reset(0, 0);
    craft.b.pos = v3(64000 << FX, 30100 << FX, 64000 << FX);
    sw_call();
    CHECK(sw_frame(1, &at, &vel, &yaw) == SWF_BOARD,
          "manual call can still board an already nearby Arwing");
    reset(0, 0);
    swk.p.y = (SPACE_LO - 200) << FX;
    ticks(1);
    CHECK(sw_frame(1, &at, &vel, &yaw) == SWF_DROP,
          "Off does not stop the physical fall back into the city");
}

static void wrapping(void)
{
    for (int sx = -1; sx <= 1; sx++)
        for (int sz = -1; sz <= 1; sz++) {
            if (!sx && !sz) continue;
            reset(0, 0);
            s32 x = sx < 0 ? WORLD_WRAP_LO + 1 : sx > 0 ? WORLD_WRAP_HI - 1 : 64000;
            s32 z = sz < 0 ? WORLD_WRAP_LO + 1 : sz > 0 ? WORLD_WRAP_HI - 1 : 64000;
            swk.p = v3(x << FX, 30100 << FX, z << FX);
            swk.v = v3(sx * (4 << FX), 0, sz * (4 << FX));
            sw_call();
            ticks(1);
            CHECK(swk.p.x == (x - sx * WORLD_WRAP_SPAN) * (1 << FX) + swk.v.x
                  && swk.p.z == (z - sz * WORLD_WRAP_SPAN) * (1 << FX) + swk.v.z,
                  "walker crosses the opposite edge with its exact subpixel overshoot");
            CHECK(swk.p.y == 30100 << FX && swk.v.x * sx >= 0 && swk.v.z * sz >= 0,
                  "walker wrapping keeps altitude and direction of motion");
            CHECK(swk.f.z == ONE && swk.u.y == ONE && (swk.call & 3) == 1,
                  "walker wrapping preserves orientation and manual pickup state");
            reset(0, 0);
            craft.b.pos = v3(x << FX, 30100 << FX, z << FX);
            craft.b.vel = v3(sx * (8 << FX), 0, sz * (8 << FX));
            CHECK(sw_flies(&craft), "unmanned Arwing advances in space");
            CHECK(craft.b.pos.x >= WORLD_WRAP_LO << FX && craft.b.pos.x < WORLD_WRAP_HI << FX
                  && craft.b.pos.z >= WORLD_WRAP_LO << FX && craft.b.pos.z < WORLD_WRAP_HI << FX,
                  "unmanned Arwing wraps along either edge and at corners");
            CHECK(craft.b.vel.x * sx >= 0 && craft.b.vel.z * sz >= 0,
                  "unmanned Arwing wrapping does not reverse motion");
        }
}

static void seam_pickup(void)
{
    V3 at, vel;
    s32 yaw;
    reset(1, 1);
    swk.p.x = (WORLD_WRAP_LO + 200) << FX;
    craft.b.pos.x = (WORLD_WRAP_HI - 200) << FX;
    ticks(1000);
    CHECK(!swk.call, "nearby Arwing across the seam is not falsely treated as distant");
    automatic = 0;
    sw_call();
    CHECK(sw_frame(1, &at, &vel, &yaw) == SWF_BOARD,
          "manual pickup boards a nearby Arwing across the map seam");
    reset(0, 0);
    swk.p.x = (WORLD_WRAP_LO + 1000) << FX;
    craft.b.pos.x = (WORLD_WRAP_HI - 1000) << FX;
    sw_call();
    sw_flies(&craft);
    CHECK(craft.b.vel.x > 0 && !swk.warp, "called Arwing takes the short route across the seam");
    int action = SWF_KEEP;
    for (int i = 0; i < 180 && action == SWF_KEEP; i++) {
        ticks(1);
        sw_flies(&craft);
        action = sw_frame(1, &at, &vel, &yaw);
    }
    CHECK(action == SWF_BOARD, "Arwing can finish a pickup across the map seam");
    reset(0, 0);
    swk.p.z = (WORLD_WRAP_LO + 1000) << FX;
    sw_ship_gone();
    sw_call();
    CHECK(sw_frame(1, &at, &vel, &yaw) == SWF_NEWSHIP
          && at.x >= WORLD_WRAP_LO && at.x < WORLD_WRAP_HI && at.z >= WORLD_WRAP_LO && at.z < WORLD_WRAP_HI,
          "replacement Arwing is placed inside the repeated map domain");
}

static void camera_seam(void)
{
    for (int dx = -1; dx <= 1; dx++)
        for (int dz = -1; dz <= 1; dz++) {
            if (!dx && !dz) continue;
            reset(0, 1);
            nrocks = 1;
            rocks[0].c = v3(dx < 0 ? WORLD_WRAP_LO + 300 : dx > 0 ? WORLD_WRAP_HI - 300 : 64000,
                            30000,
                            dz < 0 ? WORLD_WRAP_LO + 300 : dz > 0 ? WORLD_WRAP_HI - 300 : 64000);
            rocks[0].r = 700;
            V3 before = v3(dx < 0 ? WORLD_WRAP_LO - 200 : dx > 0 ? WORLD_WRAP_HI + 200 : 64000,
                            30000,
                            dz < 0 ? WORLD_WRAP_LO - 200 : dz > 0 ? WORLD_WRAP_HI + 200 : 64000);
            V3 gap = world_wrap_delta(vsub(before, rocks[0].c));
            s32 length = vlen(gap) | 1, radius = rocks[0].r + 120;
            V3 expected = vadd(vsub(before, gap), v3(gap.x * radius / length, gap.y * radius / length,
                                                     gap.z * radius / length));
            V3 camera = before;
            sw_cam_clear(&camera);
            CHECK(!memcmp(&camera, &expected, sizeof camera), "camera collision keeps the player's local map image");
            CHECK(iabs(camera.x - before.x) < 400 && iabs(camera.z - before.z) < 400,
                  "camera collision cannot jump a map width at a seam");
        }
}

static void moon_rendering(void)
{
    reset(0, 0);
    swk.on = 0;
    myaw(&cam.m, 0);
    for (int map = 0; map < 12; map++) {
        station_pos = map < 11 ? station_at(map) : v3(WORLD_WRAP_LO + 17000 - 500, 34000,
                                                       WORLD_WRAP_HI - 13000 + 500);
        V3 mc = moon_c();
        if (map < 11) {
            V3 authored = vadd(station_pos, v3(SW_MOON_X, SW_MOON_Y, SW_MOON_Z));
            CHECK(!memcmp(&mc, &authored, sizeof mc), "existing map moon center keeps its authored position");
        }
        for (int dx = -1; dx <= 1; dx++)
            for (int dz = -1; dz <= 1; dz++) {
                cam.pos = vadd(mc, v3(dx * WORLD_WRAP_SPAN, 0, dz * WORLD_WRAP_SPAN - 3000));
                polygons = far_vertex = 0;
                sw_draw3d();
                CHECK(sw_moon_near && props, "moon visibility and collision proximity share its normalized center");
                CHECK(polygons > 0 && !far_vertex, "moon mesh draws in the camera's nearby map image");
            }
    }
}

static int rendered_near(V3 canonical, int accent)
{
    for (int i = 0; i < placed_n; i++) {
        V3 normalized = world_wrap_point(placed[i]), d = vsub(placed[i], cam.pos);
        if (!memcmp(&normalized, &canonical, sizeof canonical) && iabs(d.x) < SW_NEAR &&
            iabs(d.y) < SW_NEAR && iabs(d.z) < SW_NEAR && (!accent || placed_paint[i] == M_ACCENT))
            return 1;
    }
    return 0;
}

static void prop_rendering(void)
{
    reset(0, 0);
    swk.on = 0;
    myaw(&cam.m, 0);
    for (int map = 0; map < 12; map++) {
        station_pos = map < 11 ? station_at(map) : v3(WORLD_WRAP_LO + 17000 - 500, 34000,
                                                       WORLD_WRAP_HI - 13000 + 500);
        for (int i = 0; i < 4; i++) {
            V3 p = sw_place(i);
            cam.pos = vadd(p, v3(0, 0, -1000));
            obj_n = i == 0 ? 1 : i == 3 ? 2 : 3;
            obj_s = i == 2;
            props = 1;
            placed_n = 0;
            sw_rings_draw();
            CHECK(rendered_near(p, 1), "objective ring renders and highlights where sw_place puts its pickup");
            if (i == 3) {
                post_up(p);
                CHECK(vdot(pm.u, vnorm(v3(3, 9, 3))) > ONE - 32, "wrapped post points outward from its moon");
            }
        }
        for (int i = 0; i < 6; i++) {
            V3 p = belt_c(i);
            cam.pos = vadd(p, v3(0, 0, -1000));
            props = 1;
            placed_n = 0;
            sw_rocks_draw();
            CHECK(rendered_near(p, 0), "belt rock renders where its collision center lies");
        }
    }
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "timed")) timed();
    else if (!strcmp(argv[1], "distant")) distant();
    else if (!strcmp(argv[1], "cancel")) cancel();
    else if (!strcmp(argv[1], "manual")) manual();
    else if (!strcmp(argv[1], "wrap")) wrapping();
    else if (!strcmp(argv[1], "seam")) seam_pickup();
    else if (!strcmp(argv[1], "camera")) camera_seam();
    else if (!strcmp(argv[1], "moon_render")) moon_rendering();
    else if (!strcmp(argv[1], "prop_render")) prop_rendering();
    else return 2;
    printf("walk retrieval %s: %d checks, %d failures\n", argv[1], checks, failures);
    return failures != 0;
}
