#if defined(PS1) && defined(SFNAT_GPU_FRAME)
#include "sfgpu_api.h"
#endif
/* Payback's tiles on the ground, roofs and walls (MERGE build). See tex.h.

   The ground: every screen row of a flat ground lies at one depth (unless the camera rolls),
   so where the ground is along each row is worked out once a frame, at both ends of the row.
   When the camera rolls (the Arwing banking), depth changes along a row, so the ground is
   worked out at SEGS + 1 points along it instead and each piece in between is stepped on
   its own; a piece with an end past the horizon or too far away is drawn flat.
   A span then walks across the city cells it covers, a tile for each. Roofs reuse the same
   rows: a plane h units up is the ground scaled toward the camera.

   Walls are drawn in columns two pixels wide. The texture position at the top and bottom of
   each column comes from the wall's plane (u / w, v / w with u, v, w linear on screen) and is
   stepped linearly in between. */
#include "gba.h"
#include "render.h"
#include "world.h"
#include "palette.h"
#include "tex.h"

#ifdef MERGE

extern const u32 rtab[2048];                /* 2^31 / (2048 + i) */
extern const u32 erecip[2561];              /* 2^24 / i */
void tex_vrun(u8 *dst, int n, u32 uv, u32 duv, const u8 *tile, const u8 *lut, int row2);
void tex_vrun4(u8 *dst, int n, u32 uv, u32 duv, const u8 *tile, const u8 *lut);

/* per pair of screen rows: the ground under the left pixel (units * 256), its step per pixel,
   2^30 / the step per texel (two pixels), and how far the rows reach (units, 0: no ground) */
#if defined(__arm__) && !defined(PS1)
#define ROWS_MEMO                           /* (the GBA game: a frame may keep the last one's, see tex_frame) */
#ifdef MERGE
/* (there gix and giz live in gt, kept with their rows; these two stay, unused, with their names and sizes: the PS1
   build, which has no ROWS_MEMO, pins its own gix and giz to the GBA game's by name (ps1/merged/pin.py), and
   without twins here they would go into its native code's region instead) */
static u32 gix[80] SCRATCH2 __attribute__((used, retain)), giz[80] SCRATCH2 __attribute__((used, retain));
#endif
#else
static u32 gix[80] SCRATCH2, giz[80] SCRATCH2;
#endif
static s32 gfar[80] EWRAM_BSS;
static s32 camx8, camz8;
s32 tex_camy;                               /* (read by tex_walk, texrun.s) */
#define camy tex_camy
/* the camera's height over the plane the rows below are found on: the street's, or with the
   camera under the street (swimming in a canal, in a sunken yard) a plane 1024 under it, so
   the floors down there still get their tiles (the street over it is not seen from below) */
static s32 camh;
#define SEGS 6                               /* pieces of a row when rolled, 40 pixels each */
#define NOGROUND (-32768)
/* when rolled: the ground at each piece's ends, units from the camera (NOGROUND: none) */
/* (a frame uses one set or the other) */
static union {
    struct {
        s32 x[80], z[80], dx[80], dz[80];
#ifdef ROWS_MEMO
        u32 ix[80], iz[80];                 /* (here, not in a frame's scratch: they are kept too) */
        s32 key[12];                        /* the camera they were worked out for: its turn, height, the lens, 1 */
#endif
    } level;
    struct { s16 x[80][SEGS + 1], z[80][SEGS + 1]; } rolled;
} gt EWRAM_BSS;
#define gx gt.level.x
#define gz gt.level.z
#define gdx gt.level.dx
#define gdz gt.level.dz
#ifdef ROWS_MEMO
#define gix gt.level.ix
#define giz gt.level.iz
#define gkey gt.level.key
_Static_assert(sizeof gt == sizeof gt.rolled, "the level set with its key fits in the rolled set's room");
#endif
#define sgx gt.rolled.x
#define sgz gt.rolled.z
static int rolled;
const u16 *tex_tab;                /* the floor being drawn: its cells' tile ids (its TexFloor's) */
int tex_on;
s32 tex_wall_far = TEX_WALL_FAR, tex_floor_far = 1 << 30, tex_far = TEX_FAR;
/* what nearer walls hide (see tex_occlude) */
static u32 cov[110] SCRATCH;
#define cov_top ((u8 *)cov)
#define cov_bot ((u8 *)cov + 120)
#define cov_l ((u8 *)cov + 240)
#define cov_r ((u8 *)cov + 320)
u8 tex_bg;

/* a texture position and a step (texels, 16.16) as packed words (see texrun.s) */
#define PACK(s, t) ((((u32)(s) << 11) & 0xffff0000u) | (((u32)(t) >> 5) & 0xffff))
#define PSTEP(ds, dt) ((((u32)(ds) << 11) & 0xffff0000u) + (u32)((s32)(dt) >> 5))

/* far off or high up a pair of pixels steps over more than a texel, and a texel picked for each
   pair speckles and shimmers: a pair stepping MIP_STEP or more (units * 256: one and a half
   texels; from higher up, where everything slides by faster, less) takes the tile's averages
   over 2 x 2 texels, twice that over 4 x 4, four times over 8 x 8 (pb_mip, by tools/mkmip.py:
   rows of 16, 8 and 4). Rows stepping more than MIP_FLAT are drawn flat, as if past TEX_FAR
   (Payback's average colours). Above 6000 that limit falls with height, to 1.6 texels at
   TEX_TOP where the tiles stop: less than any roof steps there (the tallest are 8192 high), so
   the tiles have faded out row by row, coarsest first, before then. */
#define MIP_STEP 12288
#define MIP_FLAT (4 * MIP_STEP)
extern const u8 pb_mip[][336];
extern const u16 pb_mipof[TEX_IDS];

/* Payback's tile id -> its texels (where Payback keeps it), or 0 */
#define TILE(id) ({ unsigned id_ = (id); const u8 *p_ = id_ < TEX_IDS ? PB_TEXTAB[id_] : 0; \
    u32 a_ = (u32)p_ >> 24; a_ == 8 || a_ == 6 || a_ == 3 || a_ == 2 ? p_ : (const u8 *)0; })

/* (s32)(v >> k) for 0 <= k < 64 (no runtime helper for a variable 64-bit shift; macros, as
   the ARM code in IWRAM cannot inline Thumb functions) */
#define SHR64(v, k) ({ s64 sv_ = (v); int sk_ = (k); s32 hi_ = (s32)(sv_ >> 32); u32 lo_ = (u32)sv_; \
    sk_ >= 32 ? hi_ >> (sk_ - 32) : sk_ ? (s32)(lo_ >> sk_ | (u32)hi_ << (32 - sk_)) : (s32)lo_; })

/* 1 / v for v > 0, as r / 2^(31 + e): v's top bit found by halving (conditional ARM, no loops) */
HOT2 static u32 recip(u32 v, int *e)
{
    u32 t = v;
    int n = 0;
    if (t >= 1u << 16) t >>= 16, n = 16;
    if (t >= 1u << 8) t >>= 8, n += 8;
    if (t >= 1u << 4) t >>= 4, n += 4;
    if (t >= 1u << 2) t >>= 2, n += 2;
    if (t >= 2) n++;
    int s = n - 11;                         /* (v to 2048..4095) */
    *e = s;
    return rtab[(s >= 0 ? v >> s : v << -s) - 2048];
}

/* a * 2^sh / w */
HOT2 static s32 divq(s32 a, s32 w, int sh)
{
    if (w < 0)
        w = -w, a = -a;
    if (!w)
        return 0;
    int e;
    u32 r = recip(w, &e);
    int k = 31 + e - sh;
    s64 p = (s64)a * (s32)r;                /* (r < 2^21) */
    return k >= 0 ? SHR64(p, k) : (s32)p << -k;
}

HOT8 static u32 inv30(s32 v)                /* 2^30 / |v|, |v| at least 16 */
{
    if (v < 0) v = -v;
    if (v < 16) v = 16;
    int e;
    u32 r = recip(v, &e);
    return e + 1 >= 0 ? r >> (e + 1) : r << -(e + 1);
}

const u8 *tex_tile(int id)
{
    return TILE(id);
}

#ifndef PS1
/* The screen and tide stay fixed across the many water spans in one frame. */
u32 tex_water_state[3];              /* displacement tile, reflection minus framebuffer base, phase */
__attribute__((noinline)) static void water_frame(void)
{
    unsigned image = *(volatile u8 *)0x02002c4c;
    unsigned drift = (frame_count >> 4) & 63;
    tex_water_state[0] = (u32)PB_TEXTAB[PB_WAVE_TILE];
    tex_water_state[1] = (u32)PB_REFLECTION + (image == 1 ? PB_REFLECTION_SIZE : 0) - (u32)r_target();
    tex_water_state[2] = drift < 32 ? drift : 63 - drift;
}
#endif

#ifdef ROWS_MEMO
/* rows_frame's rows by hand (tex_rows_asm): the same values from the same integer steps (a level row's ground, steps
   and 2^30 / steps; a rolled row's ends, nearest and step; gfar), but each end worked out in registers, recip and inv30
   inlined, and stored at once (rows_frame's loops: about 215 cycles an end with recip's call; a rolled frame near the
   ground works out 560 ends, 135 000 cycles). a[20]: the rays' start, their step along a row and down the rows (bx by
   bz, ex ey ez, sx sy sz), the first row j (80: none, gfar only cleared), its step dj, up, kf * 3277 (rolled) or
   2 * kf, camh, &gt, gfar, rolled, camx8, camz8, and rtab's address - 8192 (from C as &rtab[0]: a table named in
   the assembler text would stop ps1/merged/compact_math.py, which rewrites the C's reads of it). An end's ground: fa = ((m * t) >> 16) + 1 is at least 1 (m * t <
   2^30, see rows_frame), so 0 is none. A whole row is sky (rows_frame's break, when up) if its first and last ends
   are (ay >= 0: ay is a straight line along it).
   (An A/B build keeps rows_frame in hot4 for spd_off's bit 26 and this in hot6: model_draw goes to ROM there.) */
