#include <stdio.h>
#include <string.h>
#include "world.h"
#include "spacegame.h"

static Cell cells[CITY * CITY];
static s8 decks[2][CITY * CITY * 4];
static u8 walls[CITY * CITY * 3];
static int fails;
static V3 point(int x, int y, int z) { return (V3){x, y, z}; }
static void reset(void)
{
    memset(cells, 0, sizeof cells);
    memset(decks, 0, sizeof decks);
    memset(walls, 0, sizeof walls);
    world.top = 2048; world.cell = cells; world.deck = decks[0]; world.deck2 = decks[1]; world.wall = walls;
}
static void slab(int layer, int x, int z, int bottom, int low, int high, int shape)
{
    s8 *d = decks[layer] + 4 * (x*CITY + z);
    d[0] = bottom / 64 - HBIAS; d[1] = high / 64 - HBIAS;
    d[2] = low / 64 - HBIAS; d[3] = shape;
}
static void rail(int x, int z, int side)
{
    int i = x*CITY + z;
    walls[i] = 1<<side;
    walls[CITY*CITY + 2*i] = (u8)-HBIAS;
}
static void expect(const char *test, int expected, V3 a, V3 b)
{
    int result = shot_blocked(a,b);
    if (result != expected) {
        printf("%s: got %d, expected %d\n", test,result,expected);
        fails++;
    }
}
int main(void)
{
    reset();
    V3 a = point(200,700,512), b = point(3000,700,512);
    expect("clear three cells", 0, a,b);
    slab(1,1,0,640,768,768,1);
    expect("intermediate upper deck",1,a,b);
    expect("under bridge",0,point(200,620,512),point(3000,620,512));
    expect("over bridge",0,point(200,850,512),point(3000,850,512));
    expect("entry above slab after early ascent",0,point(0,100,512),point(1300,1150,512));
    reset(); rail(1,0,1);
    expect("intermediate rail",1,point(200,100,512),point(3100,100,512));
    reset(); rail(0,0,1);
    expect("rail at actual crossing",1,point(1000,100,100),point(1500,960,100));
    expect("already above rail",0,point(100,10,100),point(1030,220,100));
    reset(); rail(0,0,2);
    expect("diagonal leaves east, not south",0,point(1000,100,900),point(1300,100,1100));
    reset(); cells[CITY].hi=512;
    expect("intermediate raised ground",1,point(200,400,512),point(3000,400,512));
    reset(); slab(0,1,0,384,512,1024,3);
    expect("slope struck at entry",1,point(1000,400,512),point(1900,1300,512));
    expect("flies above parallel slope",0,point(1024,520,512),point(2024,1020,512));
    reset(); slab(0,1,0,640,768,768,1);
    a=point(200,620,512); b=point(3000,620,512);
    if (world_segment_hits_deck(a,b,19) || !world_segment_hits_deck(a,b,20)) {
        puts("deck clearance below slab"); fails++;
    }
    a.y = b.y = 800;
    if (world_segment_hits_deck(a,b,31) || !world_segment_hits_deck(a,b,32)) {
        puts("deck clearance above slab"); fails++;
    }
    reset(); cells[CITY].hi=512; rail(1,0,1);
    if (world_segment_hits_deck(point(200,100,512),point(3100,100,512),16)) {
        puts("deck-only query must ignore railing and ground"); fails++;
    }
    reset(); slab(0,1,0,640,768,768,1);
    expect("zero-width corner touch skips the adjacent cell",0,point(512,700,512),point(1536,700,1536));
    expect("negative travel, starts outside city",1,point(3200,700,512),point(-200,700,512));
    reset(); slab(0,1,0,640,768,768,1);
    a = point(1024, 540, 500);
    V3 anchor = world_camera_anchor(a, 150);
    if (anchor.y != 599 || world_camera_anchor(point(1024,768,500),150).y != 918) {
        puts("camera anchor at underside and on deck surface"); fails++;
    }
    a=point(210,700,512); V3 span=point(2800,0,0);
    s32 reach=world_camera_reach(a,span,ONE);
    V3 stop=vadd(a,vscale(span,reach));
    if (stop.x >= 1024 || stop.x < 1024-90 || world_segment_hits_deck(a,stop,40)) {
        puts("camera sees through intermediate roof"); fails++;
    }
    if (world_camera_reach(point(210,580,512),span,ONE) != ONE ||
        world_camera_reach(point(210,820,512),span,ONE/2) != ONE/2) {
        puts("clear camera lost distance under or above deck"); fails++;
    }
    return fails != 0;
}
