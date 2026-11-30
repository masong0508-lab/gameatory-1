/* Runs the newly authored, compiler-produced missions through the real VM.
   The world fixture is pbmock.c; mission decisions are src/mission.c unchanged. */
#include "stage2.h"
#include "mission.h"
#include "space.h"
#include <stdio.h>
#include <stdlib.h>

extern void pbm_reset(void), pbm_tick(void), pbm_add_own(int, int);
extern u8 s2_blob_store[];
extern int pbm_bad, pbm_evs[EV_N], pbm_credits;
static int fails, checks;

static void check(int ok, const char *label)
{
    checks++;
    if (!ok) {
        printf("FAIL %s (state=%d obj=%d count=%d)\n", label, ms_run.state, ms_run.obj, ms_run.count);
        fails++;
    }
}

static void tick(void)
{
    pbm_tick();
    s2f.clock = pbm.clock;
    s2f.ticks++;
    ms_tick();
}

static void frames(int n) { while (n-- > 0) tick(); }
static const MisObj *objective(void) { return ms_obj(ms_run.obj); }

static void put(const MsPlace *p, int mode, int airborne)
{
    s2f.pos = v3(p->x8 * 128, p->h, p->y8 * 128);
    s2f.mode = mode;
    s2f.airborne = airborne;
    s2f.speed = 0;
}

static int mission(int id)
{
    for (int i = 0; i < ms_count(); i++)
        if (ms_def(i)->id == id)
            return i;
    check(0, "mission stable id exists");
    exit(2);
}

static void reset(int map)
{
    pbm_reset();
    pbm_add_own(1, PBG_LEVEL);
    s2f.map = map;
    ms_level_enter(map);
}

static void crossing(const MsPlace *p, int mode)
{
    put(p, mode, mode == FLY);
    s32 *axis = p->kind == PK_RING_X ? &s2f.pos.x : p->kind == PK_RING_Y ? &s2f.pos.z : &s2f.pos.y;
    *axis -= 700;
    tick();
    *axis += 1400;
    tick();
}

static void start(int id)
{
    reset(id == 301 ? 0 : 4);
    int i = mission(id);
    ms_arm(i);
    const MisDef *d = ms_def(i);
    crossing(ms_place(d->start), id == 301 ? DRIVE : FLY);
    frames(2);                      /* BRIEF is a real objective, then the first route. */
    check(ms_run.state == MS_RUN, "crossing the new beacon starts the challenge");
}

static void cleaned(void)
{
    frames(1);                      /* Apply the VM's queued goal removal. */
    check(pbm.ngoals == 1 && pbm.goals[0] == 1, "original level goal preserved; mission arrow removed");
    check(!pbm_bad && !pbm.kill_calls, "mission respects the tested Payback API");
}

static void drive_success(void)
{
    start(301);
    check(objective()->op == OP_RACE, "relay opens with a driving leg");
    const MisObj *o = objective();
    int obj = ms_run.obj;
    put(ms_place(o->place + o->n - 1), DRIVE, 0);
    tick();
    check(ms_run.obj == obj && !ms_run.count, "skipping to a relay leg's finish earns no checkpoints");
    put(ms_place(o->place), FOOT, 0);
    tick();
    check(!ms_run.count, "a driver cannot claim the relay on foot");
    int legs = 0, checkpoints = 0;
    for (int guard = 0; guard < 100 && ms_run.state == MS_RUN; guard++) {
        o = objective();
        if (o->op != OP_RACE) {
            tick();
            continue;
        }
        int before = ms_run.obj;
        put(ms_place(o->place + ms_run.count), DRIVE, 0);
        tick();
        checkpoints++;
        if (ms_run.obj != before || ms_run.state != MS_RUN)
            legs++;
    }
    check(legs == 3 && checkpoints >= 30, "all three connected relay legs run in order");
    check(ms_run.state == MS_DONE && pbm_evs[EV_MIS_DONE] == 1, "relay finishes exactly once");
    check(pbm_credits == ms_def(mission(301))->pay, "relay pays its declared reward once");
    cleaned();
}