void tex_rows_asm(const s32 *a);
#ifdef SPD_AB
#define ROWS_SECTION ".iwram6"
#else
#define ROWS_SECTION ".iwram4"
#endif
__asm__(".section " ROWS_SECTION ",\"ax\",%progbits\n"
"    .arm\n"
"    .balign 4\n"
"    .global tex_rows_asm\n"
"    .type tex_rows_asm, %function\n"
"tex_rows_asm:\n"
"    push    {r4-r11, lr}\n"
"    sub     sp, sp, #44\n"             /* 0 ex ey ez, 12 a rolled row's end, 16 camh, 20 a, 24 bx by bz, 36 j, 40 rtab - 8192 */
"    str     r0, [sp, #20]\n"
"    ldr     r1, [r0, #76]\n"
"    str     r1, [sp, #40]\n"
"    ldr     r12, [r0, #60]\n"
"    mov     r1, #0\n"
"    mov     r2, #0\n"
"    mov     r3, #0\n"
"    mov     r4, #0\n"
"    mov     r5, #0\n"
"    mov     r6, #0\n"
"    mov     r7, #0\n"
"    mov     r8, #0\n"
"    mov     lr, #10\n"
"0:  stmia   r12!, {r1-r8}\n"           /* gfar: no ground on any row yet */
"    subs    lr, lr, #1\n"
"    bne     0b\n"
"    ldmia   r0, {r1, r2, r3}\n"
"    add     r12, sp, #24\n"
"    stmia   r12, {r1, r2, r3}\n"
"    add     r12, r0, #12\n"
"    ldmia   r12, {r1, r2, r3}\n"
"    stmia   sp, {r1, r2, r3}\n"
"    ldr     r1, [r0, #52]\n"
"    str     r1, [sp, #16]\n"
"    ldr     r1, [r0, #36]\n"
"    str     r1, [sp, #36]\n"
"    ldr     r1, [r0, #64]\n"
"    cmp     r1, #0\n"
"    beq     .Lrl_row\n"
".Lrr_row:\n"                           /* rolled: a row's 7 ends */
"    ldr     r0, [sp, #36]\n"
"    cmp     r0, #80\n"
"    bhs     .Lr_done\n"
"    ldr     r12, [sp, #20]\n"
"    ldr     r5, [sp, #28]\n"
"    ldr     r1, [r12, #44]\n"
"    cmp     r1, #0\n"
"    beq     1f\n"
"    cmp     r5, #0\n"
"    blt     1f\n"
"    ldr     r2, [sp, #4]\n"
"    add     r3, r2, r2, lsl #1\n"
"    adds    r3, r5, r3, lsl #1\n"
"    bpl     .Lr_done\n"                /* up, and the whole row is sky (its first and last ends): rows_frame's break */
"1:  ldr     r11, [r12, #56]\n"
"    rsb     r1, r0, r0, lsl #3\n"
"    add     r11, r11, r1, lsl #1\n"    /* &sgx[j][0] (sgz: 1120 bytes on) */
"    add     r1, r11, #14\n"
"    str     r1, [sp, #12]\n"
"    ldr     r4, [sp, #24]\n"
"    ldr     r6, [sp, #32]\n"
"    mvn     r7, #0x80000000\n"         /* near */
"    mov     r8, r7\n"                  /* st */
"    mov     r9, #0x80000000\n"         /* the end before's xo (0x80000000: it had no ground) */
"    mov     r10, #0\n"
".Lrr_end:\n"
"    bl      .Lr_calc\n"
"    cmp     r0, #0\n"
"    beq     .Lrr_none\n"
"    cmp     r0, r7\n"
"    movlt   r7, r0\n"
"    cmp     r9, #0x80000000\n"
"    beq     2f\n"
"    subs    r3, r1, r9\n"
"    rsbmi   r3, r3, #0\n"
"    subs    r12, r2, r10\n"
"    rsbmi   r12, r12, #0\n"
"    cmp     r12, r3\n"
"    movgt   r3, r12\n"
"    cmp     r3, r8\n"
"    movlt   r8, r3\n"
"2:  mov     r9, r1\n"
"    mov     r10, r2\n"
"    mov     r2, r2, asr #8\n"
"    add     r3, r11, #1120\n"
"    strh    r2, [r3]\n"
"    mov     r1, r1, asr #8\n"
"    strh    r1, [r11], #2\n"
"3:  ldmia   sp, {r0, r1, r2, r3}\n"
"    add     r4, r4, r0\n"
"    add     r5, r5, r1\n"
"    add     r6, r6, r2\n"
"    cmp     r11, r3\n"
"    bne     .Lrr_end\n"
"    mvn     r0, #0x80000000\n"
"    cmp     r7, r0\n"
"    moveq   r7, #0\n"
"    cmp     r8, r0\n"
"    moveq   r8, #0\n"
"    ldrne   r12, [sp, #20]\n"
"    ldrne   r12, [r12, #48]\n"
"    smullne r0, r1, r12, r8\n"         /* (st * kf * 3277) >> 32 */
"    movne   r8, r1\n"
"    cmp     r7, #0\n"
"    beq     4f\n"
"    cmp     r8, r7\n"
"    movgt   r7, r8\n"
"4:  ldr     r12, [sp, #20]\n"
"    ldr     r0, [sp, #36]\n"
"    ldr     r1, [r12, #60]\n"
"    str     r7, [r1, r0, lsl #2]\n"
"    ldr     r1, [r12, #40]\n"
"    add     r0, r0, r1\n"
"    str     r0, [sp, #36]\n"
"    add     r3, r12, #24\n"
"    ldmia   r3, {r1, r2, r3}\n"
"    add     r12, sp, #24\n"
"    ldmia   r12, {r4, r5, r6}\n"
"    sub     r4, r4, r1\n"
"    sub     r5, r5, r2\n"
"    sub     r6, r6, r3\n"
"    stmia   r12, {r4, r5, r6}\n"
"    b       .Lrr_row\n"
".Lrr_none:\n"
"    mov     r9, #0x80000000\n"
"    mov     r0, #0\n"
"    add     r1, r11, #1120\n"
"    strh    r0, [r1]\n"
"    mov     r0, #0x8000\n"             /* NOGROUND */
"    strh    r0, [r11], #2\n"
"    b       3b\n"
".Lrl_row:\n"                           /* level: a row's 2 ends */
"    ldr     r0, [sp, #36]\n"
"    cmp     r0, #80\n"
"    bhs     .Lr_done\n"
"    ldr     r12, [sp, #20]\n"
"    ldr     r5, [sp, #28]\n"
"    ldr     r1, [r12, #44]\n"
"    cmp     r1, #0\n"
"    beq     1f\n"
"    cmp     r5, #0\n"
"    blt     1f\n"
"    ldr     r2, [sp, #4]\n"
"    adds    r3, r5, r2\n"
"    bpl     .Lr_done\n"
"1:  ldr     r4, [sp, #24]\n"
"    ldr     r6, [sp, #32]\n"
"    bl      .Lr_calc\n"
"    movs    r11, r0\n"
"    beq     .Lrl_next\n"
"    mov     r7, r1\n"
"    mov     r8, r2\n"
"    ldmia   sp, {r0, r1, r2}\n"
"    add     r4, r4, r0\n"
"    add     r5, r5, r1\n"
"    add     r6, r6, r2\n"
"    bl      .Lr_calc\n"
"    cmp     r0, #0\n"
"    beq     .Lrl_next\n"
"    cmp     r11, r0\n"
"    movle   r11, r0\n"
"    sub     r1, r1, r7\n"
"    sub     r2, r2, r8\n"
"    ldr     r3, =17549\n"
"    mov     r1, r1, asr #6\n"
"    mul     r9, r1, r3\n"
"    mov     r2, r2, asr #6\n"
"    mul     r10, r2, r3\n"
"    mov     r9, r9, asr #16\n"         /* gdx */
"    mov     r10, r10, asr #16\n"       /* gdz */
"    ldr     r12, [sp, #20]\n"
"    ldr     r0, [sp, #36]\n"
"    ldr     r3, [r12, #56]\n"
"    add     r3, r3, r0, lsl #2\n"      /* &gx[j] (gz, gdx, gdz, gix, giz: 320 bytes apart) */
"    ldr     r1, [r12, #68]\n"
"    add     r1, r1, r7\n"
"    str     r1, [r3]\n"
"    ldr     r1, [r12, #72]\n"
"    add     r1, r1, r8\n"
"    str     r1, [r3, #320]\n"
"    str     r9, [r3, #640]\n"
"    str     r10, [r3, #960]\n"
"    mov     r0, r9, lsl #1\n"
"    bl      .Lr_inv30\n"
"    str     r0, [r3, #1280]\n"
"    mov     r0, r10, lsl #1\n"
"    bl      .Lr_inv30\n"
"    str     r0, [r3, #1600]\n"
"    eor     r0, r9, r9, asr #31\n"
"    sub     r0, r0, r9, asr #31\n"
"    eor     r1, r10, r10, asr #31\n"
"    sub     r1, r1, r10, asr #31\n"
"    cmp     r0, r1\n"
"    movle   r0, r1\n"
"    ldr     r12, [sp, #20]\n"
"    ldr     r1, [r12, #48]\n"
"    smull   r2, lr, r0, r1\n"          /* (max(|gdx|, |gdz|) * 2 * kf) >> 16 */
"    mov     r2, r2, lsr #16\n"
"    orr     r2, r2, lr, lsl #16\n"
"    cmp     r2, r11\n"
"    movgt   r11, r2\n"
"    ldr     r1, [r12, #60]\n"
"    ldr     r0, [sp, #36]\n"
"    str     r11, [r1, r0, lsl #2]\n"
".Lrl_next:\n"
"    ldr     r12, [sp, #20]\n"
"    ldr     r0, [sp, #36]\n"
"    ldr     r1, [r12, #40]\n"
"    add     r0, r0, r1\n"
"    str     r0, [sp, #36]\n"
"    add     r3, r12, #24\n"
"    ldmia   r3, {r1, r2, r3}\n"
"    add     r12, sp, #24\n"
"    ldmia   r12, {r4, r5, r6}\n"
"    sub     r4, r4, r1\n"
"    sub     r5, r5, r2\n"
"    sub     r6, r6, r3\n"
"    stmia   r12, {r4, r5, r6}\n"
"    b       .Lrl_row\n"
".Lr_done:\n"
"    add     sp, sp, #44\n"
"    pop     {r4-r11, lr}\n"
"    bx      lr\n"
".Lr_calc:\n"                           /* the ray (r4, r5, r6)'s end: r0 fa (0: no ground), r1 xo, r2 zo */
"    mov     r3, r5, asr #9\n"
"    rsbs    r3, r3, #0\n"              /* ndy */
"    movle   r0, #0\n"
"    bxle    lr\n"
"    mov     r0, r4, asr #9\n"
"    eor     r2, r0, r0, asr #31\n"
"    sub     r2, r2, r0, asr #31\n"
"    mov     r0, r6, asr #9\n"
"    eor     r1, r0, r0, asr #31\n"
"    sub     r1, r1, r0, asr #31\n"
"    cmp     r2, r1\n"
"    movlt   r2, r1\n"                  /* m */
"    ldr     r12, [sp, #16]\n"
"    mul     r0, r2, r12\n"
"    rsb     r1, r3, r3, lsl #7\n"
"    sub     r1, r1, r3, lsl #1\n"
"    cmp     r0, r1, lsl #7\n"          /* camh * m >= ndy * 16000: past the horizon or out of reach */
"    movge   r0, #0\n"
"    bxge    lr\n"
"    mov     r12, r3\n"                 /* recip(ndy) */
"    mov     r1, #0\n"
"    cmp     r12, #0x10000\n"
"    movhs   r12, r12, lsr #16\n"
"    movhs   r1, #16\n"
"    cmp     r12, #0x100\n"
"    movhs   r12, r12, lsr #8\n"
"    addhs   r1, r1, #8\n"
"    cmp     r12, #0x10\n"
"    movhs   r12, r12, lsr #4\n"
"    addhs   r1, r1, #4\n"
"    cmp     r12, #4\n"
"    movhs   r12, r12, lsr #2\n"
"    addhs   r1, r1, #2\n"
"    cmp     r12, #2\n"
"    addhs   r1, r1, #1\n"
"    subs    r1, r1, #11\n"             /* e */
"    movge   r12, r3, lsr r1\n"
"    rsblt   r12, r1, #0\n"
"    movlt   r12, r3, lsl r12\n"
"    ldr     r3, [sp, #40]\n"
"    ldr     r3, [r3, r12, lsl #2]\n"
"    mov     r3, r3, lsr #5\n"
"    ldr     r12, [sp, #16]\n"
"    mul     r0, r3, r12\n"             /* t = camh * (inv >> 5) >> (10 + e) */
"    adds    r1, r1, #10\n"
"    movge   r0, r0, asr r1\n"
"    rsblt   r1, r1, #0\n"
"    movlt   r0, r0, lsl r1\n"
"    mul     r3, r0, r2\n"
"    mov     r12, r4, asr #9\n"
"    mul     r1, r0, r12\n"
"    mov     r12, r6, asr #9\n"
"    mul     r2, r0, r12\n"
"    mov     r1, r1, asr #8\n"          /* xo */
"    mov     r2, r2, asr #8\n"          /* zo */
"    mov     r0, r3, asr #16\n"
"    add     r0, r0, #1\n"              /* fa */
"    bx      lr\n"
".Lr_inv30:\n"                          /* inv30(r0); r3 kept */
"    cmp     r0, #0\n"
"    rsblt   r0, r0, #0\n"
"    cmp     r0, #16\n"
"    movlt   r0, #16\n"
"    mov     r12, r0\n"
"    mov     r1, #0\n"
"    cmp     r12, #0x10000\n"
"    movhs   r12, r12, lsr #16\n"
"    movhs   r1, #16\n"
"    cmp     r12, #0x100\n"
"    movhs   r12, r12, lsr #8\n"
"    addhs   r1, r1, #8\n"
"    cmp     r12, #0x10\n"
"    movhs   r12, r12, lsr #4\n"
"    addhs   r1, r1, #4\n"
"    cmp     r12, #4\n"
"    movhs   r12, r12, lsr #2\n"
"    addhs   r1, r1, #2\n"
"    cmp     r12, #2\n"
"    addhs   r1, r1, #1\n"
"    subs    r1, r1, #11\n"
"    movge   r12, r0, lsr r1\n"
"    rsblt   r12, r1, #0\n"
"    movlt   r12, r0, lsl r12\n"
"    ldr     r2, [sp, #40]\n"
"    ldr     r0, [r2, r12, lsl #2]\n"
"    adds    r1, r1, #1\n"
"    movge   r0, r0, lsr r1\n"
"    rsblt   r1, r1, #0\n"
"    movlt   r0, r0, lsl r1\n"
"    bx      lr\n"
"    .ltorg\n"
"    .size tex_rows_asm, .-tex_rows_asm\n"
"    .text\n");

/* rows_frame's set-up (a copy of the one below, which the PS1 runs and an A/B build checks this by: keep them alike),
   its rows by tex_rows_asm. (In ROM: once a frame, a few hundred cycles more than from fast RAM; hot4 holds rows_frame
   in an A/B build and tex_vcol in a release one) */
static void rows_new(void)
{
    V3 r = cam.m.r, u = cam.m.u, f = cam.m.f;
    int on = tex_on && camy <= TEX_TOP;
    rolled = r.y > 600 || r.y < -600;      /* (two degrees: below that a row barely changes depth) */
    s32 a[20];
    a[9] = 80, a[15] = (s32)gfar, a[19] = (s32)((u32)&rtab[0] - 8192);
    if (on) {
        s32 kf = divq(TEX_FAR, camy <= 6000 ? MIP_FLAT : MIP_FLAT - (camy - 6000) * ((MIP_FLAT - 13107) / (TEX_TOP - 6000)), 16);
        s32 cs = rolled ? 80 : 478;
        s32 bx = 158 * u.x + 2 * FOCAL * f.x - 239 * r.x, by = 158 * u.y + 2 * FOCAL * f.y - 239 * r.y,
            bz = 158 * u.z + 2 * FOCAL * f.z - 239 * r.z;
        int up = u.y > 0, j = up ? 79 : 0, dj = up ? -1 : 1;
        a[0] = bx - j * 4 * u.x, a[1] = by - j * 4 * u.y, a[2] = bz - j * 4 * u.z;
        a[3] = cs * r.x, a[4] = cs * r.y, a[5] = cs * r.z;
        a[6] = dj * 4 * u.x, a[7] = dj * 4 * u.y, a[8] = dj * 4 * u.z;
        a[9] = j, a[10] = dj, a[11] = up, a[12] = rolled ? kf * 3277 : 2 * kf, a[13] = camh;
        a[14] = (s32)&gt, a[16] = rolled, a[17] = camx8, a[18] = camz8;
    }
    tex_rows_asm(a);
}

