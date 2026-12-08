/* See draw2d.h. */
#include "draw2d.h"
#include "render.h"
#include "palette.h"
#include "tex.h"

extern const u32 font_tiles[];         /* tables.c: ASCII 32..95, 4 bits a pixel, 1 = ink, 2 = shadow */

#if defined(PS1) && defined(MERGE)
static int pal_of(int c) { int v = c >= 0x100 ? c & 0xff : pb_pmap[c]; return SF_SKY_KEEP(v); }   /* (the PS1's sky: render.h) */
#else
static int pal_of(int c) { return c >= 0x100 ? c & 0xff : pb_pmap[c]; }
#endif
int d_pal(int c) { return pal_of(c); }

static inline void put(u8 *page, int x, int y, int c)
{
    u16 *p = (u16 *)(page + y * 240 + (x & ~1));
    *p = x & 1 ? (*p & 0xff) | (c << 8) : (*p & 0xff00) | c;
}

void d_pixel(int x, int y, int color)
{
    if ((unsigned)x < 240 && (unsigned)y < 160)
        put(r_target(), x, y, pal_of(color));
}

/* one whole letter, inside the screen (text is drawn every frame). The GBA game has it by hand in
   IWRAM, glyph.s, a pair of pixels at a time by lut, which glyph_lut makes for the text's colours;
   glyph_ref is the same pixels in C (the PS1 and the PC builds draw with it, and an A/B build,
   -DSPD_AB, checks glyph.s by it). */
#if defined(MERGE) && defined(__arm__) && !defined(PS1)
#define GLYPH_ASM
void glyph(u8 *at, const u32 *g, const u32 *lut);
static void glyph_lut(u32 *lut, u32 ink, u32 shadow)
{
    const u32 c[3] = {0, ink, shadow};
    for (int b = 0; b < 3; b++)
        for (int a = 0; a < 3; a++)
            lut[a | b << 4] = c[a] | c[b] << 8 | (a ? 0 : 0xffu << 16) | (b ? 0 : 0xffu << 24);
}
#endif
#if !defined(GLYPH_ASM) || defined(SPD_AB)
#ifdef GLYPH_ASM
extern u32 spd_off;
static void glyph_ref(u8 *at, const u32 *g, u32 ink, u32 shadow)
#else
#define glyph_ref glyph                 /* (there, under the name it always had) */
HOT3 static void glyph_ref(u8 *at, const u32 *g, u32 ink, u32 shadow)
#endif
{
    for (int r = 0; r < 8; r++, at += 240) {
        u32 w = g[r];
        for (int k = 0; w; k++, w >>= 4) {
            u32 v = w & 15;
            if (!v)
                continue;
#if defined(PS1)
            at[k] = v == 1 ? ink : shadow;     /* (the PS1's page lies in its RAM, which takes a byte: no read of the pair) */
#else
            u8 *a = at + k;
            u16 *p = (u16 *)((u32)a & ~1);
            u32 c = v == 1 ? ink : shadow;
            *p = (u32)a & 1 ? (*p & 0xff) | (c << 8) : (*p & 0xff00) | c;
#endif
        }
    }
}
#endif

void d_text(int x, int y, const char *s, int color)
{
    u8 *page = r_target();
    int ink = pal_of(color), shadow = pal_of(COLOR(M_ROAD, 0, 0));
#ifdef GLYPH_ASM
    u32 lut[0x23];
    glyph_lut(lut, ink, shadow);
#endif
    for (; *s; s++, x += TEXT_W) {
        int ch = *s;
        if (ch >= 'a' && ch <= 'z')
            ch -= 32;
        if (ch <= 32 || ch > 95)
            continue;
        const u32 *g = &font_tiles[(ch - 32) * 8];
        if (x >= 1 && x + 7 <= 240 && y >= 0 && y + 8 <= 160) {
#ifdef GLYPH_ASM
#ifdef SPD_AB
            if (spd_off & 2)
                glyph_ref(page + y * 240 + x - 1, g, ink, shadow);
            else
#endif
            glyph(page + y * 240 + x - 1, g, lut);
#else
            glyph_ref(page + y * 240 + x - 1, g, ink, shadow);
#endif
            continue;
        }
        for (int r = 0; r < 8; r++) {
            int yy = y + r;
            if ((unsigned)yy >= 160)
                continue;
            u32 w = g[r];
            for (int k = 0; w; k++, w >>= 4) {
                int v = w & 15, xx = x + k - 1;
                if (v && (unsigned)xx < 240)
                    put(page, xx, yy, v == 1 ? ink : shadow);
            }
        }
    }
}

void d_rect(int x, int y, int w, int h, int color)
{
    int c = pal_of(color);
    if (x < 0) w += x, x = 0;
    if (x + w > 240) w = 240 - x;
    if (y < 0) h += y, y = 0;
    if (y + h > 160) h = 160 - y;
    if (w <= 0 || h <= 0)
        return;
    /* pixel pairs where it can (VRAM takes 16-bit writes), single pixels at odd ends */
    u8 *row = r_target() + y * 240;
    u16 cc = c | c << 8;
    for (; h > 0; h--, row += 240) {
        int i = x, e = x + w;
        if (i & 1)
            put(row, i++, 0, c);
        for (u16 *p = (u16 *)(row + i); i + 1 < e; i += 2)
            *p++ = cc;
        if (i < e)
            put(row, i, 0, c);
    }
}

#define REG_DMA3SAD (*(volatile u32 *)0x040000d4)
#define REG_DMA3DAD (*(volatile u32 *)0x040000d8)
#define REG_DMA3CNT (*(volatile u32 *)0x040000dc)

