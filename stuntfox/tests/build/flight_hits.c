/* Drive the same shot update as the game, with a small city and two opposing targets. */
#include <stdio.h>
#include <string.h>
#include "../../src/spacegame.c"

u32 frame_count;
Camera cam;
u8 sgx_shed, sgx_par;
static int wall, prop_stop, shielded, failures;
int shot_blocked(V3 a, V3 b) { (void)a; (void)b; return wall; }
int prop_hit(V3 *p, V3 step) {
    if (!prop_stop) return 0;
    *p = vadd(vsub(*p, step), vshr(step, prop_stop));
    return 1;
}
int city_near(V3 a,V3 b,u32 *m) { (void)a; (void)b; m[0]=m[1]=0; return 0; }
int city_hit(V3 p,int d,const u32 *m) { (void)p; (void)d; (void)m; return 0; }
void city_blast(V3 p,int d,s32 r,int skip) { (void)p; (void)d; (void)r; (void)skip; }
int sgx_foes(void) { return !!foes[0].kind; }
s32 sgx_radius(const Foe *f) { (void)f; return 380; }
int sgx_shielded(int k) { (void)k; return shielded; }
int sgx_damage(int k,int d) { return (foes[k].hp -= d) <= 0; }
static Ship ship;
static V3 center(void) { return v3(4000,2000,4000); }
static void setup(V3 from, V3 vel, int owner) {
    memset(shots,0,sizeof shots);
    memset(foes,0,sizeof foes);
    memset(&ship,0,sizeof ship);
    wall = prop_stop = shielded = 0;
    sg_state=SG_FLY;
    V3 c=center();
    ship.b.pos=v3(c.x << FX,c.y << FX,c.z << FX);
    foes[0].kind=F_RAIDER; foes[0].p=c; foes[0].hp=10;
    shoot(vadd(c,from), vel, owner, -1);
    shield=100;
}
static void expect(const char *name,int result,int wanted) {
    if (result!=wanted) { printf("%s: got %d, expected %d\n",name,result,wanted); failures++; }
}
static void advance(void) { shots_tick(&ship, 0, 0); }
int main(void) {
    V3 grazing=v3(-430,0,312), vel=v3(200,0,200);
    setup(grazing,vel,S_LASER); advance();
    expect("laser crosses one corner",foes[0].hp,8);
    setup(v3(-430,380,312),vel,S_MISSILE); foes[0].hp=17; advance();
    expect("missile touches closed top face",foes[0].hp,5);
    setup(grazing,vel,S_LASER); foes[0].hp=1; credits=10; advance(); advance();
    expect("one raider payout",credits,50);
    setup(v3(-430,0,343),vel,S_LASER); advance();
    expect("separate times on different axes",foes[0].hp,10);
    setup(grazing,vel,S_LASER); wall=1; advance();
    expect("wall covers raider",foes[0].hp,10);
    setup(grazing,vel,S_LASER); prop_stop=3; advance();
    expect("street prop before raider",foes[0].hp,10);
    setup(grazing,vel,S_LASER); prop_stop=1; advance();
    expect("raider hull before street prop",foes[0].hp,8);
    setup(grazing,vel,S_LASER); foes[0].tag=1; shielded=1; advance();
    expect("shielded hull lets bolt through",shots[0].life,49);
    setup(v3(-400,0,250),v3(160,0,150),S_ENEMY); shots[0].pad=11; advance();
    expect("batched bolt crosses Arwing corner",shield,89);
    setup(v3(-380,0,270),v3(180,0,180),S_ENEMY); advance();
    expect("ordinary hostile bolt crosses Arwing corner",shield,94);
    setup(v3(-380,200,270),v3(180,0,180),S_ENEMY); advance();
    expect("Arwing outer face stays open",shield,100);
    setup(v3(-450,0,0),v3(0,0,0),S_LASER);
    V3 prior[NFOE];
    prior[0] = vadd(center(),v3(-100,0,0));
    shots_tick(&ship,prior,1);
    expect("moving raider crosses a bolt",foes[0].hp,8);
    setup(v3(-450,0,0),v3(0,0,0),S_LASER);
    shots_tick(&ship,prior,0);
    expect("newly spawned slot has no old path",foes[0].hp,10);
    return !!failures;
}

int city_tag(int i) { (void)i; return 0; }
int city_target_at(int i,V3 *p,V3 *v) { (void)i; (void)p; (void)v; return 0; }
char *d_num(char *s,int n) { (void)n;return s; }
char *d_cat(char *s,const char *t) { (void)t;return s; }
void s2_ev(int e,int a,int b) { (void)e; (void)a; (void)b; }
void sgx_killed(int i) { foes[i].kind=F_NONE; }
