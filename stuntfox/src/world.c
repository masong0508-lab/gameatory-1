/* The city data: built at build time from the player's Payback ROM (tools/mkworld.py). */
#include "world.h"
#include "render.h"                /* (LOOK_SUNK) */

World world;

/* the height of the highest thing the physics can meet (a block's top, a deck, a wall, a railing, a loop), so that a body over it
   has nothing of the city to be tested against (physics.c, ship.c): a few hundred thousand cycles once, at a level's load */
static s32 world_top(void)
{
    s32 t = 0;
    for (int i = 0; i < CITY * CITY; i++) {
        if (world.cell[i].hi > t)
            t = world.cell[i].hi;
        for (int k = 0; k < 2; k++) {
            const s8 *d = &(k ? world.deck2 : world.deck)[4 * i];
            if (d[0] | d[1]) {
                s32 y = ((d[1] > d[2] ? d[1] : d[2]) + HBIAS) * 64;
                if (y > t)
                    t = y;
            }
        }
        if (world.wall[i] & 15) {
            s32 y = (((const s8 *)world.wall)[CITY * CITY + 2 * i + 1] + HBIAS) * 64;
            if (y > t)
                t = y;
        }
    }
    for (int i = 0; i < world.ntree; i++) {
        const Tree *r = &world.tree[i];
        if (r->kind >= 2 && r->kind <= 5 && RAIL_BASE(r) + 192 > t)
            t = RAIL_BASE(r) + 192;
    }
    for (int i = 0; i < world.nloop; i++)
        if (2 * world.loop[i].r + 256 > t)
            t = 2 * world.loop[i].r + 256;
    return t + 64;
}

static void world_load(const u32 *h)
{
    const u8 *base = (const u8 *)h;
    world.nbox = h[1];
    world.nlot = h[2];
    world.nramp = h[3];
    world.nloop = h[4];
    world.nitem = h[5];
    world.nline = h[6];
    world.ntree = h[7];
    world.box = (const Box *)(base + h[9]);
    world.lot = (const Lot *)(base + h[10]);
    world.ramp = (const Ramp *)(base + h[11]);
    world.loop = (const Loop *)(base + h[12]);
    world.sector = (const u16 *)(base + h[13]);
    world.item = (const u16 *)(base + h[14]);
    world.cell = (const Cell *)(base + h[15]);
    world.far = (const u16 *)(base + h[16]);
    world.line = (const Line *)(base + h[17]);
    world.tree = (const Tree *)(base + h[18]);
    world.ctex = (const u16 *)(base + h[19]);
    world.btex = (const u16 *)(base + h[20]);
    world.deck = (const s8 *)(base + h[21]);
#ifdef MERGE
    const u16 *banks = world.btex + 16 * world.nbox;
    world.bank_offsets = (const u8 *)banks < base + h[21] ? banks : 0;
    world.bank_faces = world.bank_offsets ? (const ShoreFace *)(banks + world.nramp + 1) : 0;
    world.first_deck_box = world.first_upper_box = -1;
    world.lower_dtex = 0;
#ifdef LOOK_SUNK
    world.sunk_set = 0;
#endif
    if (world.bank_offsets) {
        const u16 *layers = (const u16 *)(world.bank_faces + banks[world.nramp]);
        if ((const u8 *)(layers + 4) <= base + h[21] && layers[0] == 0x5544) {
            world.first_deck_box = layers[1];
            world.first_upper_box = layers[2];
            if (layers[3])
                world.lower_dtex = layers + 4;
#ifdef LOOK_SUNK
            const u16 *sunk = layers + 4 + (layers[3] ? CITY * CITY : 0);    /* (tools/sunkwall.py) */
            if ((const u8 *)(sunk + 2) <= base + h[21] && sunk[0] == 0x5355)
                world.sunk_set = (const u8 *)(sunk + 2);
#endif
        }
    }
#endif
    world.yoff = (s32)h[8];
    world.wall = base + h[22];
    world.deck2 = (const s8 *)(base + h[23]);
    world.dtex = (const u16 *)(base + h[24]);
    world.swim = base + h[25];
    world.nladder = *(const u16 *)(world.swim + CITY * CITY);
    world.ladder = (const Ladder *)(world.swim + CITY * CITY + 4);
    world.top = world_top();
}

