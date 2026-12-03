/* Exercise the production ROM row copier and the original RLE fallback.
   The test supplies a generated stand-in station blob, not owner assets. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "station.h"
#include "stage2.h"
#include "render.h"

StState stw;
S2Frame s2f;
static u32 frame[240 * 160 / 4], expect[240 * 160 / 4];
const StHead *st_head(void) { return (const StHead *)st_blob; }
u8 *r_target(void) { return (u8 *)frame; }

static void check(const StSky *s, int x0, int y0, int x1, int y1, int ox, int oy)
{
    memset(frame, 0xa5, sizeof frame);
    memset(expect, 0xa5, sizeof expect);
    const u8 *tab = st_blob + s->off_col + 16 * s2f.map;
    const u16 *starts = (const u16 *)(st_blob + s->off_row);
    const u16 *runs = (const u16 *)(st_blob + s->off_run);
    u8 *dst = (u8 *)expect;
    for (int y = y0; y < y1; y++) {
        memset(dst + y * 240 + x0, tab[s->base], x1 - x0);
        int sy = y + oy;
        if (sy < 0 || sy >= s->h) continue;
        for (int j = starts[sy]; j < starts[sy+1]; j++) {
            int a = runs[2*j] - ox, b = a + (runs[2*j+1] & 0xfff);
            if (a < x0) a = x0;
            if (b > x1) b = x1;
            if (b > a) memset(dst + y*240 + a, tab[runs[2*j+1] >> 12], b-a);
        }
    }
    st_sky(x0, y0, x1, y1, ox, oy);
    assert(memcmp(frame, expect, sizeof frame) == 0);
}
int main(void)
{
    const StSky *s = (const StSky *)(st_blob + st_head()->off_sky);
    const StSkyFast *fs = (const StSkyFast *)(st_blob + s->off_fast);
    unsigned cases = 0;
    for (int r = 0; r < R_N; r++) {
        const StSkyFast *f = fs + r;
        if (!f->w) continue;
        stw.room = r;
        for (int map = 0; map < s->ntab; map++) {
            s2f.map = map;
            check(s,f->x,f->y,f->x+f->w,f->y+f->h,f->ox,f->oy); cases++;
            /* Cropped and one-row copies, including first/last rows. */
            for (int y=f->y; y<f->y+f->h; y++) {
                check(s,f->x+4,y,f->x+f->w-4,y+1,f->ox,f->oy); cases++;
            }
            /* An outside rectangle and a changed camera offset take RLE. */
            check(s,0,0,240,160,f->ox,f->oy); cases++;
            check(s,f->x,f->y,f->x+f->w,f->y+f->h,f->ox+1,f->oy-1); cases++;
        }
    }
    printf("%u runtime sky cases passed\n",cases);
    return 0;
}
