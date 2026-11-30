/* A projected deck edge can extend into a cell without a deck texture. */
#include <string.h>
#include "world.h"
#include "render.h"

extern const u16 *tex_tab;
void tex_flat_cell(u8 *dst, int pairs, int cell, int row2);
World world;
const u8 pb_pmap[256] = {[8] = 73};

int main(void)
{
    static const u16 tables[3] = {1, 2, 3};
    static const Cell ground = {0};
    u16 pixels[4];
    world.cell = &ground;
    world.ctex = tables;
    world.lower_dtex = tables + 1;
    world.dtex = tables + 2;
    for (int i = 0; i < 3; i++) {
        memset(pixels, 33, sizeof pixels);
        tex_tab = tables + i;
        tex_flat_cell((u8 *)pixels, 2, 0, 4);
        for (int k = 0; k < 4; k++)
            if (pixels[k] != (i == 0 ? 0x4949 : 0x2121))
                return i + 1;
    }
    return 0;
}
