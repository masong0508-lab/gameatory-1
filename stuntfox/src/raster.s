@ The polygon rasteriser (ARM, IWRAM): render.c's raster() by hand, the same pixels to the bit.
@ Compiled, it spent most of its 740 cycles a polygon moving its 16 values between registers and
@ the stack (as much as fill_trap took to fill them); here the walk keeps them in registers.
    .syntax unified
    .section .iwram, "ax"
    .arm

@ void raster(const Poly *p), into render.c's page (r_page)
@ p: u16 next, u8 n | kind << 6, u8 colour, then n vertices (s16 x, y in 28.4) and the kind's TexFloor
@ or TexWall. Walks the two chains down from the top vertex and fills each run of rows between
@ vertex events in one go (fill_trap, or tex_rows for Payback's tiles); a wall goes to tex_wall whole.
    .equ    IA, 28              @ the stack: 0..27 the callees' arguments past the fourth
    .equ    IB, 32
    .equ    N, 36
    .equ    YE, 40              @ one past the last row
    .equ    GUARD, 44           @ edges left to take (2n, as render.c: a bad polygon cannot loop)
    .equ    BACK, 48
    .equ    Y1, 52              @ the row this run ends at
    .equ    KIND, 56
    .equ    INFO, 60
    .equ    COLOR, 64
    .equ    DONE, 68            @ tex_rows' own (-1 at the start)
    .equ    FRAME, 76           @ (with the nine registers, a multiple of 8)

    .global raster
    .type raster, %function
raster:
    ldr     r1, =r_page
    ldrb    r12, [r0, #2]
    ldr     r1, [r1]                @ back
    add     r2, r0, #4              @ xy
    cmp     r12, #0xc0
    bhs     .Lwall                  @ PT_WALL
    push    {r4-r11, lr}
    sub     sp, sp, #FRAME
    and     r3, r12, #63            @ n
    mov     r4, r2
    str     r1, [sp, #BACK]
    @ the top vertex (the first of the highest), and the lowest y
    ldrsh   r5, [r4, #2]            @ ymin
    mov     r6, r5                  @ ymax
    mov     r7, #0                  @ top
    mov     r1, #1
    add     r2, r4, #6
    cmp     r3, #1
    ble     2f
1:  ldrsh   r0, [r2], #4
    cmp     r0, r5
    movlt   r5, r0
    movlt   r7, r1
    cmp     r0, r6
    movgt   r6, r0
    add     r1, r1, #1
    cmp     r1, r3
    blt     1b
2:  add     r5, r5, #7
    mov     r5, r5, asr #4          @ y = (ymin + 7) >> 4
    add     r6, r6, #7
    mov     r6, r6, asr #4          @ ye
    cmp     r5, r6
    bge     .Lret
    str     r6, [sp, #YE]
    str     r7, [sp, #IA]
    str     r7, [sp, #IB]
    str     r3, [sp, #N]
    mov     r0, r3, lsl #1
    str     r0, [sp, #GUARD]
    mov     r10, r5                 @ enda = endb = y: both chains take their first edge
    mov     r11, r5
    ldrb    r0, [r4, #-1]           @ the colour
    movs    r12, r12, lsr #6
    str     r12, [sp, #KIND]
    bne     3f
    orr     r0, r0, r0, lsl #8
    orr     r0, r0, r0, lsl #16
    str     r0, [sp, #8]            @ fill_trap's colour in all four bytes (only fill_trap is called)
    b       .Lrun
3:  str     r0, [sp, #COLOR]
    add     r1, r4, r3, lsl #2
    str     r1, [sp, #INFO]         @ &xy[2n]
    mvn     r0, #0
    str     r0, [sp, #DONE]

@ y < ye: bring each chain's edge down to row y, then fill to the first vertex event
.Lrun:
    cmp     r5, r10
    bge     .Ladv_a
.La_ok:
    cmp     r5, r11
    bge     .Ladv_b
.Lb_ok:
    ldr     r0, [sp, #YE]
    cmp     r10, r11
    movlt   r1, r10
    movge   r1, r11                 @ y1 = min(enda, endb, ye)
    cmp     r1, r0
    movgt   r1, r0
    str     r1, [sp, #Y1]
    sub     r1, r1, r5              @ rows (1 or more)
    mov     r3, r1, asr #1
    mla     r0, r7, r3, r6          @ the chains at the run's middle row: which is left
    mla     r12, r9, r3, r8
    ldr     r2, [sp, #KIND]
    cmp     r2, #0
    bne     .Ltex
    cmp     r0, r12
    movle   r2, r6
    movle   r3, r7
    strle   r8, [sp]
    strle   r9, [sp, #4]
    movgt   r2, r8
    movgt   r3, r9
    strgt   r6, [sp]
    strgt   r7, [sp, #4]
    ldr     r0, [sp, #BACK]
    rsb     r12, r5, r5, lsl #4
    add     r0, r0, r12, lsl #4     @ back + y * 240
    bl      fill_trap
.Lstep:
    ldr     r0, [sp, #Y1]
    sub     r1, r0, r5
    mla     r6, r7, r1, r6          @ xa += sa * rows
    mla     r8, r9, r1, r8          @ xb += sb * rows
    mov     r5, r0
    ldr     r1, [sp, #YE]
    cmp     r5, r1
    blt     .Lrun
.Lret:
    add     sp, sp, #FRAME
    pop     {r4-r11, lr}
    bx      lr

.Ltex:                              @ tex_rows(back, y, rows, xl, sl, xr, sr, kind, info, colour, &done)
    mov     r2, r1
    cmp     r0, r12
    movle   r3, r6
    strle   r7, [sp]
    strle   r8, [sp, #4]
    strle   r9, [sp, #8]
    movgt   r3, r8
    strgt   r9, [sp]
    strgt   r6, [sp, #4]
    strgt   r7, [sp, #8]
    ldr     r0, [sp, #KIND]
    str     r0, [sp, #12]
    ldr     r0, [sp, #INFO]
    str     r0, [sp, #16]
    ldr     r0, [sp, #COLOR]
    str     r0, [sp, #20]
    add     r0, sp, #DONE
    str     r0, [sp, #24]
    ldr     r0, [sp, #BACK]
    mov     r1, r5
    bl      tex_rows
    b       .Lstep

@ the next edge of chain a (vertex ia + 1): while y >= enda
.Ladv_a:
    ldr     r0, [sp, #GUARD]
    subs    r0, r0, #1
    bmi     .Lret
    str     r0, [sp, #GUARD]
    ldr     r1, [sp, #IA]           @ the edge's first vertex
    ldr     r2, [sp, #N]
    add     r3, r1, #1
    cmp     r3, r2
    moveq   r3, #0                  @ j
    str     r3, [sp, #IA]
    ldr     r12, [r4, r3, lsl #2]   @ x1 | y1 << 16
    mov     r0, r12, asr #16
    add     r10, r0, #7
    mov     r10, r10, asr #4        @ enda = (y1 + 7) >> 4
    cmp     r10, r5
    ble     .Ladv_a                 @ (no row of it: the next)
    ldr     lr, [r4, r1, lsl #2]    @ x0 | y0 << 16
    mov     r2, lr, asr #16
    sub     r0, r0, r2              @ y1 - y0 (1 to 2560)
    ldr     r3, =erecip
    ldr     r3, [r3, r0, lsl #2]
    mov     lr, lr, lsl #16
    mov     r1, lr, asr #16         @ x0
    mov     r12, r12, lsl #16
    rsb     r12, r1, r12, asr #16   @ x1 - x0
    smull   r0, r7, r3, r12
    mov     r0, r0, lsr #8
    orr     r7, r0, r7, lsl #24     @ sa = (dx * erecip[dy]) >> 8
    mov     r0, r5, lsl #4
    add     r0, r0, #8
    sub     r0, r0, r2              @ y * 16 + 8 - y0
    smull   r3, r12, r7, r0
    mov     r3, r3, lsr #4
    orr     r3, r3, r12, lsl #28
    add     r6, r3, r1, lsl #12     @ xa = (x0 << 12) + ((that * sa) >> 4)
    b       .La_ok

@ chain b (vertex ib - 1)
.Ladv_b:
    ldr     r0, [sp, #GUARD]
    subs    r0, r0, #1
    bmi     .Lret
    str     r0, [sp, #GUARD]
    ldr     r1, [sp, #IB]
    subs    r3, r1, #1
    ldrmi   r3, [sp, #N]
    submi   r3, r3, #1              @ j
    str     r3, [sp, #IB]
    ldr     r12, [r4, r3, lsl #2]
    mov     r0, r12, asr #16
    add     r11, r0, #7
    mov     r11, r11, asr #4        @ endb
    cmp     r11, r5
    ble     .Ladv_b
    ldr     lr, [r4, r1, lsl #2]
    mov     r2, lr, asr #16
    sub     r0, r0, r2
    ldr     r3, =erecip
    ldr     r3, [r3, r0, lsl #2]
    mov     lr, lr, lsl #16
    mov     r1, lr, asr #16
    mov     r12, r12, lsl #16
    rsb     r12, r1, r12, asr #16
    smull   r0, r9, r3, r12
    mov     r0, r0, lsr #8
    orr     r9, r0, r9, lsl #24     @ sb
    mov     r0, r5, lsl #4
    add     r0, r0, #8
    sub     r0, r0, r2
    smull   r3, r12, r9, r0
    mov     r3, r3, lsr #4
    orr     r3, r3, r12, lsl #28
    add     r8, r3, r1, lsl #12     @ xb
    b       .Lb_ok

.Lwall:                             @ tex_wall(back, xy, n, &xy[2n], colour)
    ldrb    r0, [r0, #3]
    and     r12, r12, #63
    add     r3, r2, r12, lsl #2
    push    {r0, lr}                @ (the colour is the fifth argument)
    mov     r0, r1
    mov     r1, r2
    mov     r2, r12
    bl      tex_wall
    pop     {r0, lr}
    bx      lr
    .ltorg
    .size raster, .-raster
