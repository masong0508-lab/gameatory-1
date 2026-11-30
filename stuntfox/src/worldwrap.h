/* The playable city repeats at its two-cell Payback safety border. Wrapping
   changes position only: orientation, momentum and altitude belong to motion. */
#ifndef WORLDWRAP_H
#define WORLDWRAP_H
#include "world.h"
#include "physics.h"

#define WORLD_WRAP_LO (2 * CELL)
#define WORLD_WRAP_SPAN ((CITY - 4) * CELL)
#define WORLD_WRAP_HI (WORLD_WRAP_LO + WORLD_WRAP_SPAN)

static inline s32 world_wrap_axis(s32 p, int fractional_bits)
{
    const s32 lo = WORLD_WRAP_LO << fractional_bits;
    const s32 span = WORLD_WRAP_SPAN << fractional_bits;
    if (p >= lo && p < lo + span)
        return p;
    /* Taking the remainder before subtracting the origin also handles the
       extreme signed coordinates without overflowing p - lo. */
    p %= span;
    if (p < 0)
        p += span;
    return p < lo ? p + span : p;
}

static inline V3 world_wrap_point(V3 p)
{
    p.x = world_wrap_axis(p.x, 0);
    p.z = world_wrap_axis(p.z, 0);
    return p;
}

static inline V3 world_wrap_fine(V3 p)
{
    p.x = world_wrap_axis(p.x, FX);
    p.z = world_wrap_axis(p.z, FX);
    return p;
}

/* Shortest separation on the repeating map, in world units. Do not apply to
   velocity vectors: only to a subtraction of two positions. */
static inline s32 world_wrap_separation(s32 d)
{
    if (d >= -WORLD_WRAP_SPAN / 2 && d <= WORLD_WRAP_SPAN / 2)
        return d;
    d %= WORLD_WRAP_SPAN;
    if (d > WORLD_WRAP_SPAN / 2)
        d -= WORLD_WRAP_SPAN;
    else if (d < -WORLD_WRAP_SPAN / 2)
        d += WORLD_WRAP_SPAN;
    return d;
}

static inline V3 world_wrap_delta(V3 d)
{
    d.x = world_wrap_separation(d.x);
    d.z = world_wrap_separation(d.z);
    return d;
}
#endif