HOT4 static void rows_frame(void)
{
#else
HOT4 void tex_frame(void)
{
#ifndef PS1
    water_frame();
#endif
    camx8 = cam.pos.x << 8;
    camz8 = cam.pos.z << 8;
    camy = cam.pos.y;
    camh = camy >= 16 ? camy : 1024;
#endif
    V3 r = cam.m.r, u = cam.m.u, f = cam.m.f;
    int on = tex_on && camy <= TEX_TOP;
    rolled = r.y > 600 || r.y < -600;      /* (two degrees: below that a row barely changes depth) */
#pragma clang loop unroll(disable)
    for (int j = 0; j < 80; j++)
        gfar[j] = 0;
    if (!on)
        return;
    /* a row's step a pair -> as far as TEX_FAR at the limit: * kf / 65536 */
    s32 kf = divq(TEX_FAR, camy <= 6000 ? MIP_FLAT : MIP_FLAT - (camy - 6000) * ((MIP_FLAT - 13107) / (TEX_TOP - 6000)), 16);
    /* rays through the row pair's pixels, doubled (>> 9 below): the ray through the top row's
       left end, stepped by adds along the row (from end to end) and down the rows */
    int np = rolled ? SEGS + 1 : 2;
    s32 cs = rolled ? 80 : 478;
    s32 bx = 158 * u.x + 2 * FOCAL * f.x - 239 * r.x, by = 158 * u.y + 2 * FOCAL * f.y - 239 * r.y,
        bz = 158 * u.z + 2 * FOCAL * f.z - 239 * r.z;
    s32 ex = cs * r.x, ey = cs * r.y, ez = cs * r.z;
    /* with the camera upright the rays rise up the screen: from the bottom row up, once a whole
       row is above the horizon so are all the rows above it */
    int up = u.y > 0, j = up ? 79 : 0, dj = up ? -1 : 1;
    bx -= j * 4 * u.x, by -= j * 4 * u.y, bz -= j * 4 * u.z;
    s32 sx = dj * 4 * u.x, sy = dj * 4 * u.y, sz = dj * 4 * u.z;
    for (; (unsigned)j < 80; j += dj, bx -= sx, by -= sy, bz -= sz) {
        s32 xo[SEGS + 1], zo[SEGS + 1], fa[SEGS + 1], near = 0x7fffffff, sky = 1;
        s32 ax = bx, ay = by, az = bz, lndy = 0;
        u32 inv = 0;
        int e = 0;
        for (int end = 0; end < np; end++, ax += ex, ay += ey, az += ez) {
            s32 dx = ax >> 9, ndy = -(ay >> 9), dz = az >> 9;
            s32 adx = dx < 0 ? -dx : dx, adz = dz < 0 ? -dz : dz, m = adx > adz ? adx : adz;
            fa[end] = 0;
            xo[end] = zo[end] = 0;
            if (ndy <= 0)
                continue;
            sky = 0;
            if (camh * m >= ndy * 16000)
                continue;                   /* past the horizon or out of reach */
            if (ndy != lndy)
                inv = recip(ndy, &e), lndy = ndy;   /* 1 / ndy = inv / 2^(31 + e), inv < 2^21 */
            s32 t = (s32)(camh * (inv >> 5)), sh = 10 + e;   /* t >> sh: camh * 65536 / ndy */
            t = sh >= 0 ? t >> sh : t << -sh;
            xo[end] = (dx * t) >> 8;        /* (|dx * t| < 2^30: rays reach at most 16000 units) */
            zo[end] = (dz * t) >> 8;
            fa[end] = ((m * t) >> 16) + 1;
            if (fa[end] < near) near = fa[end];
        }
        if (sky && up)
            break;
        /* a row stepping past the limit a pair is as far as one reaching TEX_FAR (rolled: if all
           its pieces do; each piece is checked again for TEX_FAR, not for this) */
        if (rolled) {
            s32 st = 0x7fffffff;
            for (int i = 0; i < np; i++) {
                sgx[j][i] = fa[i] ? xo[i] >> 8 : NOGROUND;
                sgz[j][i] = zo[i] >> 8;
                if (i && fa[i] && fa[i - 1]) {
                    s32 a = xo[i] - xo[i - 1], b = zo[i] - zo[i - 1];
                    a = a < 0 ? -a : a, b = b < 0 ? -b : b;
                    if (b > a) a = b;
                    if (a < st) st = a;
                }
            }
            gfar[j] = near == 0x7fffffff ? 0 : near;   /* (each piece is checked again) */
            st = st == 0x7fffffff ? 0 : (s32)(((s64)st * kf * 3277) >> 32);   /* (a pair: 1 / 20 of a piece) */
            if (gfar[j] && st > gfar[j])
                gfar[j] = st;
            continue;
        }
        if (!fa[0] || !fa[1])
            continue;
        gx[j] = camx8 + xo[0];
        gz[j] = camz8 + zo[0];
        gdx[j] = (((xo[1] - xo[0]) >> 6) * 17549) >> 16;   /* / 239 */
        gdz[j] = (((zo[1] - zo[0]) >> 6) * 17549) >> 16;
        gix[j] = inv30(2 * gdx[j]);
        giz[j] = inv30(2 * gdz[j]);
        gfar[j] = fa[0] > fa[1] ? fa[0] : fa[1];
        s32 a = gdx[j] < 0 ? -gdx[j] : gdx[j], b = gdz[j] < 0 ? -gdz[j] : gdz[j];
        a = (s32)(((s64)(a > b ? a : b) * 2 * kf) >> 16);
        if (a > gfar[j])
            gfar[j] = a;
    }
}

#ifdef ROWS_MEMO
#ifdef SPD_AB
extern u32 spd_off;                 /* (render.c: an A/B build's bits that turn speedups off, to check them by) */
#endif
/* The rows' tables go by the camera's turn, its height and the lens, not by where it is over the map (gx and gz
   apart, which move along with it). So a frame with the same ones as the frame before, walking straight on or
   standing, keeps that frame's tables: about half the frames on foot, 40 000 cycles each. They are a level frame's,
   kept in gt with their key; a rolled frame's take their place there (the frame after one works them out anew, as
   does the frame after one without tiles). */
void tex_frame(void)
{
    water_frame();
    u32 mx = ((u32)cam.pos.x << 8) - (u32)camx8, mz = ((u32)cam.pos.z << 8) - (u32)camz8;
    int was = rolled;                           /* (the last frame's) */
    camx8 = cam.pos.x << 8;
    camz8 = cam.pos.z << 8;
    camy = cam.pos.y;
    camh = camy >= 16 ? camy : 1024;
    const s32 *m = &cam.m.r.x;                  /* (r, u, f: nine words) */
    int level = tex_on && camy <= TEX_TOP && !(cam.m.r.y > 600 || cam.m.r.y < -600);
    if (level && !was && gkey[11] == 1 && gkey[9] == camy && gkey[10] == focal
#ifdef SPD_AB
        && !(spd_off & 8192)
#endif
        ) {
        int i = 0;
        while (i < 9 && gkey[i] == m[i])
            i++;
        if (i == 9) {
            if (mx | mz)
                for (int j = 0; j < 80; j++)
                    gx[j] += mx, gz[j] += mz;
            return;
        }
    }
#ifdef SPD_AB
    if (spd_off & 1u << 26)
        rows_frame();
    else
#endif
        rows_new();
    if (level) {
        for (int i = 0; i < 9; i++)
            gkey[i] = m[i];
        gkey[9] = camy, gkey[10] = focal, gkey[11] = 1;
    } else if (!rolled)
        gkey[11] = 0;                           /* (no tiles: the tables are empty) */
}
#endif

#if defined(__arm__) && !defined(PS1)
/* Does a PT_GROUND polygon with these corners (screen 28.4) paint nothing? It paints only the rows too far for the
   ground's tiles, flat (tex_rows, whose test this is, for the ground's plane): none, if every row raster would go
   down is near. (First a look at the first corner's row: far, in most polygons that have a far row at all, and
   those are kept without more ado.) */
#define ROW_FAR(j) (!gfar[j] || ((s32)((u32)gfar[j] << 16) >> 16) >= tex_far)   /* ((far * 65536) >> 16 >= tex_far) */
int tex_ground_none(const s16 *xy, int n)
{
    s32 ymin = xy[1], ymax = ymin;
    int y = (ymin + 7) >> 4;
    if (y > 159) y = 159;
    if (ROW_FAR(y >> 1))
        return 0;
    for (int i = 1; i < n; i++) {
        s32 v = xy[2 * i + 1];
        if (v < ymin) ymin = v;
        if (v > ymax) ymax = v;
    }
    /* (the same rows' pairs, top down, by a pointer with the limit at hand: the loop by index was 16 Thumb
       instructions a pair) */
    s32 lim = tex_far;
    const s32 *g = gfar + (((ymin + 7) >> 4) >> 1), *end = gfar + ((((ymax + 7) >> 4) - 1) >> 1) + 1;
    while (g < end) {
        s32 v = *g++;
        if (!v || (s32)((u32)v << 16) >> 16 >= lim)
            return 0;
    }
    return 1;
}
#endif

void tex_floor(TexFloor *fl, s32 h)
{
    fl->tab = world.ctex;
    s32 k = camy <= h + 16 ? 1024 : divq(camy - h, camh, 16);   /* (not drawn from below) */
    if (k < 1024)
        k = 1024;
    fl->k = k;
    fl->kinv = divq(65536, k, 16);
}


/* n pairs of pixels of one colour, on this row and row2 bytes further */
static inline __attribute__((target("arm"))) void flat_pairs(u8 *d, int n, int color, int row2)
{
#if defined(PS1) && defined(SFNAT_GPU_FRAME)
    if (sf_gpu_rectspan(d,2*n,row2?2:1,color)) return;
#endif
    u16 c = color | color << 8;
    for (; n > 0; n--, d += 2) {
        *(u16 *)(d + row2) = c;
        *(u16 *)d = c;
    }
}

/* n pixel pairs of a floor from d, the ground under the first at X, Z (units * 256, already
   scaled for the floor's height), stepping dX, dZ a pair; ix, iz: 2^30 / |dX|, |dZ|.
   In texrun.s: it splits the span at the city cells' edges, a tile (or its averages, far off)
   for each piece; the pieces without a tile, and a span off the map, come through here. */
void tex_walk(u8 *d, int n, s32 X, s32 Z, s32 dX, s32 dZ, u32 ix, u32 iz, int row2, int color);

void fill_trap(u8 *row, int rows, s32 xl, s32 sl, s32 xr, s32 sr, u32 color4);
#ifdef SPD_AB
extern u32 spd_off;                 /* (render.c: an A/B build's bits that turn speedups off, to check them by) */
#endif
/* flat_pairs for the two functions below, which are ARM code in ROM (4 cycles an instruction, 25 a pair): a run of
   FLAT_FILL pairs or more goes to fill_trap in fast RAM instead. The same bytes: d is even, so it fills d .. d + 2n - 1
   on this row and, with row2 240, on the next, 32 bytes a turn. (A park's grass, a cell wide, cost 40 000 cycles a frame) */
#define FLAT_FILL 4
static inline __attribute__((target("arm"), always_inline)) void flat_run(u8 *d, int n, int color, int row2)
{
#if defined(__arm__) && !defined(PS1)
    if (n >= FLAT_FILL
#ifdef SPD_AB
        && !(spd_off & 2048)
#endif
        ) {
        fill_trap(d, row2 ? 2 : 1, 0, 0, n << 17, 0, color * 0x01010101u);
        return;
    }
#endif
    flat_pairs(d, n, color, row2);
}

__attribute__((target("arm"), noinline)) void tex_flat_pairs(u8 *d, int n, int color, int row2)
{
    flat_run(d, n, color, row2);
}

/* (a deck's polygon spills a pair or two past its cells: there it leaves what is drawn under it, not a
   neighbour's flat colour, water's blue in a line along a bridge) */
__attribute__((target("arm"), noinline)) void tex_flat_cell(u8 *d, int n, int i, int row2)
{
    if (tex_tab == world.ctex)
        flat_run(d, n, pb_pmap[COLOR(world.cell[i].mat, 2, 0)], row2);
}


#if defined(__arm__) && !defined(PS1)
/* tex_hspan_rolled by hand (tex_hspan_rolled_asm): the same pieces, the same values for tex_walk, but fl->k, tex_far,
   camx8 and camz8 read once a span, not once a piece, from slow RAM, and inv30 inlined, twice a piece (with its call
   and recip's, 80 cycles a time): a piece's own cycles about 130, not 380 (a rolled frame near the ground: 270 pieces).
   (In an A/B build this goes in hot, clip in ROM to make room: hot6 keeps tex_hspan_rolled there for spd_off's
   bit 27.) rt: rtab's address - 8192, from C (see tex_rows_asm). */
void tex_hspan_rolled_asm(u8 *row, int j, int p0, int n, const TexFloor *fl, int row2, int color, u32 rt);
#ifdef SPD_AB
#define HSPAN_SECTION ".iwram"
#else
#define HSPAN_SECTION ".iwram6"
#endif
__asm__(".section " HSPAN_SECTION ",\"ax\",%progbits\n"
"    .arm\n"
"    .balign 4\n"
"    .global tex_hspan_rolled_asm\n"
"    .type tex_hspan_rolled_asm, %function\n"
"    .macro  SF_HINV30 v, t, n\n"       /* v = inv30(v) (2^30 / |v|, |v| at least 16; recip's steps); t, n: scratch (rt: sp + 80) */
"    cmp     \\v, #0\n"
"    rsblt   \\v, \\v, #0\n"
"    cmp     \\v, #16\n"
"    movlt   \\v, #16\n"
"    mov     \\t, \\v\n"
"    mov     \\n, #0\n"
"    cmp     \\t, #0x10000\n"
"    movhs   \\t, \\t, lsr #16\n"
"    movhs   \\n, #16\n"
"    cmp     \\t, #0x100\n"
"    movhs   \\t, \\t, lsr #8\n"
"    addhs   \\n, \\n, #8\n"
"    cmp     \\t, #0x10\n"
"    movhs   \\t, \\t, lsr #4\n"
"    addhs   \\n, \\n, #4\n"
"    cmp     \\t, #4\n"
"    movhs   \\t, \\t, lsr #2\n"
"    addhs   \\n, \\n, #2\n"
"    cmp     \\t, #2\n"
"    addhs   \\n, \\n, #1\n"
"    subs    \\n, \\n, #11\n"
"    movge   \\t, \\v, lsr \\n\n"
"    rsblt   \\t, \\n, #0\n"
"    movlt   \\t, \\v, lsl \\t\n"
"    ldr     \\v, [sp, #80]\n"
"    ldr     \\v, [\\v, \\t, lsl #2]\n"
"    adds    \\n, \\n, #1\n"
"    movge   \\v, \\v, lsr \\n\n"
"    rsblt   \\n, \\n, #0\n"
"    movlt   \\v, \\v, lsl \\n\n"
"    .endm\n"
"tex_hspan_rolled_asm:\n"
"    push    {r4-r11, lr}\n"
"    sub     sp, sp, #32\n"             /* 0..20 dX dZ ix iz row2 colour (tex_walk only reads them), 24 camx8 camz8 */
"    mov     r4, r0\n"                  /* row */
"    mov     r5, r2\n"                  /* p0 */
"    movs    r6, r3\n"                  /* n */
"    ble     .Lh_done\n"
"    ldr     r0, [sp, #68]\n"
"    ldr     r8, [r0]\n"                /* fl->k */
"    ldr     r0, [sp, #72]\n"
"    str     r0, [sp, #16]\n"
"    ldr     r0, [sp, #76]\n"
"    str     r0, [sp, #20]\n"
"    ldr     r0, =camx8\n"
"    ldr     r0, [r0]\n"
"    str     r0, [sp, #24]\n"
"    ldr     r0, =camz8\n"
"    ldr     r0, [r0]\n"
"    str     r0, [sp, #28]\n"
"    ldr     r0, =tex_far\n"
"    ldr     r9, [r0]\n"
"    ldr     r0, =gt\n"
"    rsb     r1, r1, r1, lsl #3\n"
"    add     r7, r0, r1, lsl #1\n"      /* &sgx[j][0] (sgz: 1120 bytes on) */
".Lh_piece:\n"
"    mov     r0, #0xcc0\n"
"    orr     r0, r0, #0xd\n"
"    mul     r1, r5, r0\n"
"    mov     r11, r1, asr #16\n"        /* sg = p0 / 20 */
"    add     r0, r11, #1\n"
"    add     r0, r0, r0, lsl #2\n"
"    rsb     r10, r5, r0, lsl #2\n"
"    cmp     r10, r6\n"
"    movgt   r10, r6\n"                 /* m */
"    add     r12, r7, r11, lsl #1\n"
"    ldrsh   r0, [r12]\n"               /* xa */
"    ldrsh   r1, [r12, #2]\n"           /* xb */
"    cmn     r0, #0x8000\n"
"    cmnne   r1, #0x8000\n"
"    beq     .Lh_flat\n"                /* an end without ground (NOGROUND) */
"    add     r12, r12, #1120\n"
"    ldrsh   r2, [r12]\n"               /* za */
"    ldrsh   r3, [r12, #2]\n"           /* zb */
"    eor     r12, r0, r0, asr #31\n"
"    sub     r12, r12, r0, asr #31\n"
"    eor     lr, r1, r1, asr #31\n"
"    sub     lr, lr, r1, asr #31\n"
"    cmp     lr, r12\n"
"    movhi   r12, lr\n"
"    eor     lr, r2, r2, asr #31\n"
"    sub     lr, lr, r2, asr #31\n"
"    cmp     lr, r12\n"
"    movhi   r12, lr\n"
"    eor     lr, r3, r3, asr #31\n"
"    sub     lr, lr, r3, asr #31\n"
"    cmp     lr, r12\n"
"    movhi   r12, lr\n"                 /* far */
"    cmp     r12, #0\n"
"    beq     .Lh_flat\n"
"    mul     lr, r12, r8\n"
"    cmp     r9, lr, asr #16\n"
"    ble     .Lh_flat\n"                /* (far * k) >> 16 >= tex_far */
"    mov     r12, #0x6600\n"
"    orr     r12, r12, #0x67\n"         /* 26215 */
"    sub     r1, r1, r0\n"
"    mul     lr, r1, r12\n"
"    mov     r1, lr, asr #11\n"         /* dX */
"    sub     r3, r3, r2\n"
"    mul     lr, r3, r12\n"
"    mov     r3, lr, asr #11\n"         /* dZ */
"    add     r12, r11, r11, lsl #2\n"
"    sub     r11, r5, r12, lsl #2\n"    /* q = p0 - 20 sg */
"    mul     r12, r11, r1\n"
"    add     r12, r12, r0, lsl #8\n"
"    add     r0, r12, r1, asr #2\n"     /* X - camx8 */
"    mul     r12, r11, r3\n"
"    add     r12, r12, r2, lsl #8\n"
"    add     r2, r12, r3, asr #2\n"     /* Z - camz8 */
"    cmp     r8, #0x10000\n"
"    bne     .Lh_scale\n"
".Lh_walk:\n"
"    ldr     r12, [sp, #24]\n"
"    add     r11, r0, r12\n"            /* X */
"    ldr     r12, [sp, #28]\n"
"    add     lr, r2, r12\n"             /* Z */
"    str     r1, [sp]\n"
"    str     r3, [sp, #4]\n"
"    SF_HINV30 r1, r0, r2\n"
"    str     r1, [sp, #8]\n"
"    SF_HINV30 r3, r0, r2\n"
"    str     r3, [sp, #12]\n"
"    add     r0, r4, r5, lsl #1\n"
"    mov     r1, r10\n"
"    mov     r2, r11\n"
"    mov     r3, lr\n"
"    bl      tex_walk\n"
".Lh_next:\n"
"    add     r5, r5, r10\n"
"    subs    r6, r6, r10\n"
"    bgt     .Lh_piece\n"
".Lh_done:\n"
"    add     sp, sp, #32\n"
"    pop     {r4-r11, lr}\n"
"    bx      lr\n"
".Lh_flat:\n"                           /* flat_pairs */
"    add     r0, r4, r5, lsl #1\n"
"    ldr     r1, [sp, #16]\n"
"    ldr     r2, [sp, #20]\n"
"    orr     r2, r2, r2, lsl #8\n"
"    mov     r3, r10\n"
"1:  strh    r2, [r0, r1]\n"
"    strh    r2, [r0], #2\n"
"    subs    r3, r3, #1\n"
"    bgt     1b\n"
"    b       .Lh_next\n"
".Lh_scale:\n"                          /* a roof: toward the camera by k */
"    smull   r11, r12, r0, r8\n"
"    mov     r11, r11, lsr #16\n"
"    orr     r0, r11, r12, lsl #16\n"
"    smull   r11, r12, r2, r8\n"
"    mov     r11, r11, lsr #16\n"
"    orr     r2, r11, r12, lsl #16\n"
"    smull   r11, r12, r1, r8\n"
"    mov     r11, r11, lsr #16\n"
"    orr     r1, r11, r12, lsl #16\n"
"    smull   r11, r12, r3, r8\n"
"    mov     r11, r11, lsr #16\n"
"    orr     r3, r11, r12, lsl #16\n"
"    b       .Lh_walk\n"
"    .ltorg\n"
"    .size tex_hspan_rolled_asm, .-tex_hspan_rolled_asm\n"
"    .text\n");
#endif

/* tex_hspan with the camera rolled: piece by piece, 20 pairs each */
HOT6 static void tex_hspan_rolled(u8 *row, int j, int p0, int n, const TexFloor *fl, int row2, int color)
{
    while (n > 0) {
        int sg = (p0 * 3277) >> 16, m = 20 * (sg + 1) - p0;   /* p0 / 20 (exact to 8191): Thumb calls the BIOS for / */
        if (m > n) m = n;
        s32 xa = sgx[j][sg], xb = sgx[j][sg + 1], za = sgz[j][sg], zb = sgz[j][sg + 1];
        s32 far = 0;
        if (xa != NOGROUND && xb != NOGROUND) {
            s32 v[4] = {xa, xb, za, zb};
            for (int i = 0; i < 4; i++) {
                s32 a = v[i] < 0 ? -v[i] : v[i];
                if (a > far) far = a;
            }
        }
        if (!far || ((far * fl->k) >> 16) >= tex_far) {
            flat_pairs(row + 2 * p0, m, color, row2);
        } else {
            /* a pair: 256 / 20 of the piece's ends' difference (as 26215 / 2^11: no division,
               which costs a BIOS call; |xb - xa| < 2^16) */
            s32 dX = ((xb - xa) * 26215) >> 11, dZ = ((zb - za) * 26215) >> 11;
            int q = p0 - 20 * sg;
            s32 X = camx8 + (xa << 8) + q * dX + (dX >> 2), Z = camz8 + (za << 8) + q * dZ + (dZ >> 2);
            if (fl->k != 65536) {
                X = camx8 + (s32)(((s64)(X - camx8) * fl->k) >> 16);
                Z = camz8 + (s32)(((s64)(Z - camz8) * fl->k) >> 16);
                dX = (s32)(((s64)dX * fl->k) >> 16);
                dZ = (s32)(((s64)dZ * fl->k) >> 16);
            }
            tex_walk(row + 2 * p0, m, X, Z, dX, dZ, inv30(dX), inv30(dZ), row2, color);
        }
        p0 += m;
        n -= m;
    }
}

/* one textured span of a floor on row pair j's row (and the row below when row2 is 240), x0..x1
   (only the setup: tex_walk does the pixels) */
HOT6 void tex_hspan(u8 *row, int j, int x0, int x1, const TexFloor *fl, int row2, int color)
{
    int p0 = x0 >> 1, n = ((x1 + 1) >> 1) - p0;
    if (tex_bg) {
        /* the ground: not where walls will cover it (from an even pair, as tex_walk pairs up
           the pixels by their address, so the rest comes out the same) */
        int l = cov_l[j] & ~1, r = cov_r[j];
        if (p0 < l)
            n -= l - p0, p0 = l;
        if (p0 + n > r)
            n = r - p0;
    }
    if (n <= 0)
        return;
    tex_tab = fl->tab;
    if (rolled) {
#if defined(__arm__) && !defined(PS1)
#ifdef SPD_AB
        if (!(spd_off & 1u << 27))
#endif
        {
            tex_hspan_rolled_asm(row, j, p0, n, fl, row2, color, (u32)&rtab[0] - 8192);
            return;
        }
#endif
        tex_hspan_rolled(row, j, p0, n, fl, row2, color);
        return;
    }
    s32 dX = 2 * gdx[j], dZ = 2 * gdz[j];
    s32 X = gx[j] + 2 * p0 * gdx[j] + (gdx[j] >> 1), Z = gz[j] + 2 * p0 * gdz[j] + (gdz[j] >> 1);
    u32 ix = gix[j], iz = giz[j];
    if (fl->k != 65536) {
        X = camx8 + (s32)(((s64)(X - camx8) * fl->k) >> 16);
        Z = camz8 + (s32)(((s64)(Z - camz8) * fl->k) >> 16);
        dX = (s32)(((s64)dX * fl->k) >> 16);
        dZ = (s32)(((s64)dZ * fl->k) >> 16);
        ix = (u32)(((u64)ix * (u32)fl->kinv) >> 16);
        iz = (u32)(((u64)iz * (u32)fl->kinv) >> 16);
    }
    tex_walk(row + 2 * p0, n, X, Z, dX, dZ, ix, iz, row2, color);
}

void fill_trap(u8 *row, int rows, s32 xl, s32 sl, s32 xr, s32 sr, u32 color4);

/* rows y.. of a floor polygon between the 16.16 edges xl and xr; *done: the last row a
   texel pair already covered (start the polygon with -1) */
HOT3 void tex_rows(u8 *back, int y, int rows, s32 xl, s32 sl, s32 xr, s32 sr, int type, const void *info,
              int color, int *done)
{
    static const TexFloor ground = {65536, 65536};
    const TexFloor *fl = type == PT_FLOOR ? (const TexFloor *)info : &ground;
    while (rows > 0) {
        s32 far = gfar[y >> 1];
        if (!far || ((far * fl->k) >> 16) >= tex_far) {
            /* too far for tiles: flat, these rows and the next ones as far */
            int n = 1;
            while (n < rows && (!gfar[(y + n) >> 1] || ((gfar[(y + n) >> 1] * fl->k) >> 16) >= tex_far))
                n++;
            fill_trap(back + y * 240, n, xl, sl, xr, sr, color * 0x01010101u);
            y += n, rows -= n, xl += n * sl, xr += n * sr;
            continue;
        }
        if (type != PT_GROUND && y != *done) {   /* (PT_GROUND: the ground under it has its tiles) */
            int x0 = (xl + 0x7fff) >> 16, x1 = (xr + 0x7fff) >> 16;
            if (x0 < 0) x0 = 0;
            if (x1 > 240) x1 = 240;
            /* a pair of rows from an even row; a polygon's first row may be odd: on its own */
            tex_hspan(back + y * 240, y >> 1, x0, x1, fl, y & 1 ? 0 : 240, color);
            *done = y | 1;                      /* (an odd row was on its own: on to the next) */
        }
        y++, rows--, xl += sl, xr += sr;
    }
}

void tex_wall_setup(TexWall *t, V3 o, V3 s, V3 d)
{
    /* plane point o + a * s + b * d (texels: s, d are 32 units long, 1.14 here) */
    if (o.x > 30000) o.x = 30000;
    if (o.x < -30000) o.x = -30000;
    if (o.y > 30000) o.y = 30000;
    if (o.y < -30000) o.y = -30000;
    if (o.z > 30000) o.z = 30000;
    if (o.z < -30000) o.z = -30000;
    V3 n = v3((s.y * d.z - s.z * d.y) >> 12, (s.z * d.x - s.x * d.z) >> 12, (s.x * d.y - s.y * d.x) >> 12);
    V3 a = v3((d.y * o.z - d.z * o.y) >> 12, (d.z * o.x - d.x * o.z) >> 12, (d.x * o.y - d.y * o.x) >> 12);
    V3 b = v3((o.y * s.z - o.z * s.y) >> 12, (o.z * s.x - o.x * s.z) >> 12, (o.x * s.y - o.y * s.x) >> 12);
    t->w[0] = n.z * FOCAL - 120 * n.x + 80 * n.y, t->w[1] = n.x, t->w[2] = -n.y;
    t->a[0] = a.z * FOCAL - 120 * a.x + 80 * a.y, t->a[1] = a.x, t->a[2] = -a.y;
    t->b[0] = b.z * FOCAL - 120 * b.x + 80 * b.y, t->b[1] = b.x, t->b[2] = -b.y;
    /* w is n . (the ray through the pixel), so a column's depth is FOCAL * (n . o) / w: past
       tex_wall_far where |w| < FOCAL * |n . o| / tex_wall_far (each column switches on its
       own, at one distance, rather than a whole wall at once) */
    s64 no = (s64)n.x * o.x + (s64)n.y * o.y + (s64)n.z * o.z;
    if (no < 0) no = -no;
    static s32 far_was, far_k;
    if (far_was != tex_wall_far)
        far_was = tex_wall_far, far_k = FOCAL * 65536 / (tex_wall_far > 0 ? tex_wall_far : 1);   /* (a division: only when it changes; never by 0) */
    t->wlim = (s32)((no * far_k) >> 16);
    t->skip[0] = t->skip[1] = t->skip[2] = t->skip[3] = 0;
}

/* 2^25 * a / w with 1 / w as r / 2^(31 + e) from recip() */
#define DIVR(a, r, e) ({ s64 p_ = (s64)(a) * (s32)(r); int k_ = 6 + (e); \
    k_ >= 0 ? SHR64(p_, k_) : (s32)p_ << -k_; })

