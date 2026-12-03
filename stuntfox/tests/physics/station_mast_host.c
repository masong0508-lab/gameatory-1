/* Fly the production Arwing against the station, then enter the hangar using the tractor beam. */
#include <stdio.h>
#include "../../src/spacegame.c"

u32 frame_count;
u8 sw_moon_near;
void s2_ev(int event, int a, int b) { (void)event; (void)a; (void)b; }
int sw_on(void) { return 0; }
int sw_solid(V3 p, Hit *h) { (void)p; (void)h; return 0; }

static int failures;
static void check(int result, const char *name)
{
    if (!result) { puts(name); failures++; }
}

static void advance(Ship *s)
{
    V3 start = s->b.pos;
    M3 start_m = s->b.m;
    ship_update(s, KEY_A);
    station_parts(s, start, &start_m);
}

static void fly_mast(int heading, int offset, int height, int speed, int contact)
{
    Ship s = {0};
    M3 m;
    myaw(&m, heading);
    V3 center = vadd(station_pos, mlocal(&m, v3(offset, height, speed == 175 ? -484 : -500)));
    ship_reset(&s, center, heading);
    s.gear = 0;
    s.b.vel = vscale(m.f, speed * (1 << FX));
    advance(&s);
    V3 nose = vadd(vsub(ship_at(&s),station_pos), mlocal(&s.b.m,hull_at[0]));
    int along = vdot(nose,m.f);
    if (contact) {
        if (along > -80 || s.impact < 80 * (1 << FX)) {
            printf("boost crossed mast, heading %d, nose %d, impact %d\n",heading,along,s.impact);
            failures++;
        }
    } else {
        check(along > 80 && s.impact == 0, "clear flight beside or over the beacon");
    }
}

int main(void)
{
    station_pos = v3(63488,34000,30720);
    ship_engine = 2;
    for (int i=0;i<4;i++) {
        fly_mast(i*16384,0,1700,245,1);
        fly_mast(i*16384,82,1700,245,0);
    }
    fly_mast(0, 0, 1700, 175, 1);
    fly_mast(0, 80, 1700, 245, 0);
    fly_mast(0, 0, 2550, 245, 0);
    for (int miss = 0; miss <= 1; miss++) {
        Ship bank = {0};
        ship_reset(&bank, vadd(station_pos, v3(-442,1700,miss ? -262 : -322)),8192);
        bank.gear = 0;
        bank.b.vel = vscale(bank.b.m.f, 245 * (1 << FX));
        advance(&bank);
        check(miss ? bank.impact == 0 : bank.impact > 0,
              miss ? "diagonal near miss" : "diagonal enters and leaves a mast corner");
    }
    Ship docked = {0};
    ship_reset(&docked,vadd(station_pos,v3(100,-140,HUB_HZ+3200)),32768);
    sg_state = SG_FLY;
    check(sg_select(&docked) && sg_state == SG_DOCKING,"tractor beam accepts bay approach");
    for (int tick=0; tick<800 && sg_state==SG_DOCKING; tick++)
        docking(&docked);
    V3 delta=vsub(ship_at(&docked),sg_pad());
    check(sg_state==SG_DOCKED && !(delta.x|delta.y|delta.z), "tractor beam reaches the landing pad");
    return failures != 0;
}
