/* The Python runner inserts merge.c's actual bailout/retrieval functions.
   These fixtures replace Payback records and outside-world services, keeping
   the real decisions, ownership changes and manual-request dispatch intact. */
#include <stdio.h>
#include <string.h>
#include "worldwrap.h"
#include "ragdoll.h"
#include "car.h"
#include "ship.h"
#include "stage2.h"
#include "spacegame.h"

PAYBACK_ENTITY_FIELDS

static u32 person_record[128], car_record[128];
static u8 *hero, *car_ent;
static Car car;
static Ship ship;
Rag rags[RAG_N];
World world;
static u8 bail, bail_dead, bail_out, bail_in, bail_near, fall_calm;
static u8 call_req, bail_req, ghost, boarding, arrive, inject_l, want_ship, car_wet;
static u8 swimming, climbing;
static int mode, parked, host_respawn, automatic, walking, wet, bank;
static s32 bail_yaw, shore_x, shore_z, floor_height;
static V3 hero_at, bank_at;
static int rise_calls, take_calls, board_calls, ship_calls, walk_calls, checks, failures;
enum { GH_NONE, GH_CAR, GH_SHIP };
#define PB_RESPAWN host_respawn

static s32 iabs(s32 v) { return v < 0 ? -v : v; }
static s32 clamp(s32 v, s32 lo, s32 hi) { return v < lo ? lo : v > hi ? hi : v; }
int opt_auto_retrieval(void) { return automatic; }
int sw_on(void) { return walking; }
void sw_call(void) { walk_calls++; }
static void bail_sw(int ticks) { (void)ticks; }
static void bail_land(Rag *r) { (void)r; }
static void bail_car(void) { bail = 1; }
static int is_car(const u8 *e) { return e == (const u8 *)car_record; }
static int is_person(const u8 *e) { return e == (const u8 *)person_record; }
static int is_vehicle(const u8 *e) { return is_car(e); }
static void car_take(u8 *e) { car_ent = e; mode = DRIVE; take_calls++; }
static void board(u8 *e) { (void)e; mode = FLY; board_calls++; }
static void call_ship(const u8 *e) { (void)e; arrive = 1; ship_calls++; }
int sg_select(Ship *s) { (void)s; return 0; }
static void land(u8 *e) { (void)e; }
static V3 entity_pos(const u8 *e) { (void)e; return hero_at; }
static void man_put(u8 *e, V3 p, s32 heading) { (void)e; (void)heading; hero_at = p; }
static void man_height(u8 *e, s32 height) { (void)e; hero_at.y = height; }
V3 rag_pelvis(const Rag *r) { return v3(r->o[0], r->o[1], r->o[2]); }
s32 rag_floor(s32 x, s32 z, s32 y) { (void)x; (void)z; (void)y; return floor_height; }
void rag_rise(Rag *r, s32 yaw) { (void)yaw; r->state = RAG_RISE; r->age = 0; rise_calls++; }
int world_water(s32 x, s32 z, s32 *surface)
{
    *surface = 100;
    return wet && x == rags[0].o[0] && z == rags[0].o[2];
}
static int shore_find(V3 p)
{
    (void)p;
    if (bank) shore_x = bank_at.x, shore_z = bank_at.z;
    return bank;
}

PRODUCTION_RETRIEVAL_FUNCTIONS

#define CHECK(test, label) do { checks++; if (!(test)) { fprintf(stderr, "FAIL: %s\n", label); failures++; } } while (0)

static void reset(int on)
{
    memset(person_record, 0, sizeof person_record);
    memset(car_record, 0, sizeof car_record);
    memset(rags, 0, sizeof rags);
    memset(&car, 0, sizeof car);
    memset(&ship, 0, sizeof ship);
    hero = (u8 *)person_record;
    car_ent = (u8 *)car_record;
    *(s16 *)(hero + E_HEALTH) = 100;
    car_ent[E_STATE] = 2;
    hero_at = v3(63000, 0, 64000);
    bank_at = v3(64600, 0, 64000);
    rags[0].o[0] = rags[0].o[2] = 64000;
    rags[0].o[1] = 100;
    rags[0].own = 1;
    rags[0].state = RAG_REST;
    bail = bail_out = 1;
    bail_dead = bail_in = bail_near = fall_calm = 0;
    call_req = bail_req = ghost = boarding = arrive = inject_l = want_ship = car_wet = 0;
    swimming = climbing = 0;
    mode = FOOT;
    automatic = on;
    parked = host_respawn = walking = wet = bank = 0;
    bail_yaw = 1234;
    shore_x = shore_z = floor_height = 0;
    rise_calls = take_calls = board_calls = ship_calls = walk_calls = 0;
}