/* a wall polygon's slanted edges (screen 28.4); returns how many, and the columns it spans */
HOT static int wall_edges(const s16 *xy, int n, s32 *ex0, s32 *ey0, s32 *ex1, s32 *esl, s32 *xmin, s32 *xmax)
{
    int ne = 0;
    for (int i = 0; i < n; i++) {
        int j = i + 1 == n ? 0 : i + 1;
        s32 xa = xy[2 * i], ya = xy[2 * i + 1], xb = xy[2 * j], yb = xy[2 * j + 1];
        if (xa < *xmin) *xmin = xa;
        if (xa > *xmax) *xmax = xa;
        if (xa > xb) {
            s32 s = xa; xa = xb; xb = s;
            s = ya; ya = yb; yb = s;
        }
        s32 dx = xb - xa, dy = yb - ya;
        if (dx <= 0 || (dy < 0 ? -dy : dy) >= dx * 1024)
            continue;                       /* (upright: the edges beside it end at its ends) */
        ex0[ne] = xa, ey0[ne] = ya, ex1[ne] = xb;
        esl[ne] = divq(dy, dx, 16);
        ne++;
    }
    return ne;
}

/* the rows of the wall's column x (even): r0 .. the returned row - 1 */
static inline __attribute__((target("arm"), always_inline)) int wall_rows(int x, int ne, const s32 *ex0, const s32 *ey0, const s32 *ex1, const s32 *esl,
                            s32 xmin, s32 xmax, int *r0)
{
    s32 X = (x << 4) + 16, ylo = 1 << 30, yhi = -(1 << 30);
    if (X < xmin) X = xmin;
    if (X > xmax) X = xmax;
    for (int e = 0; e < ne; e++) {
        if (X < ex0[e] || X > ex1[e])
            continue;
        s32 yy = ey0[e] + (s32)(((s64)(X - ex0[e]) * esl[e]) >> 16);
        if (yy < ylo) ylo = yy;
        if (yy > yhi) yhi = yy;
    }
    int a = (ylo + 7) >> 4, b = (yhi + 7) >> 4;
    *r0 = a < 0 ? 0 : a;
    return b > 160 ? 160 : b;
}

/* ---- walls hidden behind nearer walls ----
   A wall is drawn in columns two pixels wide, each filled from its top row to its bottom row,
   and walls are drawn far to near. Going through them nearest first, cov_top/cov_bot hold for
   each column a run of rows that the walls drawn after this one will paint over: a column of
   this wall inside that run is left out. The ground is drawn before all of them: the rows of a
   pair covered from the screen's left edge to column cov_l, and from cov_r to its right edge,
   are left out of it. */

HOT11 __attribute__((minsize)) void tex_cover_clear(void)
{
#pragma clang loop unroll(disable)
    for (int i = 0; i < 60; i++)
        cov[i] = 0;
}

HOT5 void tex_occlude(const s16 *xy, int n, TexWall *t)
{
    s32 ex0[MAXV], ey0[MAXV], ex1[MAXV], esl[MAXV], xmin = 1 << 30, xmax = -(1 << 30);
    int ne = wall_edges(xy, n, ex0, ey0, ex1, esl, &xmin, &xmax);
    int x = ((xmin + 7) >> 4) & ~1, xe = ((xmax + 7) >> 4) + 1;
    if (x < 0) x = 0;
    if (xe > 240) xe = 240;
    s32 ylo = xy[1], yhi = xy[1];               /* (no column of it reaches past these rows) */
    for (int i = 1; i < n; i++) {
        if (xy[2 * i + 1] < ylo) ylo = xy[2 * i + 1];
        if (xy[2 * i + 1] > yhi) yhi = xy[2 * i + 1];
    }
    ylo = (ylo + 7) >> 4, yhi = (yhi + 7) >> 4;
    for (; x < xe; x += 2) {
        int c = x >> 1, top = cov_top[c], bot = cov_bot[c];
        if (ylo >= top && yhi <= bot) {
            t->skip[c >> 5] |= 1u << (c & 31);
            continue;
        }
        int r0, r1 = wall_rows(x, ne, ex0, ey0, ex1, esl, xmin, xmax, &r0);
        if (r1 <= r0)
            continue;
        if (r0 >= top && r1 <= bot) {
            t->skip[c >> 5] |= 1u << (c & 31);
            continue;
        }
        if (r0 <= bot && r1 >= top) {       /* overlapping or touching: one run */
            if (r0 < top) top = r0;
            if (r1 > bot) bot = r1;
        } else if (r1 - r0 > bot - top) {   /* apart: keep the longer */
            top = r0, bot = r1;
        } else
            continue;
        cov_top[c] = top, cov_bot[c] = bot;
    }
}

/* each row pair's run of columns covered from the left edge (to cov_l), and from the right
   edge (from cov_r). Going along the columns from an edge, the row pairs that all of them so far
   cover are one run (lo..hi - 1) that only shrinks: a pair leaving it at a column is covered up
   to that column. */
HOT9 __attribute__((minsize)) static void cover_from(u8 *out, int c, int dc, int all)
{
    int lo = 0, hi = 80;
    for (; (unsigned)c < 120 && lo < hi; c += dc) {
        int a = (cov_top[c] + 1) >> 1, b = cov_bot[c] >> 1, v = dc > 0 ? c : c + 1;
        while (lo < hi && lo < a)
            out[lo++] = v;
        while (hi > lo && hi > b)
            out[--hi] = v;
    }
    while (lo < hi)
        out[lo++] = all;
}

HOT11 __attribute__((minsize)) void tex_cover_done(void)
{
    cover_from(cov_l, 0, 1, 120);
    cover_from(cov_r, 119, -1, 0);
}

/* how many rows a column's pieces are, so that none puts the texture out by more than a pixel:
   a straight run is out by about (the texture's run down the column, ds or dt, in texels) times (the
   share w changes by, dw / w0) over 4, in texels of 2 pixels; half the rows is a fourth of it */
__attribute__((noinline)) static int wall_split(int rows, s32 ds, s32 dt, s32 w0, s32 dw)
{
    if (ds < 0) ds = -ds;
    if (dt < 0) dt = -dt;
    s64 err = (s64)(ds > dt ? ds : dt) * (dw < 0 ? -dw : dw), lim = (s64)w0 << 17;
    int j = 0;
    while (j < 3 && err > lim)
        j++, lim <<= 2;
    return (rows + (1 << j) - 1) >> j;
}
#if defined(__arm__) && !defined(PS1)
/* (The GBA game asks through wall_split_hot: the same lines as ARM code in fast RAM beside tex_wall, whose every
   tall column near by asks. As Thumb code in ROM, reached through a veneer and multiplying through another, the
   function above took 180 cycles a call, 10 000 a frame. It stays as it is for the other builds, and where it is:
   ps1/merged/sfwall.py lifts the source from its first line to the next heading for the PS1's own wall code) */
HOT3 static int wall_split_hot(int rows, s32 ds, s32 dt, s32 w0, s32 dw)
{
    if (ds < 0) ds = -ds;
    if (dt < 0) dt = -dt;
    s64 err = (s64)(ds > dt ? ds : dt) * (dw < 0 ? -dw : dw), lim = (s64)w0 << 17;
    int j = 0;
    while (j < 3 && err > lim)
        j++, lim <<= 2;
    return (rows + (1 << j) - 1) >> j;
}
#ifdef SPD_AB
#define wall_split(r, s, t, w, d) (spd_off & 16384 ? wall_split(r, s, t, w, d) : wall_split_hot(r, s, t, w, d))
#else
#define wall_split wall_split_hot
#endif
#endif

#if defined(PS1) && defined(SFNAT_GPU_FRAME) && !defined(SFNAT_PROJECTIVE_WALL)
/* Test an eight-column block against the original column coverage and
 * projective texture mapping. Do not cross occlusion, tile or far
 * boundaries. A conservative min/max denominator bound limits affine
 * UV error to half a texel. Otherwise the original column path runs. */
static __attribute__((noinline)) int wall_group(const TexWall*t,int x,int ne,const s32*ex0,const s32*ey0,const s32*ex1,const s32*esl,s32 xmin,s32 xmax){
    const int width=16;
    s32 uv[8],wlo=0x7fffffff,whi=0,slo=0x7fffffff,shi=-0x7fffffff,tlo=0x7fffffff,thi=-0x7fffffff;
    s16 pts[8]; int a[2],b[2],slot=-1,sign=0;
    if (x+width>240 || x+width>(xmax>>4)) return 0;
    for (int i=0;i<2;i++) {int xx=x+i*(width-2);b[i]=wall_rows(xx,ne,ex0,ey0,ex1,esl,xmin,xmax,&a[i]);if(b[i]<=a[i])return 0;}
    /* The painter-order masks may exclude entire columns. Exact column
     * coverage or at most one pixel of edge rounding is required. */
    for(int j=0;j<width/2;j++){
        int xx=x+2*j,aa,bb;if(t->skip[xx>>6]&(1u<<((xx>>1)&31)))return 0;
        bb=wall_rows(xx,ne,ex0,ey0,ex1,esl,xmin,xmax,&aa);
        int ea=(a[0]*(7-j)+a[1]*j+3)/7,eb=(b[0]*(7-j)+b[1]*j+3)/7;
        if(bb<=aa||aa<ea-1||aa>ea+1||bb<eb-1||bb>eb+1)return 0;
    }
    for(int k=0;k<4;k++){
        int i=k&1,j=k>>1,xx=x+1+i*(width-2),yy=j?b[i]-1:a[i],e;
        s32 w=t->w[0]+xx*t->w[1]+yy*t->w[2],A=t->a[0]+xx*t->a[1]+yy*t->a[2],B=t->b[0]+xx*t->b[1]+yy*t->b[2];
        int neg=w<0;if(!k)sign=neg;else if(neg!=sign)return 0;if(neg)w=-w,A=-A,B=-B;
        if(!w||w<t->wlim)return 0;
        u32 r=recip(w|1,&e);s32 ss=DIVR(A,r,e),tt=DIVR(B,r,e);int id=ss>>21;if(id<0)id=0;if(id>3)id=3;
        if(!k)slot=id;else if(id!=slot)return 0;
        if(w<wlo)wlo=w;if(w>whi)whi=w;
        if(ss<slo)slo=ss;if(ss>shi)shi=ss;if(tt<tlo)tlo=tt;if(tt>thi)thi=tt;
        uv[2*k]=ss;uv[2*k+1]=tt;
        pts[2*k]=x+i*width;pts[2*k+1]=j?b[i]:a[i];
    }
    if(!t->tile[slot])return 0;
    s32 ds=shi-slo,dt=thi-tlo,d=ds>dt?ds:dt;
    if(d<0||d>32*65536||((s64)d*(whi-wlo))>((s64)wlo<<15))return 0;
    return sf_gpu_wallquad(pts,uv,t->tile[slot],t->lut);
}
#endif

/* a wall polygon (screen 28.4) in columns two pixels wide */
#if defined(PS1) && defined(SFNAT_FASTWALL)
extern int sf_fast_wall(u8 *back, const s16 *xy, int n, const TexWall *t, int color);
#endif
#if defined(__arm__) && !defined(PS1)
/* The wall's record lies with its polygon in the pool, in slow RAM, and the column loop reads some fifteen of its
   words for every column, five cycles dearer each than from fast RAM: tex_wall works from a copy on its stack
   (19 words, about 270 cycles a wall). */
typedef u32 __attribute__((may_alias)) u32a;
/* (the copy is a function of its own: in an A/B build out of tex_wall's region, which has no room for it there; in hot
   otherwise, hot6 holding tex_hspan_rolled_asm) */
#ifdef SPD_AB
HOT6 static const TexWall *wall_copy(TexWall *d, const TexWall *s)
#else
HOT static const TexWall *wall_copy(TexWall *d, const TexWall *s)
#endif
{
#ifdef SPD_AB
    if (spd_off & (1u << 22))
        return s;
#endif
#pragma clang loop unroll(disable)
    for (int i = 0; i < (int)(sizeof(TexWall) / 4); i++)
        ((u32a *)d)[i] = ((const u32a *)s)[i];
    return d;
}

/* A piece of a column with tiles, its rows in one call: the pairs (tex_vrun's run, row2 240) and an odd last row (its
   second call, row2 0), two texels a turn. The same texels to the same pixels (the odd row's once, not twice to one
   place), 2 cycles a texel less and no second call (a wall seen banking: 5 600 texels a frame in 450 calls, 160 of
   them a lone row). n rows; lut, if not 0, darkens them. (Release: in hot4, rows_new being in ROM; A/B build: in hot6b,
   its loop without a lut in hot4, and spd_off2's bit 1 turns it off) */