#ifdef MERGE
/* every map's world, placed above Payback's own 8 MiB by build.py (gen/merge_sig.c) */
extern const u32 *const world_table[NWORLD];

u8 world_grid;                     /* the grid whose world is loaded (the station hangs over it: space.c) */

void world_select(int grid)
{
    world_load(world_table[world_grid = grid]);
}
#else
extern const u32 world_data[];

void world_init(void)
{
    world_load(world_data);
}
#endif

/* A floor/deck top is a plane inside its cell. The two ends of the clipped
   segment suffice, including the far edge where the local coordinate is CELL. */
static inline s32 top_height(s32 lo, s32 hi, int shape, int x, int z)
{
    switch (shape) {
    case 2: return lo + (((hi - lo) * z) >> 10);
    case 3: return lo + (((hi - lo) * x) >> 10);
    case 4: return lo + (((hi - lo) * (CELL-z)) >> 10);
    case 5: return lo + (((hi - lo) * (CELL-x)) >> 10);
    default: return hi;
    }
}

int world_deck(s32 x, s32 z, int k, s32 *bottom, s32 *top)
{
    if (x < 0 || z < 0 || x >= CITY * CELL || z >= CITY * CELL)
        return 0;
    const s8 *d = &(k ? world.deck2 : world.deck)[4 * ((x >> 10) * CITY + (z >> 10))];
    if (!(d[0] | d[1]))
        return 0;
    *bottom = (d[0] + HBIAS) * 64;
    s32 hi = (d[1] + HBIAS) * 64, lo = (d[2] + HBIAS) * 64, fx = x & 1023, fz = z & 1023;
    *top = top_height(lo, hi, (u8)d[3], fx, fz);
    return d[3] < 2 ? 1 : d[3];
}

static int cell_segment(int x, int z, V3 a, V3 b, s32 clearance, int shot)
{
    if ((u32)x >= CITY || (u32)z >= CITY)
        return shot && (a.y < 0 || b.y < 0);
    int i = x * CITY + z;
    a.x -= x*CELL; b.x -= x*CELL; a.z -= z*CELL; b.z -= z*CELL;
    if (shot) {
        const Cell *c = &world.cell[i];
        if (a.y < c->hi || b.y < c->hi) {
            if (a.y < top_height(c->lo, c->hi, c->shape, a.x, a.z) ||
                b.y < top_height(c->lo, c->hi, c->shape, b.x, b.z))
                return 1;
        }
    }
    const s8 *d = world.deck + 4*i, *upper = world.deck2 + 4*i;
    if (!(d[0] | d[1] | upper[0] | upper[1]))
        return 0;
    for (int k = 0; k < 2; k++, d = upper) {
        if (!(d[0] | d[1]))
            continue;
        s32 floor = (d[0]+HBIAS)*64 - clearance;
        if (a.y < floor && b.y < floor)
            continue;
        s32 lo = (d[2]+HBIAS)*64, hi = (d[1]+HBIAS)*64;
        if (a.y <= top_height(lo,hi,d[3],a.x,a.z) + clearance ||
            b.y <= top_height(lo,hi,d[3],b.x,b.z) + clearance)
            return 1;
    }
    return 0;
}

static int rail_crossing(int x, int z, int mask, s32 y)
{
    if ((u32)x >= CITY || (u32)z >= CITY)
        return 0;
    int i = x*CITY + z;
    if (!(world.wall[i] & mask))
        return 0;
    const s8 *h = (const s8 *)world.wall + CITY*CITY;
    s32 base = (h[2*i]+HBIAS)*64;
    return y > base-32 && y < base+192;       /* rendered railing height */
}

