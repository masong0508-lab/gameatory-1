/* Fox Station's pictures (stage 2, S; station.h): the sky in the rooms' windows, the crew's portraits and the crew files' page.
   All of it is ROM data (st_blob: tools/content/station.py packs stsky.py, stfaces.py and stwords.py's FILES) in the screen's own
   palette indices, drawn straight into the page: nothing is kept in RAM. The page is VRAM, which takes 16 or 32 bits at a time
   and never a single byte. */
#include "stage2.h"
#include "station.h"
#include "campaign.h"
#include "mission.h"
#include "spacegame.h"
#include "draw2d.h"
#include "render.h"
#include "palette.h"

#define INK COLOR(M_CREAM, 3, 0)
#define HI COLOR(M_ACCENT, 3, 0)
#define TITLE COLOR(M_GLOW, 3, 0)
#define DIM COLOR(M_STEEL, 1, 0)
#define PANEL COLOR(M_ROAD, 0, 0)
#define PLATE COLOR(M_ROAD, 1, 0)
#define HELP COLOR(M_STEEL, 3, 0)

/* ---- the sky ---- */
/* n words of one colour. On the GBA by DMA 3 from one word, as draw2d.c's d_fill does it (Payback's sound interrupt uses DMA 3
   too, so interrupts wait meanwhile); anywhere else a plain loop */
#ifdef __arm__
#define REG_DMA3SAD (*(volatile u32 *)0x040000d4)
#define REG_DMA3DAD (*(volatile u32 *)0x040000d8)
#define REG_DMA3CNT (*(volatile u32 *)0x040000dc)
static void fill32(u32 *d, u32 c, int n)
{
    volatile u32 src = c;
    u16 ime = REG_IME;
    REG_IME = 0;
    REG_DMA3CNT = 0;
    REG_DMA3SAD = (u32)&src;
    REG_DMA3DAD = (u32)d;
    REG_DMA3CNT = n | 0x85000000;
    REG_IME = ime;
}
#else
static void fill32(u32 *d, u32 c, int n)
{
    while (n-- > 0)
        *d++ = c;
}
#endif

/* one colour over x = a .. b - 1 (a < b) of a row of the page */
static void span(u8 *row, int a, int b, u32 c)
{
    if (a & 1) {
        u16 *p = (u16 *)(row + a - 1);
        *p = (*p & 0x00ff) | c << 8;
        a++;
    }
    if (b & 1) {
        u16 *p = (u16 *)(row + --b);
        *p = (*p & 0xff00) | c;
    }
    c |= c << 8;
    if (b - a >= 24) {                                   /* a long run: whole words, by DMA */
        if (a & 2)
            *(u16 *)(row + a) = c, a += 2;
        int n = (b - a) >> 2;
        fill32((u32 *)(row + a), c | c << 16, n);
        a += n << 2;
    }
    for (u16 *p = (u16 *)(row + a); a < b; a += 2)
        *p++ = c;
}

/* the sky stands still on the screen (it is very far away): the page's (x, y) shows its pixel (x + ox, y + oy), in the colours of
   the city the station hangs over. Empty space first, then each row's runs of everything else, cut to the box */
void st_sky(int x0, int y0, int x1, int y1, int ox, int oy)
{
    const StSky *sk = (const StSky *)(st_blob + st_head()->off_sky);
    const u16 *start = (const u16 *)(st_blob + sk->off_row), *runs = (const u16 *)(st_blob + sk->off_run);
    const u8 *col = st_blob + sk->off_col + 16 * (s2f.map < sk->ntab - 1 ? s2f.map : sk->ntab - 1);
    u8 *row = r_target() + y0 * 240;
    d_fill(x0, y0, x1 - x0, y1 - y0, 0x100 | col[sk->base & 15]);
    for (int y = y0; y < y1; y++, row += 240) {
        if ((unsigned)(y + oy) >= sk->h)
            continue;
        const u16 *r = runs + 2 * start[y + oy], *e = runs + 2 * start[y + oy + 1];
        for (; r < e; r += 2) {
            int a = r[0] - ox, b = a + (r[1] & 0xfff);
            if (b <= x0)
                continue;
            if (a >= x1)
                break;
            span(row, a < x0 ? x0 : a, b > x1 ? x1 : b, col[r[1] >> 12]);
        }
    }
}

/* ---- the portraits ---- */
/* who's face at (x, y), x a multiple of 4: mood 0..2 the dialogue's 48 x 48 (calm, glad, grave), 3 the file's 64 x 64 */
void st_face(int who, int mood, int x, int y)
{
    if (who <= 0 || who >= C_N)
        return;
    const StFace *f = (const StFace *)(st_blob + st_head()->off_face) + who;
    int n = mood < 3 ? ST_FACE_TALK : ST_FACE_FILE;
    u32 at = mood >= 3 ? f->file : f->talk[mood] ? f->talk[mood] : f->talk[0];
    if (!at || x < 0 || x + n > 240)
        return;
    const u32 *s = (const u32 *)(st_blob + at);
    u8 *page = r_target();
    x &= ~3;
    for (int r = 0; r < n; r++, s += n >> 2) {
        if ((unsigned)(y + r) >= 160)
            continue;
        u32 *d = (u32 *)(page + (y + r) * 240 + x);
        for (int k = 0; k < n >> 2; k++)
            d[k] = s[k];
    }
}

