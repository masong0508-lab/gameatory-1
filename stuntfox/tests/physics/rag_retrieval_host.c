/* Exercise the production ragdoll lifetime and settling physics on an original
   flat synthetic floor. No borrowed map, model, or ROM data are required. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define RAG_HOST
#include "../../src/ragdoll.c"
#include "../../src/worldwrap.h"

World world;
static Cell cells[CITY * CITY];
static s8 decks[CITY * CITY * 4];
static int automatic = 1, checks, failures;

int opt_auto_retrieval(void) { return automatic; }
int world_deck(s32 x, s32 z, int k, s32 *bottom, s32 *top)
{ (void)x; (void)z; (void)k; (void)bottom; (void)top; return 0; }
int world_wall(s32 x, s32 z, s32 *bottom, s32 *top)
{ (void)x; (void)z; (void)bottom; (void)top; return 0; }

#define CHECK(test, label) do { checks++; if (!(test)) { fprintf(stderr, "FAIL: %s\n", label); failures++; } } while (0)

static Rag *start(int on, int own, int height)
{
    rag_clear();
    memset(cells, 0, sizeof cells);
    memset(decks, 0, sizeof decks);
    world.cell = cells;
    world.deck = world.deck2 = decks;
    automatic = on;
    rag_grav_k = height ? 0 : 4;
    rag_wacky = 0;
    int k = rag_throw(v3(64 * CELL, height, 64 * CELL), 0, v3(0, 0, 0), v3(0, 0, 0), 0, 0, own, 0);
    CHECK(k >= 0, "ragdoll starts");
    Rag *r = &rags[k < 0 ? 0 : k];
    r->own = own;
    return r;
}

static void lifetime(void)
{
    Rag *r = start(1, 1, 12000);
    r->age = 2400;
    rag_tick(1);
    CHECK(r->state == RAG_FREE, "On preserves the old airborne recovery timeout");
    r = start(0, 1, 12000);
    r->age = 2400;
    rag_tick(1);
    CHECK(r->state == RAG_FLY && r->own, "Off does not discard a long-floating player ragdoll");
    r->age = 65534;
    rag_tick(6);
    CHECK(r->age >= 65000 && r->state == RAG_FLY, "long-lived player ragdoll age cannot wrap");
    automatic = 1;
    rag_tick(1);
    CHECK(r->state == RAG_FREE, "reenabling retrieval allows the existing timeout recovery");
    r = start(0, 0, 12000);
    r->age = 2400;
    rag_tick(1);
    CHECK(r->state == RAG_FREE, "Off does not retain unrelated NPC ragdolls forever");
}

static void settling(void)
{
    Rag *r = start(0, 1, 0);
    for (int i = 0; i < 600 && r->state == RAG_FLY; i++)
        rag_tick(4);
    CHECK(r->state == RAG_REST, "Off retains natural ragdoll floor settling");
    rag_rise(r, 0);
    for (int i = 0; i < 100 && r->state == RAG_RISE; i++)
        rag_tick(4);
    CHECK(r->state == RAG_UP, "explicit ragdoll recovery still works with automatic retrieval Off");
}

static void wrapping(void)
{
    for (int sx = -1; sx <= 1; sx++)
        for (int sz = -1; sz <= 1; sz++) {
            if (!sx && !sz) continue;
            Rag *r = start(0, 1, 12000);
            s32 cx = 64 * CELL - sx, cz = 64 * CELL - sz;
            r->o[0] = r->kx = cx;
            r->o[2] = r->kz = cz;
            for (int i = 0; i < RAG_P; i++) {
                r->v[i][0] = sx * (8 << SH);
                r->v[i][2] = sz * (8 << SH);
            }
            Rag before = *r;
            rag_tick(1);
            Rag control = *r;       /* same motion and floor, away from the seam */
            *r = before;
            s32 x = sx < 0 ? WORLD_WRAP_LO + 1 : sx > 0 ? WORLD_WRAP_HI - 1 : cx;
            s32 z = sz < 0 ? WORLD_WRAP_LO + 1 : sz > 0 ? WORLD_WRAP_HI - 1 : cz;
            r->o[0] = r->kx = x;
            r->o[2] = r->kz = z;
            rag_tick(1);
            CHECK(r->o[0] == control.o[0] + x - cx - sx * WORLD_WRAP_SPAN
                  && r->o[2] == control.o[2] + z - cz - sz * WORLD_WRAP_SPAN,
                  "owned ragdoll reaches the opposite edge with its motion overshoot");
            CHECK(!memcmp(r->x, control.x, sizeof r->x) && !memcmp(r->v, control.v, sizeof r->v),
                  "origin rebase preserves every joint and velocity through edges and corners");
            CHECK(r->state == RAG_FLY && r->own && r->age == control.age && r->o[1] == control.o[1],
                  "ragdoll wrapping preserves ownership, lifetime and height without tearing");
        }
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "lifetime")) lifetime();
    else if (!strcmp(argv[1], "settle")) settling();
    else if (!strcmp(argv[1], "wrap")) wrapping();
    else return 2;
    printf("ragdoll retrieval %s: %d checks, %d failures\n", argv[1], checks, failures);
    return failures != 0;
}