void tex_vcol(u8 *dst, int n, u32 uv, u32 duv, const u8 *tile, const u8 *lut);
#ifdef SPD_AB
extern u32 spd_off2;
#define VCOL_SECTION ".iwram6b"
#define VCOL_SECTION2 ".iwram4"
#else
#define VCOL_SECTION ".iwram4"
#define VCOL_SECTION2 ".iwram4"
#endif
__asm__(".section " VCOL_SECTION ",\"ax\",%progbits\n"
"    .arm\n"
"    .balign 4\n"
"    .global tex_vcol\n"
"    .type tex_vcol, %function\n"
"tex_vcol:\n"
"    push    {r4-r9, lr}\n"
"    ldr     r4, [sp, #28]\n"               /* tile */
"    ldr     r7, [sp, #32]\n"               /* lut */
"    mov     r5, #0x3e0\n"
"    mov     r9, #480\n"
"    subs    r1, r1, #4\n"                  /* four rows (two texels) a turn */
"    blt     .Lvc_tail\n"
"    cmp     r7, #0\n"
"    beq     .Lvc_plain\n"
".Lvc_lut:\n"
"    and     r6, r5, r2, lsr #6\n"
"    orr     r6, r6, r2, lsr #27\n"
"    ldrb    r6, [r4, r6]\n"
"    add     r2, r2, r3\n"
"    and     r8, r5, r2, lsr #6\n"
"    orr     r8, r8, r2, lsr #27\n"
"    ldrb    r8, [r4, r8]\n"
"    add     r2, r2, r3\n"
"    ldrb    r6, [r7, r6]\n"
"    ldrb    r8, [r7, r8]\n"
"    orr     r6, r6, r6, lsl #8\n"
"    orr     r8, r8, r8, lsl #8\n"
"    strh    r6, [r0, #240]\n"
"    strh    r6, [r0], r9\n"
"    strh    r8, [r0, #240]\n"
"    strh    r8, [r0], r9\n"
"    subs    r1, r1, #4\n"
"    bge     .Lvc_lut\n"
".Lvc_tail:\n"
"    adds    r1, r1, #4\n"                  /* 0 to 3 rows left */
"    beq     .Lvc_done\n"
"1:  and     r6, r5, r2, lsr #6\n"
"    orr     r6, r6, r2, lsr #27\n"
"    ldrb    r6, [r4, r6]\n"
"    add     r2, r2, r3\n"
"    cmp     r7, #0\n"
"    ldrbne  r6, [r7, r6]\n"
"    orr     r6, r6, r6, lsl #8\n"
"    cmp     r1, #1\n"
"    strhne  r6, [r0, #240]\n"              /* (the texel's second row, if it has one) */
"    strh    r6, [r0], r9\n"
"    subs    r1, r1, #2\n"
"    bgt     1b\n"
".Lvc_done:\n"
"    pop     {r4-r9, lr}\n"
"    bx      lr\n"
"    .size tex_vcol, .-tex_vcol\n"
"    .section " VCOL_SECTION2 ",\"ax\",%progbits\n"
"    .arm\n"
"    .balign 4\n"
".Lvc_plain:\n"                             /* (no lut) */
"    and     r6, r5, r2, lsr #6\n"
"    orr     r6, r6, r2, lsr #27\n"
"    ldrb    r6, [r4, r6]\n"
"    add     r2, r2, r3\n"
"    and     r8, r5, r2, lsr #6\n"
"    orr     r8, r8, r2, lsr #27\n"
"    ldrb    r8, [r4, r8]\n"
"    add     r2, r2, r3\n"
"    orr     r6, r6, r6, lsl #8\n"
"    orr     r8, r8, r8, lsl #8\n"
"    strh    r6, [r0, #240]\n"
"    strh    r6, [r0], r9\n"
"    strh    r8, [r0, #240]\n"
"    strh    r8, [r0], r9\n"
"    subs    r1, r1, #4\n"
"    bge     .Lvc_plain\n"
"    b       .Lvc_tail\n"
"    .text\n");
#endif
HOT void tex_wall(u8 *back, const s16 *xy, int n, const TexWall *t, int color)
{
#if defined(__arm__) && !defined(PS1)
    TexWall tw;
    t = wall_copy(&tw, t);
#endif
#if defined(PS1) && defined(SFNAT_PROJECTIVE_WALL)
    if(sf_gpu_projective_wall(xy,n,t,color)) return;
#endif
#if defined(PS1) && defined(SFNAT_FASTWALL)
    if (sf_fast_wall(back, xy, n, t, color)) return;
#endif
    s32 ex0[MAXV], ey0[MAXV], ex1[MAXV], esl[MAXV], xmin = 1 << 30, xmax = -(1 << 30);
    int ne = wall_edges(xy, n, ex0, ey0, ex1, esl, &xmin, &xmax);
    int x = ((xmin + 7) >> 4) & ~1, xe = ((xmax + 7) >> 4) + 1;
    if (x < 0) x = 0;
    if (xe > 240) xe = 240;
    for (; x < xe; x += 2) {
#if defined(PS1) && defined(SFNAT_GPU_FRAME) && !defined(SFNAT_PROJECTIVE_WALL)
        if(x+16<=xe && wall_group(t,x,ne,ex0,ey0,ex1,esl,xmin,xmax)){x+=14;continue;}
#endif
        if (t->skip[x >> 6] & 1u << ((x >> 1) & 31))
            continue;                       /* (a nearer wall paints over it) */
        int r0, r1 = wall_rows(x, ne, ex0, ey0, ex1, esl, xmin, xmax, &r0);
        int rows = r1 - r0;
        if (rows <= 0)
            continue;
        /* the texture at the top and bottom of the column (one division each) */
        int xc = x + 1, rb = r1 - 1, e;
        s32 wc = t->w[0] + xc * t->w[1], ac = t->a[0] + xc * t->a[1], bc = t->b[0] + xc * t->b[1];
        s32 wm = wc + ((r0 + r1) >> 1) * t->w[2];
        if ((wm < 0 ? -wm : wm) < t->wlim)
            goto flat;                       /* too far for its tiles */
        s32 w = wc + r0 * t->w[2], A = ac + r0 * t->a[2], B = bc + r0 * t->b[2];
        if (w < 0) w = -w, A = -A, B = -B;
        u32 r = recip(w | 1, &e);
        s32 s0 = DIVR(A, r, e), t0 = DIVR(B, r, e), s1 = s0, t1 = t0;
        if (rb > r0) {
            w = wc + rb * t->w[2], A = ac + rb * t->a[2], B = bc + rb * t->b[2];
            if (w < 0) w = -w, A = -A, B = -B;
            r = recip(w | 1, &e);
            s1 = DIVR(A, r, e), t1 = DIVR(B, r, e);
        }
        int slot = ((s0 >> 1) + (s1 >> 1)) >> 21;     /* a tile for every 32 texels */
        if (slot < 0) slot = 0;
        if (slot > 3) slot = 3;
        const u8 *tile = t->tile[slot];
        if (!tile) {
        flat:;
            u16 c = color | color << 8;
            u8 *f = back + r0 * 240 + x;
#if defined(PS1) && defined(SFNAT_GPU_FRAME)
            if (sf_gpu_rectspan(f,2,rows,color)) continue;
#endif
#if defined(__arm__) && !defined(PS1)
            /* (four rows a turn, each store stepping on: 3 cycles a row, not 8; a wall far off is mostly flat columns,
               5 000 rows a frame flying low) */
#ifdef SPD_AB
            if (!(spd_off & 0x40000))
#endif
            {
                __asm__ volatile("subs %1, %1, #4\n\tblt 2f\n"
                                 "1:\tstrh %2, [%0], #240\n\tstrh %2, [%0], #240\n\tstrh %2, [%0], #240\n\t"
                                 "strh %2, [%0], #240\n\tsubs %1, %1, #4\n\tbge 1b\n"
                                 "2:\tadds %1, %1, #4\n\tbeq 4f\n"
                                 "3:\tstrh %2, [%0], #240\n\tsubs %1, %1, #1\n\tbne 3b\n"
                                 "4:" : "+r"(f), "+r"(rows) : "r"(c) : "memory", "cc");
                continue;
            }
#endif
            for (int k = 0; k < rows; k++, f += 240)
                *(u16 *)f = c;
            continue;
        }
        u8 *d = back + r0 * 240 + x;
        /* per pair of rows, stepped linearly; where that would put the texture out by more than a
           pixel (a tall wall close by, looked at from above or below, or with the camera rolled: the
           texture's run down the column times the share its depth changes by, over 2 texels) in 2,
           4 or 8 pieces, each with its own exact ends, so the texture keeps its perspective (half
           the rows is a fourth of the error) */
        s32 w0 = wc + r0 * t->w[2], w1 = wc + rb * t->w[2], dw = w1 - w0;
        if (w0 < 0) w0 = -w0;
        int split = rows > 16 && dw ? wall_split(rows, s1 - s0, t1 - t0, w0, dw) : rows;
        int ra = r0;
        while (ra < r1) {
            int L = r1 - ra;
            s32 ds = 0, dt = 0, sb = s1, tb = t1;
            int span = L - 1;                /* (rows from the top to the exact end) */
            if (L > split) {
                L = span = split;
                int R = ra + L;
                w = wc + R * t->w[2], A = ac + R * t->a[2], B = bc + R * t->b[2];
                if (w < 0) w = -w, A = -A, B = -B;
                r = recip(w | 1, &e);
                sb = DIVR(A, r, e), tb = DIVR(B, r, e);
            }
            if (span > 1) {
                u32 inv = erecip[span];      /* 2^24 / span, the step per row ... */
                ds = (s32)(((s64)(sb - s0) * inv) >> 23);   /* ... doubled */
                dt = (s32)(((s64)(tb - t0) * inv) >> 23);
            }
            u32 uv = PACK(s0, t0), duv = PSTEP(ds, dt);
            int left = L, tall = dt < 0x5555 && dt > -0x5555 && L >= 4;
            u8 *dd = d;
            if (tall) {
                tex_vrun4(dd, L >> 2, uv, duv << 1, tile, t->lut);
                dd += 960 * (L >> 2), uv += (duv << 1) * (L >> 2), left = L & 3;
            }
#if defined(__arm__) && !defined(PS1)
#ifdef SPD_AB
            if (!(spd_off2 & 1))
#endif
            {
                if (left)
                    tex_vcol(dd, left, uv, duv, tile, t->lut);
                left = 0;
            }
#endif
            if (left >> 1) {
                tex_vrun(dd, left >> 1, uv, duv, tile, t->lut, 240);
                dd += 480 * (left >> 1), uv += duv * (left >> 1);
            }
            if (left & 1)
                tex_vrun(dd, 1, uv, duv, tile, t->lut, 0);
            d += 240 * L;
            ra += L;
            s0 = sb, t0 = tb;
        }
    }
}

#endif
/* (MERGE's block ends right after tex_wall as it did: ps1/merged/sfwall.py copies tex_wall up to that #endif) */
#if defined(MERGE) && defined(LOOK_FAR)
/* The far ground (round 3). Past the tiles' reach the ground was the island polygon's one flat colour, with lots and
   far patches as flat rectangles on it: from the air the streets and blocks were gone. Now each 2 x 2 pixel block of
   the ground there takes its city cell's colour from the far map (tools/mkfarmap.py: per map four levels of cells,
   1024, 2048, 4096 and 8192 units, as Payback's palette indices; by night the same indices, which the night palette
   darkens as it darkens the tiles). It is drawn over the background (merge.c, after r_flush_bg: where tex_rows drew
   those rows flat) and under all that stands on the ground. The blocks go in rows parallel to the horizon: along such
   a row the ground is everywhere as far ahead, so its point moves on in equal steps, with one division a row, banked
   too. A row takes the finest level whose cells are no smaller than its step from the next row and from block to
   block, so no cell is skipped (none shimmers as the camera moves); a row that steps further than level 3's cells
   keeps the island's colour. Along a row the walk goes from cell edge to cell edge (as tex_walk does over the tiles),
   a run of blocks of one colour at a time; banked, the row steps a block row up or down every so many blocks. */
#include "stage2.h"                         /* (s2f: on foot, in a car or in flight, tex_far_able) */
extern const u8 far_map[][21760];
u8 far_on;                                  /* 1: this frame has it (world_draw); 2: the last picture had it */
static const u16 far_lv[4] = {0, 16384, 20480, 21504};

/* is block row j (a pair of screen rows), piece p (20 pairs), drawn with tiles? (tex_rows' and tex_hspan_rolled's
   tests, for the ground) */
static int far_tiled(int j, int p)
{
    const s32 g = gfar[j], t = tex_far;
    if ((u32)(g - 1) >= (u32)(t - 1))
        return 0;                           /* (g is 0, or t or more) */
    if (!rolled)
        return 1;
    const s16 *x = &sgx[j][p], *z = &sgz[j][p];
    s32 a = x[0], b = x[1];
    if (a == NOGROUND || b == NOGROUND)
        return 0;
    a = a < 0 ? -a : a;
    b = b < 0 ? -b : b;
    if (b > a) a = b;
    b = z[0];
    b = b < 0 ? -b : b;
    if (b > a) a = b;
    b = z[1];
    b = b < 0 ? -b : b;
    if (b > a) a = b;
    return (u32)(a - 1) < (u32)(t - 1);
}

/* On foot (swimming too) and in a car only: in the Arwing or Payback's helicopter the ground stays as it was (s2f:
   merge.c's s2_gather has filled it for this frame), so flight pays nothing for it and nothing changes as it banks.
   And not looking steeply down, or banked so far that the rows would run more down the screen than across. On in
   the last picture, it stays on up to the limits; off, it comes on only well inside them, so a camera that hangs about
   a limit cannot switch it on and off picture by picture */
int tex_far_able(void)
{
    if (s2f.mode == FLY || (s2f.mode == FOOT && s2f.veh))
        return 0;                           /* (on foot, s2f.veh is set only in a vehicle that is not a car) */
    s32 uy = cam.m.u.y, ry = cam.m.r.y < 0 ? -cam.m.r.y : cam.m.r.y;
    if (far_on & 2)
        return cam.pos.y >= 16 && cam.pos.y <= TEX_TOP && uy >= 4096 && ry <= 2 * uy;
    return cam.pos.y >= 32 && cam.pos.y <= TEX_TOP - 500 && uy >= 4608 && 8 * ry <= 15 * uy;
}

/* (x t) >> 16 for |x| < 2^25 and t < 2^21, by halves (Thumb, in ROM, has no long multiply) */
static inline __attribute__((always_inline)) s32 far_m16(s32 x, u32 t)
{
    return (x >> 16) * (s32)t + (s32)((((u32)x & 0xffff) * (t >> 5)) >> 11);
}

/* the frame's values the rows are worked out from (far_setup's: offsets are the assembly's) */
typedef struct {
    s32 N, Ax, Az;                          /*  0,  4,  8: the row's depth, its rays (see tex_far_ground) */
    s32 dN, dAx, dAz;                       /* 12, 16, 20: their step to the row above */
    s32 nmin;                               /* 24: (a row further ahead than 2^18 units is past the map) */
    u32 camh;                               /* 28: the camera's height (< 2^14) */
    s32 camx8, camz8;                       /* 32, 36: and where it is (units * 256) */
    s32 Dx4, Dz4;                           /* 40, 44: the rays' step a column, times 4 */
    u32 rx, rz;                             /* 48, 52: 1 / (|Dx4| camh) = rx / 2^(31 + qx) (0: no step) */
    s32 qx, qz;                             /* 56, 60 */
    s32 x0, z0, x1, z1;                     /* 64 .. 76: the ground under columns 0 and 119 of the row below */
    const u8 *lvm[4];                       /* 80 .. 92: the map's levels */
} FarRow;

/* columns (16.16, 2^23 at most) to the next cell, dist (< 2^sh) away, at ex columns a cell (2^30: never) */
static inline __attribute__((always_inline)) s32 far_cols(u32 dist, s32 ex, int sh)
{
    if (ex >= 1 << 30)
        return 1 << 23;
    s32 c = far_m16(ex, dist >> (sh - 16));
    return c < 1 << 23 ? c : 1 << 23;
}

/* a row (far_setup), and the walk along part of it (far_walk_e: by runs, the stairs as they come; far_walk_t: by
   runs, each block where the column table puts it; far_walk_p: block by block, the stairs by a phase, for the
   steepest rows). Offsets up to 104 are the assembly's */
