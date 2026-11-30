/* Small immutable ROM reads can reuse 16 bytes without fetching and evicting
 * entire 4 KiB pages. The main page store remains authoritative on collisions. */
#ifndef B3_SCALAR_H
#define B3_SCALAR_H
#ifndef B3_SCALAR_SETS
#define B3_SCALAR_SETS 512u
#endif
#define B3_SCALAR_BYTES 16u
_Static_assert(B3_SCALAR_SETS && !(B3_SCALAR_SETS & (B3_SCALAR_SETS-1u)),
               "scalar cache set count must be a power of two");
static u32 b3_scalar_words[B3_SCALAR_SETS][B3_SCALAR_BYTES/4]
    __attribute__((section(".sfncache.r3"), aligned(4)));
static u32 b3_scalar_tags[B3_SCALAR_SETS]
    __attribute__((section(".sfncache.r1"), aligned(4)));

static __attribute__((noinline)) const u8 *b3_scalar_slice(u32 off)
{
    u32 key = off / B3_SCALAR_BYTES;
    u32 slot = (key ^ (key >> 9) ^ (key >> 16)) & (B3_SCALAR_SETS - 1u);
    if (b3_scalar_tags[slot] != key + 1u) {
        const u8 *page = rom_page(off >> 12);
        const u32 *src = (const u32 *)(page + (off & (4096u - B3_SCALAR_BYTES)));
        for (u32 i = 0; i < B3_SCALAR_BYTES / 4; i++)
            b3_scalar_words[slot][i] = src[i];
        b3_scalar_tags[slot] = key + 1u;
    }
    return (const u8 *)b3_scalar_words[slot] + (off & (B3_SCALAR_BYTES - 1u));
}
#endif
