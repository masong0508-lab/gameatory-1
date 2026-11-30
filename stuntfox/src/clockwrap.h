#ifndef CLOCKWRAP_H
#define CLOCKWRAP_H
#include "gba.h"

/* Clocks are modulo 2^32. Samples must be less than half a cycle apart.
   A normal forward wrap is not a restart; a backward reset is not elapsed time. */
static inline int sf_clock_backwards(u32 before, u32 now)
{
    return (now - before) >= 0x80000000u;
}

static inline int sf_deadline_pending(u32 now, u32 deadline)
{
    u32 left = deadline - now;
    return left != 0 && left < 0x80000000u;
}
#endif