typedef struct {
    u8 *d;                                  /*  0: (e, p) the first block (its top row) */
    u8 *base;                               /*  4: (e) column 0 of its row (as the stairs move it) | (t) the top row
                                                   that the column table's offsets are from */
    s32 end;                                /*  8: (e) the end column */
    s32 nx, nz;                             /* 12, 16: the columns where the next cell in x, in z begins (16.16 + 0xffff) */
    const u8 *mp;                           /* 20: the first block's cell in the far map */
    s32 ex, ez;                             /* 24, 28: (the row's) columns a cell, 2^23 at most */
    s32 dx, dz;                             /* 32, 36: (the row's) the map's step to the next cell in x, in z */
    u32 sa;                                 /* 40: (e) the next stair's column, in the list (255: none) | (p) the
                                                   stairs' phase: its carry a column on is a stair */
    s32 dd;                                 /* 44: a stair: +-480 */
    u32 fs;                                 /* 48: (p) the phase's step a column */
    s32 ds;                                 /* 52: (p) the step a column: 2 and the whole stairs */
    s32 ce, c0;                             /* 56, 60: the end column, the first */
    const u16 *T;                           /* 64: (t) per column, its block's offset from base */
    s32 o480;                               /* 68: (t) base - the row's column 0 (at its own off: 480 off's least) */
    s32 X, Z, dX, dZ;                       /* 72 .. 84: the row's ground under column 0 (units * 256), its step a column */
    s32 sh;                                 /* 88: its cells: 2^sh (units * 256) */
    s32 rex, rez;                           /* 92, 96: columns a cell (16.16; 2^30: never) */
    const u8 *m;                            /* 100: its level's map */
    s32 L7;                                 /* 104: 7 - its level (cells across the map: 1 << L7) */
    u8 *row0;                               /* (the row's block row 0) */
    s32 acc0, s;                            /* (off(c) = (acc0 + 2 s c) >> 17) */
    const u8 *sl;                           /* (the stairs' list) */
    int pb, flip;                           /* (the walk: 0 e, 1 p, 2 t; p's phase upside down) */
} FarK;

/* Thumb by hand, in ROM (see below): row k at depth r->N (the next row's after), its level (4: coarser than level 3's
   cells, 5: nearer the horizon than nmin); where the walk from column a (to b) begins, if the part lies inside the
   map a cell from its edges at both ends (1; 0: nothing; 2: worked out by far_start instead) */
int far_setup(FarRow *r, FarK *k);
int far_go(FarK *k, int a, int b);

/* where row k crosses the map from column a (to b at most): k's walk from there (1), or none (0). Once a part of a
   row that comes near the map's edges */
__attribute__((noinline)) static int far_start(FarK *k, int a, int b)
{
    const int sh = k->sh, L7 = k->L7, nn = 1 << L7;
    const s32 ex = k->ex, ez = k->ez;
    const int sx = k->dX < 0 ? -1 : 1, sz = k->dZ < 0 ? -1 : 1;
    while (a < b) {
        s32 X = k->X + a * k->dX, Z = k->Z + a * k->dZ;
        s32 kx = X >> sh, kz = Z >> sh;
        s32 nx = far_cols(sx < 0 ? (u32)(X - (s32)((u32)kx << sh) + 1) : (u32)((s32)((u32)(kx + 1) << sh) - X), k->rex, sh);
        s32 nz = far_cols(sz < 0 ? (u32)(Z - (s32)((u32)kz << sh) + 1) : (u32)((s32)((u32)(kz + 1) << sh) - Z), k->rez, sh);
        nx += 0xffff, nz += 0xffff;         /* (>> 16 rounds them up: the first column in the next cell) */
        /* per axis: inside, the columns to where it leaves the map; outside, to where it comes in (never: 128) */
        int in = 0, ox = 128, oz = 128;
        if ((unsigned)kx < (unsigned)nn) {
            int c = sx > 0 ? nn - 1 - kx : kx;
            if (c < 128) ox = (nx + c * ex) >> 16;
        } else {
            int c = sx > 0 ? -kx - 1 : kx - nn;
            in = c < 0 || c > 127 ? 128 : (nx + c * ex) >> 16;
        }
        if ((unsigned)kz < (unsigned)nn) {
            int c = sz > 0 ? nn - 1 - kz : kz;
            if (c < 128) oz = (nz + c * ez) >> 16;
        } else {
            int c = sz > 0 ? -kz - 1 : kz - nn, i = c < 0 || c > 127 ? 128 : (nz + c * ez) >> 16;
            if (i > in) in = i;
        }
        if (in || (unsigned)kx >= (unsigned)nn || (unsigned)kz >= (unsigned)nn) {
            a += in ? in : 1;               /* (it comes in further on: again from there) */
            continue;
        }
        int end = a + (ox < oz ? ox : oz);
        k->c0 = a, k->ce = end < b ? end : b;
        k->nx = nx + (a << 16), k->nz = nz + (a << 16);
        k->mp = k->m + (kx << L7) + kz;
        return 1;
    }
    return 0;
}

/* Thumb by hand, in ROM. The cells' edges come in order (x's or z's, whichever is nearer); a run of blocks goes on
   while the next cell has its colour. far_walk_e fills a run a word (two blocks) at a time, both rows, and ends it at
   each stair; far_walk_t writes a run block by block, each at its column's offset in the table (the stairs are in
   it); far_walk_p goes block by block, a stair each time the phase carries. A run's blocks or words are stored by a
   jump into a row of stores (as many from its end as the run has), not by a loop. far_walk_e and far_walk_t go over
   the intervals iv (pairs of columns, 255 after the last), the walk begun at the first's first column: between two
   they pass the cells' edges (and stairs) without drawing */