static int bound_cell(s32 p)
{
    return p < 0 ? -1 : p >= CITY*CELL ? CITY : p >> 10;
}

/* Exact integer v*n/d, n <= d. Usual projectile and camera steps fit the
   32-bit multiply. Very long rays use shifts, as GBA has no 64-bit divider. */
static u32 scaled_step(u32 v, u32 n, u32 d)
{
    if ((v | n) <= 65535)
        return v*n/d;
    u64 residual = (u64)v*n, unit = (u64)d << 31;
    u32 q = 0;
    for (u32 bit = 1u << 31; bit; bit >>= 1, unit >>= 1) {
        if (residual >= unit) {
            residual -= unit;
            q |= bit;
        }
    }
    return q;
}

static s32 interpolated(s32 a, s32 b, u32 n, u32 d)
{
    if (a == b) return a;
    return b > a ? a + (s32)scaled_step((u32)b-(u32)a,n,d)
                 : a - (s32)scaled_step((u32)a-(u32)b,n,d);
}

V3 world_segment_point(V3 a, V3 b, u32 n, u32 d)
{
    if (!n) return a;
    if (n == d) return b;
    return v3(interpolated(a.x, b.x, n, d), interpolated(a.y, b.y, n, d), interpolated(a.z, b.z, n, d));
}

static int city_segment(V3 a, V3 b, s32 clearance, int shot)
{
    int x = bound_cell(a.x), z = bound_cell(a.z);
    int ex = bound_cell(b.x), ez = bound_cell(b.z);
    if (x == ex && z == ez)
        return cell_segment(x,z,a,b,clearance,shot);
    int sx = b.x >= a.x ? 1 : -1, sz = b.z >= a.z ? 1 : -1;
    u32 dx = sx > 0 ? (u32)b.x-a.x : (u32)a.x-b.x;
    u32 dz = sz > 0 ? (u32)b.z-a.z : (u32)a.z-b.z;
    V3 start = a;
    while (x != ex || z != ez) {
        int edge_x = (x+(sx>0))*CELL, edge_z = (z+(sz>0))*CELL;
        u32 nx = sx > 0 ? (u32)edge_x-a.x : (u32)a.x-edge_x;
        u32 nz = sz > 0 ? (u32)edge_z-a.z : (u32)a.z-edge_z;
        int cross_x = x != ex, cross_z = z != ez;
        if (cross_x && cross_z) {
            u64 tx = (u64)nx*dz, tz = (u64)nz*dx;
            cross_x = tx <= tz;
            cross_z = tz <= tx;
        }
        u32 n = cross_x ? nx : nz, d = cross_x ? dx : dz;
        V3 edge = v3(cross_x ? edge_x : interpolated(a.x,b.x,n,d),
                     interpolated(a.y,b.y,n,d),
                     cross_z ? edge_z : interpolated(a.z,b.z,n,d));
        if (cell_segment(x,z,start,edge,clearance,shot))
            return 1;
        int mask = (cross_x ? (sx > 0 ? 2 : 8) : 0) |
                   (cross_z ? (sz > 0 ? 4 : 1) : 0);
        if (shot && rail_crossing(x,z,mask,edge.y))
            return 1;
        if (cross_x) x += sx;
        if (cross_z) z += sz;
        int opposite = ((mask<<2) | (mask>>2)) & 15;
        if (shot && rail_crossing(x,z,opposite,edge.y))
            return 1;
        start = edge;
    }
    return cell_segment(x,z,start,b,clearance,shot);
}

int shot_blocked(V3 a, V3 b)
{
    return city_segment(a,b,0,1);
}

int world_segment_hits_deck(V3 a, V3 b, s32 clearance)
{
    return city_segment(a,b,clearance,0);
}

/* Start between the floor the actor stands on and the nearest overhead slab.
   In particular, a pedestrian standing on a bridge must keep their full view. */