static void ground(void)
{
    reset(0);
    rags[0].state = RAG_FLY;
    rags[0].age = 600;
    bail_frame(hero, 4);
    CHECK(bail && rags[0].state == RAG_FLY && !rise_calls, "Off suppresses the airborne timeout/get-up shortcut");
    rags[0].state = RAG_REST;
    bail_frame(hero, 4);
    CHECK(bail && rags[0].state == RAG_REST && rags[0].own && !rise_calls,
          "Off leaves a settled player ragdoll down until manual retrieval");
    CHECK(!board_calls && !ship_calls, "Off does not quietly call or board an Arwing");
    reset(1);
    rags[0].state = RAG_FLY;
    rags[0].age = 600;
    bail_frame(hero, 4);
    CHECK(rags[0].state == RAG_RISE && rise_calls == 1, "On retains automatic timeout and ground recovery");
    rags[0].state = RAG_UP;
    rags[0].age = 1;
    bail_frame(hero, 4);
    CHECK(!bail && !rags[0].own, "On returns control after the get-up animation");
}

static void water(void)
{
    reset(0);
    wet = bank = 1;
    V3 original = rag_pelvis(&rags[0]);
    bail_frame(hero, 4);
    CHECK(bail && rags[0].o[0] == original.x && rags[0].o[2] == original.z && !rise_calls,
          "Off does not tow a floating ragdoll toward shore");
    CHECK(hero_at.x == bank_at.x && hero_at.z == bank_at.z,
          "Off keeps Payback's hidden player safely on the bank");
    reset(0);
    wet = 1;
    original = hero_at;
    bail_frame(hero, 4);
    CHECK(bail && rags[0].own && hero_at.x == original.x && hero_at.z == original.z,
          "Off without a nearby shore does not drop the hidden player into the water");
    reset(1);
    wet = bank = 1;
    bail_frame(hero, 4);
    CHECK(rags[0].o[0] > 64000 && bail, "On retains gentle automatic towing toward a nearby bank");
    reset(1);
    wet = 1;
    bail_frame(hero, 4);
    CHECK(!bail, "On retains the old no-bank recovery fallback");
}

static void manual(void)
{
    reset(0);
    floor_height = 768;
    call_req = 1;
    choose_mode(hero);
    CHECK(!bail && !rags[0].own && rags[0].state == RAG_FREE && hero_at.y == 768,
          "manual dry retrieval stands the player on the actual floor");
    CHECK(ship_calls == 1 && boarding && !call_req, "manual ground retrieval continues into the normal Arwing request");
    reset(0);
    rags[0].state = RAG_FLY;
    rags[0].o[1] = 8000;
    call_req = 1;
    choose_mode(hero);
    CHECK(!bail && hero_at.y == 0 && ship_calls == 1, "manual request can recover a still-flying ground ragdoll");
    reset(0);
    wet = bank = 1;
    call_req = 1;
    choose_mode(hero);
    CHECK(!bail && hero_at.x == bank_at.x && hero_at.z == bank_at.z && ship_calls == 1,
          "manual wet retrieval uses the nearby bank and calls the Arwing");
    reset(0);
    wet = 1;
    V3 safe = hero_at;
    call_req = 1;
    choose_mode(hero);
    CHECK(!bail && hero_at.x == safe.x && hero_at.z == safe.z && ship_calls == 1,
          "manual wet retrieval with no shore uses the existing safe player shadow");
    reset(0);
    walking = 1;
    call_req = 1;
    choose_mode(hero);
    CHECK(bail && walk_calls == 1 && !ship_calls && !call_req,
          "manual space-walk retrieval is forwarded once even when Off");
}