/* ---- the crew files ---- */
static int popc(u32 v)
{
    int n = 0;
    for (; v; v &= v - 1)
        n++;
    return n;
}

static int len(const char *s)
{
    int n = 0;
    while (s[n])
        n++;
    return n;
}

static void right(int x, int y, const char *s, int color) { d_text(x - TEXT_W * len(s), y, s, color); }

/* the story talks of one crew member (0: of everybody) that have been heard, and how many there are */
static int talks(int who, int *of)
{
    const StHead *h = st_head();
    int n = 0, m = 0;
    for (int i = 0; i < h->nent; i++) {
        const StEnt *e = st_ent(i);
        if (e->flags || (who && e->crew != who))
            continue;
        m++;
        n += st_heard(e->id);
    }
    *of = m;
    return n;
}

static char *count(char *p, const char *what, int n, int of)
{
    p = d_cat(p, what);
    p = d_num(p, n);
    if (of >= 0)
        p = d_cat(p, "/"), p = d_num(p, of);
    return p;
}

/* the pilot's own record, from the campaign as it stands */
static void stats(int x, int y)
{
    char b[44], *p;
    int open = 0, all = 0, acts = 0, nacts = 0, medals = 0, jobs = 0, heard, said;
    for (int c = 0; c < ms_nchap() && c < CP_CHAPS; c++) {
        if (ms_chap(c)->flags & CH_RESERVED)
            continue;
        int n = ms_chap(c)->nact > 8 ? 8 : ms_chap(c)->nact;
        all++;
        open += c <= cp_prog.chap_unlocked;
        acts += popc(cp_prog.acts[c] & ((1 << n) - 1));
        nacts += n;
        medals += popc(cp_prog.medals[c]);
        jobs += cp_prog.contracts[c];
    }
    SgProgress sp;
    sg_get_progress(&sp);
    heard = talks(0, &said);
    p = count(b, "CHAPTERS OPEN ", open, all);
    count(p, "   ACTS DONE ", acts, nacts);
    d_text(x, y, b, INK);
    p = count(b, "CITY MEDALS ", medals, -1);
    count(p, "   FOX MEDALS ", popc(sp.medals), 12);
    d_text(x, y + 10, b, INK);
    p = count(b, "CONTRACTS ", jobs, -1);
    count(p, "   CREDITS ", sg_credits(), -1);
    d_text(x, y + 20, b, INK);
    count(b, "TALKS HEARD ", heard, said);
    d_text(x, y + 30, b, INK);
    d_text(x, y + 40, !cp_active() ? "THE CAMPAIGN IS NOT RUNNING" : cp_ace() ? "ACE MODE: ON" : "ACE MODE: OFF (WIN THE FINALE)", HELP);
}

/* the page: a file's portrait and header, then one of its three pages. A file whose time has not come shows its name and what
   its seal says; a page whose time has not come, when it will */
void st_files(void)
{
    const StHead *h = st_head();
    char b[44], *p;
    d_fill(0, 0, 240, 160, PANEL);
    d_text(6, 4, "CREW FILES", TITLE);
    d_hline(6, 233, 14, DIM);
    if (!h->nfile)
        return;
    const StFile *f = (const StFile *)(st_blob + h->off_file) + (stw.cur < h->nfile ? stw.cur : 0);
    count(b, "FILE ", (stw.cur < h->nfile ? stw.cur : 0) + 1, h->nfile);
    right(234, 4, b, HELP);
    d_fill(8, 18, 64, 64, PLATE);
    d_text(82, 20, st_text(f->name), HI);
    if (!st_cond(f->cond)) {
        d_text(37, 46, "?", DIM);
        d_text(82, 32, "SEALED", HELP);
        d_hline(6, 233, 85, DIM);
        d_text(6, 100, st_text(f->sealed), INK);
        d_text(6, 151, "< >: FILE   B: BACK", HELP);
        return;
    }
    st_face(f->who, 3, 8, 18);
    d_text(82, 32, st_text(f->role), INK);
    d_text(82, 46, "KIND", HELP);
    d_text(118, 46, st_text(f->kind), INK);
    d_text(82, 58, "HOME", HELP);
    d_text(118, 58, st_text(f->home), INK);
    if (f->who != C_VEX) {                               /* (nobody aboard has talked with her) */
        int of, n = talks(f->who == C_FOX ? 0 : f->who, &of);
        count(b, "", n, of);
        d_text(82, 70, "TALKS", HELP);
        d_text(118, 70, b, n == of ? HI : INK);
    }
    d_hline(6, 233, 85, DIM);
    const StPage *pg = &f->page[stw.page % 3];
    d_text(6, 88, st_text(pg->title), TITLE);
    count(b, "PAGE ", stw.page % 3 + 1, 3);
    right(234, 88, b, HELP);
    if (!st_cond(pg->cond))
        d_text(6, 100, st_text(pg->lock), HELP);
    else if (pg->flags & P_STATS)
        stats(6, 100);
    else {
        const char *t = st_text(pg->text);
        for (int row = 0; *t && row < 5; row++) {
            for (p = b; *t && *t != '\n' && p < b + 38;)
                *p++ = *t++;
            *p = 0;
            if (*t == '\n')
                t++;
            d_text(6, 100 + row * 10, b, INK);
        }
    }
    d_text(6, 151, "< >: FILE   A: PAGE   B: BACK", HELP);
}
