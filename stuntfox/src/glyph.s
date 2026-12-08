@ One letter of draw2d.c's text by hand (ARM, IWRAM): text is drawn every frame, and in the hangar
@ and in space there is a lot of it (a hundred letters a frame in the hangar's menu). The same pixels
@ as draw2d.c's glyph_ref, a pair at a time: VRAM takes halfwords.
    .syntax unified
    .section .iwram4, "ax"
    .arm

@ void glyph(u8 *at, const u32 *g, const u32 *lut)
@ at: the letter's top left pixel, all of the letter on the page. g: its 8 rows (a nibble a pixel, first
@ pixel lowest: 0 none, 1 ink, 2 shadow). lut: by a pair's two nibbles as they lie (first | second << 4,
@ so 1 to 0x22), the halfword's bytes, and in its top half the bytes the pair leaves as they were.

    .macro PAIR sh
    .if \sh
    ands    r4, r8, r5, lsr #\sh
    .else
    ands    r4, r5, r8
    .endif
    beq     2f                      @ (neither pixel)
    ldr     r7, [r2, r4, lsl #2]
    ldrh    lr, [r0, #\sh / 4]
    and     lr, lr, r7, lsr #16
    orr     lr, lr, r7
    strh    lr, [r0, #\sh / 4]
2:
    .endm

    .global glyph
    .type glyph, %function
glyph:
    push    {r4-r8, lr}
    and     r3, r0, #1
    bic     r0, r0, #1
    mov     r8, #0x33               @ (both nibbles of a pair: the font has 0, 1 and 2)
    mov     r12, #8
1:  ldr     r5, [r1], #4
    cmp     r3, #0
    bne     .Lodd
.Lpairs:
    PAIR    0
    PAIR    8
    PAIR    16
    PAIR    24
    add     r0, r0, #240
    subs    r12, r12, #1
    bne     1b
    pop     {r4-r8, lr}
    bx      lr
.Lodd:                              @ an odd start: the first pixel is a high byte, the last a fifth halfword's low byte
    movs    r6, r5, lsr #28
    mov     r5, r5, lsl #4
    ldrne   r7, [r2, r6, lsl #2]
    ldrhne  lr, [r0, #8]
    andne   lr, lr, r7, lsr #16
    orrne   lr, lr, r7
    strhne  lr, [r0, #8]
    b       .Lpairs
    .size glyph, .-glyph