static void failed_exit(void)
{
    reset(0);
    hero = 0;
    bail_out = 0;
    bail_in = 90;
    bail_frame(car_ent, 4);
    CHECK(bail && rags[0].own && !take_calls, "Off does not forcibly return a failed bailout to its car");
    reset(0);
    hero = 0;
    bail_out = 0;
    bail_in = 90;
    call_req = 1;
    choose_mode(car_ent);
    CHECK(!bail && !rags[0].own && mode == DRIVE && take_calls == 1 && !call_req,
          "manual retrieval cancels a failed car bailout even before a person record exists");
    reset(1);
    hero = 0;
    bail_out = 0;
    bail_in = 90;
    bail_frame(car_ent, 4);
    CHECK(!bail && mode == DRIVE && take_calls == 1, "On keeps the failed-exit timeout fallback");
}

static void pending_rise(void)
{
    reset(0);
    rags[0].state = RAG_RISE;
    rags[0].age = 10;
    bail_frame(hero, 4);
    CHECK(bail && rags[0].own && rags[0].state == RAG_REST,
          "switching Off cancels an already-started automatic get-up");
    reset(0);
    rags[0].state = RAG_UP;
    rags[0].age = 1;
    bail_frame(hero, 4);
    CHECK(bail && rags[0].own && rags[0].state == RAG_REST,
          "Off blocks the automatic final frame from returning control");
}

static void flooded_car(void)
{
    reset(0);
    bail = 0;
    hero = 0;
    mode = DRIVE;
    car_wet = 24;
    car.b.vel = v3(2048, 0, 2048);
    choose_mode(car_ent);
    CHECK(!inject_l && !want_ship && car.b.vel.x == 2048,
          "Off does not automatically stop and eject the player from a flooded car");
    call_req = 1;
    choose_mode(car_ent);
    CHECK(want_ship && car.b.vel.x == 0 && car.b.vel.z == 0,
          "manual pickup can still stop the flooded car for an exit");
    for (int i = 0; i < 9 && !inject_l; i++)
        choose_mode(car_ent);
    CHECK(inject_l, "manual flooded-car exit still requests Payback's exit button");
    reset(1);
    bail = 0;
    hero = 0;
    mode = DRIVE;
    car_wet = 24;
    car.b.vel = v3(2048, 0, 2048);
    choose_mode(car_ent);
    CHECK(inject_l && !car.b.vel.x && !car.b.vel.z, "On retains the original flooded-car rescue");
}

static void death(void)
{
    reset(0);
    host_respawn = 1;
    call_req = 1;
    choose_mode(hero);
    CHECK(bail && !ship_calls && !board_calls, "manual retrieval does not interrupt a real respawn");
    bail_frame(hero, 4);
    CHECK(bail && bail_dead, "Off does not erase a real death/respawn state");
    host_respawn = 0;
    bail_frame(hero, 4);
    CHECK(!bail, "finished death/respawn still releases the old body");
    reset(0);
    *(s16 *)(hero + E_HEALTH) = 0;
    call_req = 1;
    choose_mode(hero);
    CHECK(bail && !ship_calls && !board_calls, "manual pickup cannot revive a dead player");
}

static void seam_shore(void)
{
    reset(1);
    wet = bank = 1;
    rags[0].o[0] = WORLD_WRAP_LO + 5;
    bank_at.x = WORLD_WRAP_HI - 90;
    V3 was = rag_pelvis(&rags[0]);
    bail_frame(hero, 4);
    V3 now = rag_pelvis(&rags[0]), moved = world_wrap_delta(vsub(now, was));
    CHECK(moved.x < 0 && moved.x >= -30, "shore towing takes the short gentle path across the seam");
    CHECK(now.x >= WORLD_WRAP_LO && now.x < WORLD_WRAP_HI,
          "resting ragdoll shore towing stays inside the repeated map domain");
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "ground")) ground();
    else if (!strcmp(argv[1], "water")) water();
    else if (!strcmp(argv[1], "manual")) manual();
    else if (!strcmp(argv[1], "failed_exit")) failed_exit();
    else if (!strcmp(argv[1], "pending_rise")) pending_rise();
    else if (!strcmp(argv[1], "flooded_car")) flooded_car();
    else if (!strcmp(argv[1], "death")) death();
    else if (!strcmp(argv[1], "seam_shore")) seam_shore();
    else return 2;
    printf("merge retrieval %s: %d checks, %d failures\n", argv[1], checks, failures);
    return failures != 0;
}