V3 world_camera_anchor(V3 pos, s32 height)
{
    s32 y = pos.y + height;
    if (pos.y <= world.top) {
        for (int layer = 0; layer < 2; layer++) {
            s32 bottom, top;
            if (world_deck(pos.x, pos.z, layer, &bottom, &top) && pos.y < bottom && y > bottom - 41)
                y = bottom - 41;
        }
    }
    return v3(pos.x, y, pos.z);
}

/* Largest safe part of the camera boom. A roof between its two endpoints
   still occludes the actor. Only refine the distance on an actual collision. */
s32 world_camera_reach(V3 anchor, V3 offset, s32 limit)
{
    V3 end = vadd(anchor, vscale(offset, limit));
    if (anchor.y > world.top + 40 && end.y > world.top + 40)
        return limit;
    if (!world_segment_hits_deck(anchor, end, 40))
        return limit;
    s32 clear = 0;
    for (int i = 0; i < 5; i++) {
        s32 mid = (clear + limit) / 2;
        if (world_segment_hits_deck(anchor, vadd(anchor, vscale(offset, mid)), 40))
            limit = mid;
        else
            clear = mid;
    }
    return clear;
}

int world_wall(s32 x, s32 z, s32 *bottom, s32 *top)
{
    if (x < 0 || z < 0 || x >= CITY * CELL || z >= CITY * CELL)
        return 0;
    int i = (x >> 10) * CITY + (z >> 10), b = world.wall[i] & 15;
    if (b) {
        const s8 *r = (const s8 *)world.wall + CITY * CITY + 2 * i;
        *bottom = (r[0] + HBIAS) * 64;
        *top = (r[1] + HBIAS) * 64;
    }
    return b;
}

int world_rails(s32 x, s32 z)
{
    if (x < 0 || z < 0 || x >= CITY * CELL || z >= CITY * CELL)
        return 0;
    return world.wall[(x >> 10) * CITY + (z >> 10)] >> 4;
}

int world_water(s32 x, s32 z, s32 *surface)
{
    const Cell *c = world_cell(x, z);
    if (c->shape != SHAPE_WATER)
        return 0;
    *surface = c->hi;
    return 1;
}

const Cell *world_cell(s32 x, s32 z)
{
    int cx = x >> 10, cz = z >> 10;
    if (cx < 0) cx = 0;
    if (cz < 0) cz = 0;
    if (cx > 127) cx = 127;
    if (cz > 127) cz = 127;
    return &world.cell[cx * CITY + cz];
}

s32 world_ground(s32 x, s32 z)
{
    if (x < 0 || z < 0 || x >= CITY * CELL || z >= CITY * CELL)
        return 0;
    const Cell *c = &world.cell[(x >> 10) * CITY + (z >> 10)];
    return top_height(c->lo, c->hi, c->shape, x & 1023, z & 1023);
}

/* normal (1.14) of a top of shape 2..5 (as a Cell's) rising d units over the cell */
static V3 shape_normal(int shape, s32 d)
{
    switch (shape) {
    case 2: return vnorm(v3(0, 1024, -d));
    case 3: return vnorm(v3(-d, 1024, 0));
    case 4: return vnorm(v3(0, 1024, d));
    case 5: return vnorm(v3(d, 1024, 0));
    default: return v3(0, ONE, 0);
    }
}

V3 world_normal(s32 x, s32 z)
{
    const Cell *c = world_cell(x, z);
    return shape_normal(c->shape, c->hi - c->lo);
}

V3 world_deck_normal(s32 x, s32 z, int k)
{
    if (x < 0 || z < 0 || x >= CITY * CELL || z >= CITY * CELL)
        return v3(0, ONE, 0);
    const s8 *d = &(k ? world.deck2 : world.deck)[4 * ((x >> 10) * CITY + (z >> 10))];
    return shape_normal((u8)d[3], (d[1] - d[2]) * 64);
}