void far_walk_e(FarK *k, const u8 *iv);
void far_walk_t(FarK *k, const u8 *iv);
void far_walk_p(FarK *k);
__asm__(
"    .pushsection .text.far_walk, \"ax\", %progbits\n"
"    .syntax unified\n"
"    .thumb\n"
"    .macro FAR_M16 rx, rt\n"       /* rx = (rx t) >> 16 by halves, t in r0, t >> 5 in r6 (rt used) */
"    lsls  \\rt, \\rx, #16\n"
"    lsrs  \\rt, \\rt, #16\n"
"    muls  \\rt, r6\n"
"    lsrs  \\rt, \\rt, #11\n"
"    asrs  \\rx, \\rx, #16\n"
"    muls  \\rx, r0\n"
"    adds  \\rx, \\rx, \\rt\n"
"    .endm\n"
"    .macro FAR_ABS rx, rt\n"
"    asrs  \\rt, \\rx, #31\n"
"    eors  \\rx, \\rt\n"
"    subs  \\rx, \\rx, \\rt\n"
"    .endm\n"
"    .macro FAR_EX rr, rq\n"        /* rr = columns a cell (16.16, 2^30: never) of 2^sh (r4) units * 256 for row N
                                       ([r7]): N rr / 2^(16 + 7 + rq - sh), from rr / 2^(31 + rq) = 1 / (|D4| camh)
                                       (r3, r5, r6 used) */
"    cmp   \\rr, #0\n"
"    beq   7f\n"
"    ldr   r3, [r7, #0]\n"
"    lsls  r5, r3, #16\n"
"    lsrs  r5, r5, #16\n"
"    lsrs  r6, \\rr, #5\n"
"    muls  r5, r6\n"
"    lsrs  r5, r5, #11\n"
"    asrs  r3, r3, #16\n"
"    muls  r3, \\rr\n"
"    adds  r3, r3, r5\n"             /* N rr / 2^16 */
"    subs  r5, r4, #7\n"
"    subs  r5, r5, \\rq\n"
"    bmi   8f\n"
"    movs  r6, #1\n"
"    lsls  r6, r6, #30\n"
"    lsrs  r6, r5\n"
"    cmp   r3, r6\n"
"    bhs   7f\n"
"    lsls  r3, r5\n"
"    movs  \\rr, r3\n"
"    b     9f\n"
"8:  negs  r5, r5\n"
"    lsrs  r3, r5\n"
"    movs  \\rr, r3\n"
"    b     9f\n"
"7:  movs  \\rr, #1\n"
"    lsls  \\rr, \\rr, #30\n"
"9:\n"
"    .endm\n"
"    .macro FAR_MIN23 rr, rt\n"
"    movs  \\rt, #1\n"
"    lsls  \\rt, \\rt, #23\n"
"    cmp   \\rr, \\rt\n"
"    bls   1f\n"
"    movs  \\rr, \\rt\n"
"1:\n"
"    .endm\n"
"    .macro FAR_COLS rt, rr\n"      /* rt = columns (16.16, 2^23 at most) to the next cell from rt (its distance
                                       >> (sh - 16)) at rr columns a cell (2^30: never) (r0, r5, r6 used) */
"    movs  r0, #1\n"
"    lsls  r0, r0, #30\n"
"    cmp   \\rr, r0\n"
"    bhs   7f\n"
"    lsls  r5, \\rr, #16\n"
"    lsrs  r5, r5, #16\n"
"    lsrs  r6, \\rt, #5\n"
"    muls  r5, r6\n"
"    lsrs  r5, r5, #11\n"
"    lsrs  r6, \\rr, #16\n"
"    muls  r6, \\rt\n"
"    adds  r6, r6, r5\n"
"    movs  r0, #1\n"
"    lsls  r0, r0, #23\n"
"    cmp   r6, r0\n"
"    bhs   8f\n"
"    movs  \\rt, r6\n"
"    b     9f\n"
"7:  movs  r0, #1\n"
"    lsls  r0, r0, #23\n"
"8:  movs  \\rt, r0\n"
"9:\n"
"    .endm\n"
"    .align 1\n"
"    .global far_setup\n"
"    .type far_setup, %function\n"
"    .thumb_func\n"
"far_setup:\n"                       /* (FarRow *r, FarK *k) */
"    push  {r4-r7, lr}\n"
"    mov   r4, r8\n"
"    push  {r4}\n"
"    mov   r8, r1\n"                 /* r8: k */
"    movs  r7, r0\n"                 /* r7: r */
"    ldr   r0, [r7, #0]\n"
"    ldr   r1, [r7, #24]\n"
"    cmp   r0, r1\n"
"    bge   1f\n"
"    movs  r0, #5\n"                 /* (nearer the horizon than any row is drawn) */
"    b     .Ls_ret\n"
"1:  sub   sp, #8\n"
"    mov   r1, sp\n"
"    bl    recip\n"                  /* 1 / N = r0 / 2^(31 + e) */
"    ldr   r1, [sp]\n"
"    add   sp, #8\n"
"    lsrs  r0, r0, #5\n"
"    ldr   r2, [r7, #28]\n"
"    muls  r0, r2\n"                 /* camh 2^(26 + e) / N */
"    adds  r1, #2\n"
"    bmi   2f\n"
"    lsrs  r0, r1\n"
"    b     3f\n"
"2:  lsls  r0, r0, #1\n"
"3:  lsrs  r6, r0, #5\n"             /* r0: t = camh 2^24 / N (x camh 256 / N = (x t) >> 16), r6: t >> 5 */
"    ldr   r1, [r7, #4]\n"
"    FAR_M16 r1, r2\n"
"    ldr   r2, [r7, #32]\n"
"    adds  r1, r1, r2\n"             /* X */
"    ldr   r3, [r7, #8]\n"
"    FAR_M16 r3, r2\n"
"    ldr   r2, [r7, #36]\n"
"    adds  r3, r3, r2\n"             /* Z */
"    ldr   r4, [r7, #40]\n"
"    FAR_M16 r4, r2\n"               /* dX */
"    ldr   r5, [r7, #44]\n"
"    FAR_M16 r5, r2\n"               /* dZ */
"    mov   r2, r8\n"
"    str   r1, [r2, #72]\n"
"    str   r3, [r2, #76]\n"
"    str   r4, [r2, #80]\n"
"    str   r5, [r2, #84]\n"
"    movs  r2, #119\n"
"    muls  r2, r4\n"
"    adds  r2, r2, r1\n"             /* X1: under column 119 */
"    movs  r0, #119\n"
"    muls  r0, r5\n"
"    adds  r0, r0, r3\n"             /* Z1 */
"    FAR_ABS r4, r6\n"
"    FAR_ABS r5, r6\n"
"    orrs  r4, r5\n"                 /* the steps (a column, a row at either end) or'ed: the largest's top bit */
"    ldr   r5, [r7, #64]\n"
"    str   r1, [r7, #64]\n"
"    subs  r5, r1, r5\n"
"    FAR_ABS r5, r6\n"
"    orrs  r4, r5\n"
"    ldr   r5, [r7, #68]\n"
"    str   r3, [r7, #68]\n"
"    subs  r5, r3, r5\n"
"    FAR_ABS r5, r6\n"
"    orrs  r4, r5\n"
"    ldr   r5, [r7, #72]\n"
"    str   r2, [r7, #72]\n"
"    subs  r5, r2, r5\n"
"    FAR_ABS r5, r6\n"
"    orrs  r4, r5\n"
"    ldr   r5, [r7, #76]\n"
"    str   r0, [r7, #76]\n"
"    subs  r5, r0, r5\n"
"    FAR_ABS r5, r6\n"
"    orrs  r4, r5\n"
"    movs  r0, #0\n"                 /* the level: the finest whose cells (2^(18 + L)) step further */
"    lsrs  r4, r4, #18\n"
"    beq   4f\n"
"    movs  r0, #1\n"
"    lsrs  r4, r4, #1\n"
"    beq   4f\n"
"    movs  r0, #2\n"
"    lsrs  r4, r4, #1\n"
"    beq   4f\n"
"    movs  r0, #3\n"
"    lsrs  r4, r4, #1\n"
"    beq   4f\n"
"    movs  r0, #4\n"
"    b     .Ls_step\n"
"4:  mov   r1, r8\n"
"    movs  r2, #7\n"
"    subs  r2, r2, r0\n"
"    str   r2, [r1, #104]\n"         /* 7 - L */
"    lsls  r3, r0, #2\n"
"    adds  r3, r3, r7\n"
"    ldr   r3, [r3, #80]\n"
"    str   r3, [r1, #100]\n"         /* its map */
"    ldr   r3, [r1, #80]\n"
"    asrs  r3, r3, #31\n"
"    lsls  r3, r3, #1\n"
"    adds  r3, #1\n"
"    lsls  r3, r2\n"
"    str   r3, [r1, #32]\n"          /* dx: the next cell in x, +-1 << (7 - L) */
"    ldr   r3, [r1, #84]\n"
"    asrs  r3, r3, #31\n"
"    lsls  r3, r3, #1\n"
"    adds  r3, #1\n"
"    str   r3, [r1, #36]\n"          /* dz: +-1 */
"    movs  r4, #18\n"
"    adds  r4, r4, r0\n"
"    str   r4, [r1, #88]\n"          /* sh */
"    ldr   r1, [r7, #48]\n"
"    ldr   r2, [r7, #56]\n"
"    FAR_EX r1, r2\n"
"    mov   r2, r8\n"
"    str   r1, [r2, #92]\n"          /* rex */
"    FAR_MIN23 r1, r3\n"
"    str   r1, [r2, #24]\n"          /* ex */
"    ldr   r1, [r7, #52]\n"
"    ldr   r2, [r7, #60]\n"
"    FAR_EX r1, r2\n"
"    mov   r2, r8\n"
"    str   r1, [r2, #96]\n"          /* rez */
"    FAR_MIN23 r1, r3\n"
"    str   r1, [r2, #28]\n"          /* ez */
".Ls_step:\n"                        /* (the next row's N and rays) */
"    ldr   r1, [r7, #0]\n"
"    ldr   r2, [r7, #12]\n"
"    adds  r1, r1, r2\n"
"    str   r1, [r7, #0]\n"
"    ldr   r1, [r7, #4]\n"
"    ldr   r2, [r7, #16]\n"
"    adds  r1, r1, r2\n"
"    str   r1, [r7, #4]\n"
"    ldr   r1, [r7, #8]\n"
"    ldr   r2, [r7, #20]\n"
"    adds  r1, r1, r2\n"
"    str   r1, [r7, #8]\n"
".Ls_ret:\n"
"    pop   {r4}\n"
"    mov   r8, r4\n"
"    pop   {r4-r7}\n"
"    pop   {r1}\n"
"    bx    r1\n"
"    .size far_setup, . - far_setup\n"
"    .align 1\n"
"    .global far_go\n"
"    .type far_go, %function\n"
"    .thumb_func\n"
"far_go:\n"                          /* (FarK *k, int a, int b) */
"    push  {r4-r7, lr}\n"
"    movs  r7, r0\n"
"    str   r1, [r7, #60]\n"          /* c0 = a */
"    str   r2, [r7, #56]\n"          /* ce = b */
"    subs  r6, r2, r1\n"
"    subs  r6, #1\n"                 /* b - 1 - a */
"    ldr   r3, [r7, #80]\n"
"    movs  r4, r3\n"
"    muls  r4, r1\n"
"    ldr   r5, [r7, #72]\n"
"    adds  r4, r4, r5\n"             /* r4: X at a */
"    muls  r3, r6\n"
"    adds  r3, r3, r4\n"             /* X at b - 1 */
"    ldr   r5, [r7, #88]\n"          /* r5: sh */
"    movs  r0, #1\n"
"    lsls  r0, r5\n"                 /* r0: a cell */
"    movs  r2, #1\n"
"    lsls  r2, r2, #25\n"
"    subs  r2, r2, r0\n"
"    subs  r2, r2, r0\n"             /* r2: the map's width less a cell at each side */
"    subs  r3, r3, r0\n"
"    cmp   r3, r2\n"
"    bhs   .Lg_slow\n"
"    subs  r3, r4, r0\n"
"    cmp   r3, r2\n"
"    bhs   .Lg_slow\n"
"    ldr   r3, [r7, #84]\n"
"    muls  r6, r3\n"
"    muls  r3, r1\n"
"    ldr   r1, [r7, #76]\n"
"    adds  r3, r3, r1\n"             /* r3: Z at a */
"    adds  r6, r6, r3\n"             /* Z at b - 1 */
"    subs  r6, r6, r0\n"
"    cmp   r6, r2\n"
"    bhs   .Lg_slow\n"
"    subs  r6, r3, r0\n"
"    cmp   r6, r2\n"
"    bhs   .Lg_slow\n"
"    movs  r1, r4\n"                 /* inside: the first cell */
"    asrs  r1, r5\n"
"    movs  r2, r3\n"
"    asrs  r2, r5\n"
"    ldr   r6, [r7, #104]\n"
"    lsls  r1, r6\n"
"    adds  r1, r1, r2\n"
"    ldr   r2, [r7, #100]\n"
"    adds  r1, r1, r2\n"
"    str   r1, [r7, #20]\n"          /* mp */
"    subs  r0, #1\n"                 /* r0: within a cell */
"    ands  r4, r0\n"
"    ands  r3, r0\n"
"    ldr   r2, [r7, #80]\n"
"    cmp   r2, #0\n"
"    bge   1f\n"
"    adds  r4, #1\n"                 /* (to the cell below: down to under it, + 1) */
"    b     2f\n"
"1:  subs  r4, r0, r4\n"
"    adds  r4, #1\n"                 /* (to the cell above) */
"2:  ldr   r2, [r7, #84]\n"
"    cmp   r2, #0\n"
"    bge   1f\n"
"    adds  r3, #1\n"
"    b     2f\n"
"1:  subs  r3, r0, r3\n"
"    adds  r3, #1\n"
"2:  movs  r0, #16\n"
"    subs  r0, r5, r0\n"
"    lsrs  r4, r0\n"
"    lsrs  r3, r0\n"
"    ldr   r2, [r7, #92]\n"
"    FAR_COLS r4, r2\n"
"    ldr   r2, [r7, #96]\n"
"    FAR_COLS r3, r2\n"
"    ldr   r1, [r7, #60]\n"
"    lsls  r1, r1, #16\n"
"    movs  r0, #1\n"
"    lsls  r0, r0, #16\n"
"    subs  r0, #1\n"
"    adds  r1, r1, r0\n"             /* (a << 16) + 0xffff: >> 16 rounds up to the first column in the next cell */
"    adds  r4, r4, r1\n"
"    str   r4, [r7, #12]\n"          /* nx */
"    adds  r3, r3, r1\n"
"    str   r3, [r7, #16]\n"          /* nz */
"    ldr   r0, [r7, #60]\n"
"    ldr   r1, [r7, #56]\n"
"    cmp   r0, r1\n"
"    blt   1f\n"
"    movs  r0, #0\n"                 /* (none) */
"    b     2f\n"
"1:  movs  r0, #1\n"
"    b     2f\n"
".Lg_slow:\n"
"    movs  r0, #2\n"
"2:  pop   {r4-r7}\n"
"    pop   {r1}\n"
"    bx    r1\n"
"    .size far_go, . - far_go\n"
"    .purgem FAR_M16\n"
"    .purgem FAR_ABS\n"
"    .purgem FAR_EX\n"
"    .purgem FAR_MIN23\n"
"    .purgem FAR_COLS\n"
"    .macro FARW_FILL\n"            /* blocks r0 .. r5 in r6, both rows, words between (r1, r7 used), r0 = r5 after */
"    cmp   r0, r5\n"
"    blo   0f\n"
"    b     9f\n"                    /* (none: a branch over the stores' reach) */
"0:  \n"
"    movs  r7, #240\n"
"    lsls  r1, r0, #31\n"            /* (C: r0 is not word aligned: a block first) */
"    bcc   1f\n"
"    strh  r6, [r0, r7]\n"
"    strh  r6, [r0]\n"
"    adds  r0, #2\n"
"1:  subs  r1, r5, r0\n"
"    lsrs  r1, r1, #2\n"             /* (words; C: a block after them, stored now) */
"    bcc   2f\n"
"    subs  r7, r5, #2\n"
"    strh  r6, [r7]\n"
"    adds  r7, #240\n"
"    strh  r6, [r7]\n"
"2:  lsls  r1, r1, #2\n"
"    adr   r7, 8f\n"
"    subs  r1, r7, r1\n"
"    movs  r7, #240\n"
"    mov   pc, r1\n"
"    .balign 4\n"
"    .rept 60\n"
"    str   r6, [r0, r7]\n"
"    stmia r0!, {r6}\n"
"    .endr\n"
"8:  movs  r0, r5\n"
"9:\n"
"    .endm\n"
"    .macro FART_RUN\n"             /* the run of r5 / 2 blocks (> 0) from column r2 / 2 in r6 (r0, r5 used) */
"    lsls  r5, r5, #2\n"
"    adr   r0, 8f\n"
"    subs  r5, r0, r5\n"
"    movs  r0, #240\n"
"    adds  r0, r0, r3\n"             /* (the bottom row) */
"    mov   pc, r5\n"
"    .balign 4\n"
"    .rept 120\n"
"    ldrh  r5, [r7, r2]\n"
"    strh  r6, [r3, r5]\n"
"    strh  r6, [r0, r5]\n"
"    adds  r2, #2\n"
"    .endr\n"
"8:\n"
"    .endm\n"
"    .align 1\n"
"    .global far_walk_e\n"
"    .type far_walk_e, %function\n"
"    .thumb_func\n"
"far_walk_e:\n"                      /* (FarK *k, const u8 *iv) */
"    push  {r4-r7, lr}\n"
"    mov   r4, r8\n"
"    mov   r5, r9\n"
"    mov   r6, r10\n"
"    mov   r7, r11\n"
"    push  {r0, r1, r4-r7}\n"        /* ([sp]: k, [sp, #4]: the interval) */
"    ldr   r4, [r0, #24]\n"
"    mov   r8, r4\n"                 /* ex */
"    ldr   r4, [r0, #28]\n"
"    mov   r9, r4\n"                 /* ez */
"    ldr   r4, [r0, #32]\n"
"    mov   r10, r4\n"                /* dx */
"    ldr   r4, [r0, #36]\n"
"    mov   r11, r4\n"                /* dz */
"    ldr   r1, [r0, #40]\n"
"    ldrb  r1, [r1]\n"               /* the next stair's column */
"    ldr   r5, [r0, #8]\n"
"    cmp   r1, r5\n"
"    blo   0f\n"
"    movs  r1, r5\n"
"0:  lsls  r1, r1, #16\n"
"    mov   r12, r1\n"                /* r12: where a run must stop (a stair or the end), 16.16 */
"    ldr   r2, [r0, #12]\n"          /* nx */
"    ldr   r3, [r0, #16]\n"          /* nz */
"    ldr   r4, [r0, #20]\n"          /* mp */
"    ldr   r0, [r0, #0]\n"           /* the run's first block */
"    ldrb  r7, [r4]\n"
"    mov   lr, r7\n"                 /* its colour */
"    lsls  r6, r7, #8\n"
"    orrs  r6, r7\n"
"    lsls  r7, r6, #16\n"
"    orrs  r6, r7\n"
".Le_lp:\n"
"    cmp   r2, r3\n"
"    bge   .Le_z\n"
"    cmp   r2, r12\n"                /* the next cell in x comes first: from the stop on? */
"    bhs   .Le_et\n"
"    add   r2, r8\n"
"    add   r4, r10\n"
"    ldrb  r7, [r4]\n"
"    cmp   r7, lr\n"
"    beq   .Le_lp\n"                 /* (its colour: the run goes on) */
"    mov   r5, r8\n"
"    subs  r5, r2, r5\n"
"    b     .Le_ch\n"
".Le_et:\n"
"    b     .Le_ev\n"                /* (out of a conditional branch's reach) */
".Le_z:\n"
"    cmp   r3, r12\n"
"    bhs   .Le_et\n"
"    add   r3, r9\n"
"    add   r4, r11\n"
"    ldrb  r7, [r4]\n"
"    cmp   r7, lr\n"
"    beq   .Le_lp\n"
"    mov   r5, r9\n"
"    subs  r5, r3, r5\n"
".Le_ch:\n"                          /* another colour (r7) from the column of r5 on: the run up to there */
"    mov   lr, r7\n"
"    lsrs  r5, r5, #16\n"
"    lsls  r5, r5, #1\n"
"    ldr   r7, [sp]\n"
"    ldr   r7, [r7, #4]\n"
"    adds  r5, r5, r7\n"
"    FARW_FILL\n"
"    mov   r6, lr\n"
"    lsls  r7, r6, #8\n"
"    orrs  r6, r7\n"
"    lsls  r7, r6, #16\n"
"    orrs  r6, r7\n"
"    b     .Le_lp\n"
".Le_ev:\n"                          /* a stair or the end comes first: the run up to there */
"    mov   r5, r12\n"
"    lsrs  r5, r5, #15\n"            /* (2 x its column) */
"    ldr   r7, [sp]\n"
"    ldr   r1, [r7, #4]\n"
"    adds  r5, r5, r1\n"
"    FARW_FILL\n"
"    ldr   r7, [sp]\n"
"    ldr   r5, [r7, #8]\n"
"    lsls  r5, r5, #16\n"
"    cmp   r5, r12\n"
"    bls   .Le_nx\n"                 /* (the interval's end) */
"    ldr   r1, [r7, #44]\n"          /* a stair: the row goes on a block row lower or higher */
"    adds  r0, r0, r1\n"
"    ldr   r5, [r7, #4]\n"
"    adds  r5, r5, r1\n"
"    str   r5, [r7, #4]\n"
"    ldr   r1, [r7, #40]\n"
"    adds  r1, #1\n"
"    str   r1, [r7, #40]\n"
"    ldrb  r1, [r1]\n"
"    ldr   r5, [r7, #8]\n"
"    cmp   r1, r5\n"
"    blo   1f\n"
"    movs  r1, r5\n"
"1:  lsls  r1, r1, #16\n"
"    mov   r12, r1\n"
"    b     .Le_lp\n"
".Le_nx:\n"                          /* the next interval (r7: k): the stairs and the cells' edges up to its first
                                        column, then on from there */
"    ldr   r5, [sp, #4]\n"
"    adds  r5, #2\n"
"    str   r5, [sp, #4]\n"
"    ldrb  r6, [r5]\n"               /* (its first column; 255: none) */
"    cmp   r6, #255\n"
"    beq   .Le_dn\n"
"    ldrb  r5, [r5, #1]\n"
"    str   r5, [r7, #8]\n"           /* (its end) */
"    ldr   r1, [r7, #40]\n"
"    ldr   r5, [r7, #4]\n"
"1:  ldrb  r0, [r1]\n"
"    cmp   r0, r6\n"
"    bhi   2f\n"
"    ldr   r0, [r7, #44]\n"
"    adds  r5, r5, r0\n"
"    adds  r1, #1\n"
"    b     1b\n"
"2:  str   r1, [r7, #40]\n"
"    str   r5, [r7, #4]\n"
"    lsls  r0, r6, #1\n"
"    adds  r0, r0, r5\n"             /* (its first block) */
"    ldrb  r1, [r1]\n"
"    ldr   r5, [r7, #8]\n"
"    cmp   r1, r5\n"
"    blo   3f\n"
"    movs  r1, r5\n"
"3:  lsls  r1, r1, #16\n"
"    mov   r12, r1\n"
"    adds  r6, #1\n"
"    lsls  r6, r6, #16\n"
"4:  cmp   r2, r3\n"
"    bge   5f\n"
"    cmp   r2, r6\n"
"    bhs   6f\n"
"    add   r2, r8\n"
"    add   r4, r10\n"
"    b     4b\n"
"5:  cmp   r3, r6\n"
"    bhs   6f\n"
"    add   r3, r9\n"
"    add   r4, r11\n"
"    b     4b\n"
"6:  ldrb  r7, [r4]\n"
"    mov   lr, r7\n"
"    lsls  r6, r7, #8\n"
"    orrs  r6, r7\n"
"    lsls  r7, r6, #16\n"
"    orrs  r6, r7\n"
"    b     .Le_lp\n"
".Le_dn:\n"
"    pop   {r0, r1, r4-r7}\n"
"    mov   r8, r4\n"
"    mov   r9, r5\n"
"    mov   r10, r6\n"
"    mov   r11, r7\n"
"    pop   {r4-r7}\n"
"    pop   {r0}\n"
"    bx    r0\n"
"    .size far_walk_e, . - far_walk_e\n"
"    .purgem FARW_FILL\n"
"    .align 1\n"
"    .global far_walk_t\n"
"    .type far_walk_t, %function\n"
"    .thumb_func\n"
"far_walk_t:\n"                      /* (FarK *k, const u8 *iv) */
"    push  {r4-r7, lr}\n"
"    mov   r4, r8\n"
"    mov   r5, r9\n"
"    mov   r6, r10\n"
"    mov   r7, r11\n"
"    push  {r1, r4-r7}\n"            /* ([sp]: the interval) */
"    ldr   r4, [r0, #24]\n"
"    mov   r8, r4\n"                 /* ex */
"    ldr   r4, [r0, #28]\n"
"    mov   r9, r4\n"                 /* ez */
"    ldr   r4, [r0, #32]\n"
"    mov   r10, r4\n"                /* dx */
"    ldr   r4, [r0, #36]\n"
"    mov   r11, r4\n"                /* dz */
"    ldrb  r4, [r1, #1]\n"
"    lsls  r4, r4, #16\n"
"    mov   r12, r4\n"                /* r12: the interval's end column, 16.16 */
"    ldrb  r2, [r1]\n"
"    lsls  r2, r2, #1\n"             /* r2: 2 x the run's first column */
"    ldr   r3, [r0, #4]\n"           /* r3: the top row the table's offsets are from */
"    ldr   r7, [r0, #64]\n"          /* r7: the table */
"    ldr   r1, [r0, #16]\n"          /* nz */
"    ldr   r4, [r0, #20]\n"          /* mp */
"    ldr   r0, [r0, #12]\n"          /* nx */
"    ldrb  r5, [r4]\n"
"    mov   lr, r5\n"                 /* the colour */
"    lsls  r6, r5, #8\n"
"    orrs  r6, r5\n"
".Lt_lp:\n"
"    cmp   r0, r1\n"
"    bge   .Lt_z\n"
"    cmp   r0, r12\n"
"    bhs   .Lt_lt\n"
"    add   r0, r8\n"
"    add   r4, r10\n"
"    ldrb  r5, [r4]\n"
"    cmp   r5, lr\n"
"    beq   .Lt_lp\n"
"    mov   lr, r5\n"
"    mov   r5, r8\n"
"    subs  r5, r0, r5\n"
"    b     .Lt_rn\n"
".Lt_lt:\n"
"    b     .Lt_la\n"                /* (out of a conditional branch's reach) */
".Lt_z:\n"
"    cmp   r1, r12\n"
"    bhs   .Lt_lt\n"
"    add   r1, r9\n"
"    add   r4, r11\n"
"    ldrb  r5, [r4]\n"
"    cmp   r5, lr\n"
"    beq   .Lt_lp\n"
"    mov   lr, r5\n"
"    mov   r5, r9\n"
"    subs  r5, r1, r5\n"
".Lt_rn:\n"                          /* the run (r6) ends at the column of r5; then colour lr */
"    lsrs  r5, r5, #16\n"
"    lsls  r5, r5, #1\n"
"    subs  r5, r5, r2\n"
"    bgt   0f\n"
"    b     .Lt_nc\n"
"0:  push  {r0}\n"
"    FART_RUN\n"
"    pop   {r0}\n"
".Lt_nc:\n"
"    mov   r5, lr\n"
"    lsls  r6, r5, #8\n"
"    orrs  r6, r5\n"
"    b     .Lt_lp\n"
".Lt_la:\n"                          /* the run to the interval's end */
"    mov   r5, r12\n"
"    lsrs  r5, r5, #15\n"
"    subs  r5, r5, r2\n"
"    bgt   0f\n"
"    b     .Lt_nx\n"
"0:  push  {r0}\n"
"    FART_RUN\n"
"    pop   {r0}\n"
".Lt_nx:\n"                          /* the next interval: the cells' edges up to its first column, then on */
"    ldr   r5, [sp]\n"
"    adds  r5, #2\n"
"    str   r5, [sp]\n"
"    ldrb  r6, [r5]\n"               /* (its first column; 255: none) */
"    cmp   r6, #255\n"
"    beq   .Lt_dn\n"
"    lsls  r2, r6, #1\n"
"    adds  r6, #1\n"
"    lsls  r6, r6, #16\n"
"1:  cmp   r0, r1\n"
"    bge   2f\n"
"    cmp   r0, r6\n"
"    bhs   3f\n"
"    add   r0, r8\n"
"    add   r4, r10\n"
"    b     1b\n"
"2:  cmp   r1, r6\n"
"    bhs   3f\n"
"    add   r1, r9\n"
"    add   r4, r11\n"
"    b     1b\n"
"3:  ldrb  r6, [r5, #1]\n"
"    lsls  r6, r6, #16\n"
"    mov   r12, r6\n"                /* (its end) */
"    ldrb  r5, [r4]\n"
"    mov   lr, r5\n"
"    b     .Lt_nc\n"
".Lt_dn:\n"
"    pop   {r1, r4-r7}\n"
"    mov   r8, r4\n"
"    mov   r9, r5\n"
"    mov   r10, r6\n"
"    mov   r11, r7\n"
"    pop   {r4-r7}\n"
"    pop   {r0}\n"
"    bx    r0\n"
"    .size far_walk_t, . - far_walk_t\n"
"    .purgem FART_RUN\n"
"    .align 1\n"
"    .global far_walk_p\n"
"    .type far_walk_p, %function\n"
"    .thumb_func\n"
"far_walk_p:\n"
"    push  {r4-r7, lr}\n"
"    mov   r4, r8\n"
"    mov   r5, r9\n"
"    mov   r6, r10\n"
"    mov   r7, r11\n"
"    push  {r4-r7}\n"
"    sub   sp, #16\n"                /* [sp]: the phase's step, 4: the step a column, 8: a stair, 12: the run's first column */
"    ldr   r4, [r0, #48]\n"
"    str   r4, [sp, #0]\n"
"    ldr   r4, [r0, #52]\n"
"    str   r4, [sp, #4]\n"
"    ldr   r4, [r0, #44]\n"
"    str   r4, [sp, #8]\n"
"    ldr   r4, [r0, #60]\n"
"    str   r4, [sp, #12]\n"
"    ldr   r4, [r0, #24]\n"
"    mov   r8, r4\n"                 /* ex */
"    ldr   r4, [r0, #28]\n"
"    mov   r9, r4\n"                 /* ez */
"    ldr   r4, [r0, #32]\n"
"    mov   r10, r4\n"                /* dx */
"    ldr   r4, [r0, #36]\n"
"    mov   r11, r4\n"                /* dz */
"    ldr   r4, [r0, #56]\n"
"    mov   r12, r4\n"                /* the end column */
"    ldr   r1, [r0, #12]\n"          /* nx */
"    ldr   r2, [r0, #16]\n"          /* nz */
"    ldr   r3, [r0, #40]\n"          /* the phase */
"    ldr   r4, [r0, #20]\n"          /* mp */
"    ldr   r0, [r0, #0]\n"           /* the first block */
"    ldrb  r7, [r4]\n"
"    mov   lr, r7\n"                 /* its colour */
"    lsls  r6, r7, #8\n"
"    orrs  r6, r7\n"
".Lp_cl:\n"
"    cmp   r1, r2\n"
"    bge   .Lp_z\n"
"    asrs  r5, r1, #16\n"            /* the next cell in x comes first */
"    cmp   r5, r12\n"
"    bge   .Lp_la\n"
"    add   r1, r8\n"
"    add   r4, r10\n"
"    ldrb  r7, [r4]\n"
"    cmp   r7, lr\n"
"    beq   .Lp_cl\n"
"    b     .Lp_rn\n"
".Lp_z:\n"
"    asrs  r5, r2, #16\n"
"    cmp   r5, r12\n"
"    bge   .Lp_la\n"
"    add   r2, r9\n"
"    add   r4, r11\n"
"    ldrb  r7, [r4]\n"
"    cmp   r7, lr\n"
"    beq   .Lp_cl\n"
".Lp_rn:\n"                          /* another colour from column r5 on: the run up to there */
"    mov   lr, r7\n"
"    ldr   r7, [sp, #12]\n"
"    str   r5, [sp, #12]\n"
"    subs  r5, r5, r7\n"
"    ble   .Lp_nc\n"
"    push  {r1, r2, r4}\n"
"    ldr   r2, [sp, #12]\n"
"    ldr   r4, [sp, #16]\n"
"    ldr   r1, [sp, #20]\n"
"    movs  r7, #240\n"
".Lp_bk:\n"
"    strh  r6, [r0]\n"
"    strh  r6, [r0, r7]\n"
"    adds  r0, r0, r4\n"
"    adds  r3, r3, r2\n"
"    bcs   .Lp_s1\n"
".Lp_b1:\n"
"    subs  r5, #1\n"
"    beq   .Lp_dr\n"
"    strh  r6, [r0]\n"
"    strh  r6, [r0, r7]\n"
"    adds  r0, r0, r4\n"
"    adds  r3, r3, r2\n"
"    bcs   .Lp_s2\n"
".Lp_b2:\n"
"    subs  r5, #1\n"
"    bne   .Lp_bk\n"
".Lp_dr:\n"
"    pop   {r1, r2, r4}\n"
".Lp_nc:\n"
"    mov   r6, lr\n"
"    lsls  r7, r6, #8\n"
"    orrs  r6, r7\n"
"    b     .Lp_cl\n"
".Lp_s1:\n"
"    adds  r0, r0, r1\n"             /* (the phase carried: a stair) */
"    b     .Lp_b1\n"
".Lp_s2:\n"
"    adds  r0, r0, r1\n"
"    b     .Lp_b2\n"
".Lp_la:\n"                          /* the last run, to the end column */
"    mov   r5, r12\n"
"    ldr   r7, [sp, #12]\n"
"    subs  r5, r5, r7\n"
"    ble   .Lp_dn\n"
"    ldr   r2, [sp, #0]\n"
"    ldr   r4, [sp, #4]\n"
"    ldr   r1, [sp, #8]\n"
"    movs  r7, #240\n"
".Lp_lb:\n"
"    strh  r6, [r0]\n"
"    strh  r6, [r0, r7]\n"
"    adds  r0, r0, r4\n"
"    adds  r3, r3, r2\n"
"    bcc   .Lp_ln\n"
"    adds  r0, r0, r1\n"
".Lp_ln:\n"
"    subs  r5, #1\n"
"    bne   .Lp_lb\n"
".Lp_dn:\n"
"    add   sp, #16\n"
"    pop   {r4-r7}\n"
"    mov   r8, r4\n"
"    mov   r9, r5\n"
"    mov   r10, r6\n"
"    mov   r11, r7\n"
"    pop   {r4-r7}\n"
"    pop   {r0}\n"
"    bx    r0\n"
"    .size far_walk_p, . - far_walk_p\n"
"    .popsection\n");