void d_fill(int x, int y, int w, int h, int color)
{
    u8 *page = r_target();
    u32 c = pal_of(color);
    c |= c << 8;
    c |= c << 16;
    x &= ~3;
    w = (w + 3) & ~3;
    if (x < 0) w += x, x = 0;
    if (x + w > 240) w = 240 - x;
    if (y < 0) h += y, y = 0;
    if (y + h > 160) h = 160 - y;
    if (w <= 0)
        return;
    /* a row at a time by DMA 3 from one word (source fixed). Payback's sound interrupt uses DMA 3
       too, so interrupts wait meanwhile (as in merge.c's copy32) */
    volatile u32 src = c;
    for (int j = 0; j < h; j++) {
        u16 ime = REG_IME;
        REG_IME = 0;
        REG_DMA3CNT = 0;
        REG_DMA3SAD = (u32)&src;
        REG_DMA3DAD = (u32)(page + (y + j) * 240 + x);
        REG_DMA3CNT = (w >> 2) | 0x85000000;
        REG_IME = ime;
    }
}

void d_panel(int x, int y, int w, int h)
{
    u8 *page = r_target();
    x &= ~1;
    w = (w + 1) & ~1;
    if (x < 0) w += x, x = 0;
    if (x + w > 240) w = 240 - x;
    for (int j = y; j < y + h; j++) {
        if ((unsigned)j >= 160)
            continue;
        u16 *p = (u16 *)(page + j * 240 + x);
        for (int i = 0; i < w; i += 2, p++) {
            u16 v = *p;
            int a = pb_shade[0][pb_shade[0][v & 0xff]], b = pb_shade[0][pb_shade[0][v >> 8]];
            *p = a | b << 8;
        }
    }
}

void d_hline(int x0, int x1, int y, int color)
{
    if ((unsigned)y >= 160)
        return;
    if (x0 < 0) x0 = 0;
    if (x1 > 239) x1 = 239;
    d_rect(x0, y, x1 - x0 + 1, 1, color);
}

void d_vline(int x, int y0, int y1, int color)
{
    if ((unsigned)x >= 240)
        return;
    int c = pal_of(color);
    if (y0 > y1) { int t = y0; y0 = y1; y1 = t; }
    if (y0 < 0) y0 = 0;
    if (y1 > 159) y1 = 159;
    u8 *page = r_target();
    for (int y = y0; y <= y1; y++)
        put(page, x, y, c);
}

/* the corners of a square, a pixel at a time with no calls: a target's brackets, eight lines drawn by d_hline and d_vline cost
   four times as much */
void d_corners(int x, int y, int r, int color)
{
    u8 *page = r_target();
    int c = pal_of(color);
    for (int k = 0; k < 4; k++) {
        int sx = k & 1 ? -1 : 1, sy = k & 2 ? -1 : 1;
        int cx = x + (k & 1 ? r : -r), cy = y + (k & 2 ? r : -r);
        for (int i = 0; i < 3; i++) {
            int px = cx + sx * i, py = cy + sy * i;
            if ((unsigned)px < 240 && (unsigned)cy < 160)
                put(page, px, cy, c);
            if ((unsigned)cx < 240 && (unsigned)py < 160 && i)
                put(page, cx, py, c);
        }
    }
}

/* n / 10 and its remainder by shifts and adds (a division would be a BIOS call) */
static u32 div10(u32 n, u32 *rem)
{
    u32 q = (n >> 1) + (n >> 2);
    q += q >> 4;
    q += q >> 8;
    q += q >> 16;
    q >>= 3;
    u32 r = n - q * 10;
    if (r > 9)
        q++, r -= 10;
    *rem = r;
    return q;
}

char *d_num(char *buf, int v)
{
    char t[12];
    int n = 0;
    if (v < 0) {
        *buf++ = '-';
        v = -v;
    }
    u32 u = v, r;
    do {
        u = div10(u, &r);
        t[n++] = '0' + r;
    } while (u);
    while (n)
        *buf++ = t[--n];
    *buf = 0;
    return buf;
}

char *d_time(char *buf, int s)
{
    if (s < 0) s = 0;
    buf = d_num(buf, s / 60);
    *buf++ = ':';
    *buf++ = '0' + (s % 60) / 10;
    *buf++ = '0' + s % 10;
    *buf = 0;
    return buf;
}

char *d_cat(char *buf, const char *s)
{
    while (*s)
        *buf++ = *s++;
    *buf = 0;
    return buf;
}

/* Payback's letters: 8 bytes each (width, height, a byte, the offset of its pixels), 256 to a font;
   the pixels a byte each, 0 clear (its text routine, 0x08029198, and blitter, 0x08028ac4) */
#define PB_GLYPH ((const u8 *)0x0809a694)
#define PB_GLYPH_PIX ((const u8 *)0x0809d694)
static int pb_adv(int font) { return font == PBF_TITLE ? 15 : 7; }   /* (its menus step 7) */

int pb_text_w(const char *s, int font)
{
    int n = 0;
    while (s[n])
        n++;
    return n * pb_adv(font);
}

void pb_text(int x, int y, const char *s, int font)
{
    u8 *page = r_target();
    for (; *s; s++, x += pb_adv(font)) {
        const u8 *g = PB_GLYPH + ((font << 8) + (u8)*s) * 8;
        int w = g[0] | g[1] << 8, h = g[2];
        if (!w || x >= 240 || x + w <= 0)
            continue;
        const u8 *px = PB_GLYPH_PIX + (g[4] | g[5] << 8 | g[6] << 16 | g[7] << 24);
        for (int r = 0; r < h; r++, px += w) {
            int yy = y + r;
            if ((unsigned)yy >= 160)
                continue;
            for (int k = 0; k < w; k++)
                if (px[k] && (unsigned)(x + k) < 240)
                    put(page, x + k, yy, px[k]);
        }
    }
}