static void roof_success(void)
{
    start(302);
    const MisDef *d = ms_def(mission(302));
    const MsPlace *last_ring = 0;
    for (int i = 0; i < d->nobj; i++) {
        const MisObj *o = ms_obj(d->obj0 + i);
        if (o->op == OP_RINGS)
            last_ring = ms_place(o->place + o->n - 1);
    }
    V3 station = station_at(d->map);
    check(last_ring && last_ring->x8 * 128 == station.x && last_ring->y8 * 128 == station.z &&
          last_ring->h < station.y, "last ascent ring is below the actual runtime station");
    int landings = 0, rings = 0, enter = 0, dock = 0;
    for (int guard = 0; guard < 100 && ms_run.state == MS_RUN; guard++) {
        const MisObj *o = objective();
        int before = ms_run.obj;
        switch (o->op) {
        case OP_LAND:
            put(ms_place(o->place), FLY, 1);
            tick();
            check(ms_run.obj == before, "flying through a roof pad is not a landing");
            s2f.airborne = 0;
            s2f.speed = 800;
            tick();
            check(ms_run.obj == before, "a fast roof touch is not a safe landing");
            s2f.speed = 0;
            s2f.mode = FOOT;          /* The landed pilot steps out, then must board again. */
            tick();
            check(ms_run.obj != before, "a slow settled roof landing advances");
            landings++;
            break;
        case OP_ENTER:
            s2f.mode = FOOT;
            tick();
            check(ms_run.obj == before, "the next flight waits while the pilot is on foot");
            s2f.mode = FLY;
            s2f.airborne = 1;
            tick();
            enter++;
            break;
        case OP_RINGS:
            crossing(ms_place(o->place + ms_run.count), FLY);
            rings++;
            break;
        case OP_SPACE:
            s2f.pos.y = 11000;
            tick();
            check(ms_run.obj == before, "space step does not accept city altitude");
            s2f.pos.y = 30000;
            tick();
            break;
        case OP_DOCK:
            s2f.docked = 0;
            frames(3);
            check(ms_run.obj == before && ms_run.state == MS_RUN, "orbital altitude alone does not finish the mission");
            s2f.docked = 1;
            tick();
            dock++;
            break;
        default:
            tick();
            break;
        }
    }
    check(landings == 3 && enter == 3 && rings >= 8 && dock == 1, "roofs, relaunches, ascent rings and docking all execute");
    check(ms_run.state == MS_DONE && pbm_evs[EV_MIS_DONE] == 1, "roof mission finishes exactly once at the station");
    check(pbm_credits == ms_def(mission(302))->pay, "roof mission pays its declared reward once");
    cleaned();
}

static void failures(void)
{
    for (int id = 301; id <= 302; id++) {
        start(id);
        s2_ev(EV_DEATH, 0, 0);
        tick();
        check(ms_run.state == MS_IDLE && ms_run.nfail == 1 && pbm_evs[EV_MIS_FAIL] == 1,
              "death fails and releases the optional challenge");
        check(!pbm_credits, "failed challenge gives no reward");
        cleaned();
        start(id);
        const MisDef *d = ms_def(mission(id));
        s2f.pos = v3(2 * 1024, 0, 2 * 1024);
        for (int guard = 0; guard < d->par * 30 + 40 && ms_run.state == MS_RUN; guard++)
            tick();
        check(ms_run.state == MS_IDLE && ms_run.nfail == 1 && pbm_evs[EV_MIS_FAIL] == 1,
              "the declared time limit is enforced");
        check(!pbm_credits, "timeout gives no reward");
        cleaned();
    }
}

int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f)
        return 2;
    size_t n = fread(s2_blob_store, 1, 1 << 16, f);
    if (!n || fgetc(f) != EOF)
        return 2;
    fclose(f);
    drive_success();
    roof_success();
    failures();
    printf("city missions: %s (%d checks)\n", fails ? "FAIL" : "PASS", checks);
    return fails != 0;
}