/* rows that stair at least once in FAR_PB16 columns go by the column table (a run ended at each stair costs more
   there), or block by block with the phase when the table's offsets would not fit in 16 bits (more than 136 stairs) */
#ifndef FAR_PB16
#define FAR_PB16 8
#endif

/* the walk along row k over the intervals iv, begun (far_go, far_start) at column k->c0 */
static inline __attribute__((always_inline)) void far_walk(FarK *k, const u8 *iv)
{
    if (k->pb == 2) {
        k->base = k->row0 + k->o480;
        far_walk_t(k, iv);
        return;
    }
    const int c = k->c0;
    const s32 x = k->acc0 + 2 * k->s * c;
    const int off = x >> 17;
    u8 *row = k->row0 + 480 * off;
    k->d = row + 2 * c;
    if (k->pb) {
        u32 ph = (u32)((k->s >= 0 ? x : ~x) & 0x1ffff) << 15;
        k->sa = k->flip ? ~ph : ph;
        far_walk_p(k);                      /* (one interval: c0 .. ce) */
    } else {
        k->base = row, k->end = iv[1];
        k->sa = (u32)(k->sl + (k->s >= 0 ? off - (k->acc0 >> 17) : (k->acc0 >> 17) - off));
        far_walk_e(k, iv);
    }
}

/* the walk along row k over columns a .. b - 1, where it is inside the map */
__attribute__((noinline)) static void far_part(FarK *k, int a, int b)
{
    int r = far_go(k, a, b);
    if (r == 2)
        r = far_start(k, a, b);
    if (!r)
        return;
    u8 iv[3] = {k->c0, k->ce, 255};
    far_walk(k, iv);
}

/* the walk along row k over the intervals iv (n columns: pairs), at one go where all of it lies inside the map a cell
   from its edges (and the row is not walked by the phase), else interval by interval */
__attribute__((noinline)) static void far_row(FarK *k, const u8 *iv, int n)
{
    if (k->pb != 1) {
        int r = far_go(k, iv[0], iv[n - 1]);
        if (r == 1) {
            far_walk(k, iv);
            return;
        }
    }
    for (int i = 0; i < n; i += 2)
        far_part(k, iv[i], iv[i + 1]);
}

void tex_far_ground(void)
{
    if (!(far_on & 1)) {
        far_on = 0;
        return;
    }
    far_on = 2;                               /* (world_draw sets bit 0 again for the next frame that has it) */
    const V3 r = cam.m.r, u = cam.m.u, f = cam.m.f;
    const u8 *map = far_map[world_grid];      /* (by night too: its colours darken as the tiles' do) */
    u8 *back = r_target();
    const s32 F2 = 2 * FOCAL;
    s32 s = divq(r.y, u.y, 16);               /* the rows' slope: block rows down a block column right (16.16, |s| <= 2) */
    int np = rolled ? SEGS : 1;               /* (level: every piece is alike) */
    int jl[SEGS];                             /* per piece: the block rows above this one are past the tiles */
    for (int p = 0; p < np; p++) {
        int j0 = 0, j1 = 80;                  /* (tiled from a row down: halving finds it) */
        while (j0 < j1) {
            int j = (j0 + j1) >> 1;
            if (far_tiled(j, p))
                j1 = j;
            else
                j0 = j + 1;
        }
        jl[p] = j0;
    }
    /* Row v's block in column c is in block row j = v + off(c), off(c) = round((c - 59.5) s), a stair each time it
       changes by one (two at a column when |s| > 1): the stairs' columns in order (255 ends them) */
    u8 sl[242];
    const s32 acc0 = -119 * s + 65536;        /* (off(c) = (acc0 + 2 s c) >> 17) */
    const int off0 = acc0 >> 17, offn = (acc0 + 238 * s) >> 17;
    const int up = s >= 0, ns = up ? offn - off0 : off0 - offn;
    if (ns) {
        /* stair i (from 0) is at the first column where acc0 + 2 s c reaches (off0 + i + 1) 2^17 (up), or falls
           below (off0 - i) 2^17 (down): c = ceil(n_i / D), D = 2 |s|, n_i = (i + 1) 2^17 - f0 (up), or
           floor(n_i / D) + 1, n_i = f0 + i 2^17 (down), f0 = acc0 & 0x1ffff: by steps of 2^17 / D */
        const u32 D = up ? 2 * s : -2 * s, f0 = acc0 & 0x1ffff, q = (1u << 17) / D, rq = (1u << 17) - q * D;
        u32 n0 = up ? (1u << 17) - f0 : f0, c = n0 / D, e = n0 - c * D;   /* (c D + e = n_0) */
        if (up && e)
            c++, e = D - e;                   /* (up: c D - e = n_i, e < D) */
        else if (!up)
            c++;                              /* (down: (c - 1) D + e = n_i) */
        for (int i = 0; i < ns; i++) {
            sl[i] = c;
            c += q;
            if (up) {
                if (e >= rq) e -= rq;
                else e += D - rq, c++;
            } else {
                e += rq;
                if (e >= D) e -= D, c++;
            }
        }
    }
    sl[ns] = 255;
    /* G(t): the first column where off (up) or -off (down) is t or more, with t - g0 for t */
    const int g0 = up ? off0 : -off0;
#define FAR_GT(t_) ((unsigned)((t_) - 1) < (unsigned)ns ? sl[(t_) - 1] : (t_) <= 0 ? 0 : 120)
#define FAR_G(t) ({ int t_ = (t) - g0; FAR_GT(t_); })
    /* the rows with a block past the tiles: from the one that reaches the top row to the lowest over a piece's top;
       up to vf, every block of a row on the screen is past the tiles */
    int lo = -(up ? offn : off0), hi = -80, vf = 80;
    for (int p = 0; p < np; p++) {
        int c = up ? (rolled ? 20 * p : 0) : (rolled ? 20 * p + 19 : 119);   /* (the piece's least off) */
        int lj = jl[p] - 1 - ((acc0 + 2 * s * c) >> 17);
        if (lj > hi) hi = lj;
        c = up ? (rolled ? 20 * p + 19 : 119) : (rolled ? 20 * p : 0);       /* (its most) */
        lj = jl[p] - 1 - ((acc0 + 2 * s * c) >> 17);
        if (lj < vf) vf = lj;
    }
    /* Row v's ground is taken where its own line (at the middle column's row v) crosses each column's middle: its ray
       (in doubled pixels, as tex_frame's) is A(v) + 4c D, A(v) = u (158 - 4v) + 2 FOCAL f - 238 D, D = r - s u, so
       d.y = -N(v) all along it, N(v) = N0 + 4 u.y v, and the ground is at the camera + d camh / N(v). */
    s32 Dx = r.x - (s32)(((s64)u.x * s) >> 16), Dz = r.z - (s32)(((s64)u.z * s) >> 16);
    int v = hi + 1;
    FarRow w;
    w.N = -(158 * u.y + F2 * f.y) + 4 * u.y * v;
    w.Ax = u.x * (158 - 4 * v) + F2 * f.x - 238 * Dx, w.Az = u.z * (158 - 4 * v) + F2 * f.z - 238 * Dz;
    w.dN = -4 * u.y, w.dAx = 4 * u.x, w.dAz = 4 * u.z;
    w.nmin = (FOCAL * camh) >> 3;           /* (a row further ahead than 2^18 units is past the map) */
    w.x0 = w.z0 = w.x1 = w.z1 = 0;
    w.camx8 = camx8, w.camz8 = camz8, w.camh = camh, w.Dx4 = 4 * Dx, w.Dz4 = 4 * Dz;
    w.rx = w.Dx4 ? recip((u32)(Dx < 0 ? -w.Dx4 : w.Dx4) * camh, &w.qx) : 0;
    w.rz = w.Dz4 ? recip((u32)(Dz < 0 ? -w.Dz4 : w.Dz4) * camh, &w.qz) : 0;
    for (int i = 0; i < 4; i++)
        w.lvm[i] = map + far_lv[i];
    /* the walk's stairs: a block row on (dd) each time the phase (off's fraction) carries, and the whole ones; when
       most columns stair, every column steps a stair more and the carry takes one back (the branch stays rare) */
    const s32 s2 = up ? 2 * s : -2 * s;
    FarK k;
    k.pb = s2 >= (2 << 16) / FAR_PB16;
    const u32 fs = (u32)(s2 & 0x1ffff) << 15;
    k.flip = fs > 0x80000000u;
    u16 T[120];
    if (k.pb && ns <= 136) {
        const int omin = up ? off0 : offn;    /* (offsets from the row's least: 238 + 480 ns at most) */
        s32 acc = acc0;
        for (int c = 0; c < 120; c++, acc += 2 * s)
            T[c] = 2 * c + 480 * ((acc >> 17) - omin);
        k.T = T, k.o480 = 480 * omin;
        k.pb = 2;
    }
    k.dd = up ? 480 : -480;
    k.fs = fs;
    k.ds = 2 + (s2 >> 17) * k.dd;
    if (k.pb == 1 && k.flip)
        k.fs = -fs, k.ds += k.dd, k.dd = -k.dd;
    k.acc0 = acc0, k.s = s, k.sl = sl;
    /* per piece: its columns, and G's argument (less g0) for row 0 (up: jl[p]; down: 1 - jl[p]; less v, plus v) */
    u8 pc0[SEGS], pc1[SEGS];
    s16 pt[SEGS];
    for (int p = 0; p < np; p++)
        pc0[p] = 20 * p, pc1[p] = np == 1 ? 120 : 20 * p + 20, pt[p] = (up ? jl[p] : 1 - jl[p]) - g0;
    u8 iv[2 * SEGS + 1];
    for (; v >= lo; v--) {                    /* (from the row below the nearest, for its step) */
        int L = far_setup(&w, &k);
        if (L == 5)
            break;                            /* (and so are the rows above it) */
        if (v > hi)
            continue;
        if (L == 4)
            break;                            /* (the rows above step further still: the island's colour) */
        k.row0 = back + 480 * v;
        int n = 0;
        if (v <= vf) {                        /* (all of it past the tiles: from or to the screen's top) */
            int a = up ? FAR_G(-v) : 0, b = up ? 120 : FAR_G(v + 1);
            if (a < b)
                iv[0] = a, iv[1] = b, n = 2;
        } else if (up) {
            /* the columns past the tiles, piece by piece: v + off(c) in 0 .. jl[p] - 1, runs of pieces joined;
               up, from the screen's top row on (ge) to the tiles (g) */
            const int ge = FAR_G(-v);
            int ib = -1;
            for (int p = 0; p < np; p++) {
                const int t = pt[p] - v, g = FAR_GT(t), c0 = pc0[p], c1 = pc1[p];
                const int a = ge > c0 ? ge : c0, b = g < c1 ? g : c1;
                if (a >= b)
                    continue;
                if (a == ib)
                    iv[n - 1] = b;            /* (joined to the last) */
                else
                    iv[n] = a, iv[n + 1] = b, n += 2;
                ib = b;
            }
        } else {
            /* (down: from the tiles on, up to the screen's top row) */
            const int ge = FAR_G(v + 1);
            int ib = -1;
            for (int p = 0; p < np; p++) {
                const int t = pt[p] + v, g = FAR_GT(t), c0 = pc0[p], c1 = pc1[p];
                const int a = g > c0 ? g : c0, b = ge < c1 ? ge : c1;
                if (a >= b)
                    continue;
                if (a == ib)
                    iv[n - 1] = b;
                else
                    iv[n] = a, iv[n + 1] = b, n += 2;
                ib = b;
            }
        }
        if (n) {
            iv[n] = 255;
            far_row(&k, iv, n);
        }
    }
#undef FAR_G
#undef FAR_GT
}
#endif
