@ MERGE build only: where Payback's calls now go.

    .syntax unified
    .thumb

@ In place of Payback's keypad reader (the bl at 0x0800e9a8): it runs the reader, then lets
@ sf_keys (merge.c) change what Payback sees.
    .section .text.sf_keyhook, "ax"
    .global sf_keyhook
    .thumb_func
sf_keyhook:
    push {r0, r4, lr}
    ldr r4, =0x08072f69
    bl 1f
    str r0, [sp]
    bl sf_keys
    pop {r0, r4}
    pop {r1}
    bx r1
1:  bx r4
    .pool

@ In place of its world renderer (build.py MERGE_CALLS), with that renderer's 8 arguments: sf_draw
@ (merge.c) draws the frame, or says Payback is to; then its renderer is jumped to with the
@ registers and stack it was called with, so it runs no deeper than in Payback alone.
    .section .text.sf_frame, "ax"
    .global sf_frame
    .thumb_func
sf_frame:
    push {r0-r4, lr}
    ldr r0, [sp, #36]              @ the view, the last of the 4 arguments on the stack
    bl sf_draw
    cmp r0, #0
    bne 2f
    ldr r0, [sp, #20]
    mov lr, r0
    ldr r4, =0x0800adad            @ (build.py MERGE_RENDERER)
    mov ip, r4
    pop {r0-r4}
    add sp, #4
    bx ip
2:  pop {r0-r4, pc}
    .pool

@ In place of Payback's cap on the people and traffic it adds (at 0x080039fc, 0x08003b20, 0x08003b98:
@ the list's last index under min(0x02001dfc + 8, 20)): that cap, moved by GAME SETTINGS'
@ traffic (traffic_add, 8 = as it was; anything past 20, as in memory not ours yet, counts as 8),
@ and 0 while the byte after it is set (merge.c: the player is in space, where nobody down there is
@ seen: nobody is added, and those there go as they always do).
@ Keeps r0 (the tries) and r2 (the count), returns the cap in r3, as the code it stands in for.
    .section .text.sf_hook_traffic, "ax"
    .global sf_hook_traffic
    .thumb_func
sf_hook_traffic:
    ldr r1, =0x02001dfc
    ldr r3, [r1]
    adds r3, #8
    cmp r3, #20
    ble 1f
    movs r3, #20
1:  ldr r1, =traffic_add
    ldrb r1, [r1]
    cmp r1, #20
    bls 2f
    movs r1, #8
2:  adds r3, r1
    subs r3, #8
    ldr r1, =traffic_add
    ldrb r1, [r1, #1]
    cmp r1, #0
    beq 3f
    movs r3, #0
3:  bx lr
    .pool

@ Payback's native actor step is capped at 19/120 s. A slower rendered frame
@ still advances the level's mission clock by the actual interval. Both
@ clocks retain the same 30 Hz phase; only the active level increment consumes
@ the difference. r10 holds full elapsed ticks, r7 is the 120 Hz frame start.
    .section .text.sf_hook_step_time, "ax"
    .global sf_hook_step_time
    .thumb_func
sf_hook_step_time:
    asrs r0, r2, #2
    str r0, [r5]
    mov r2, r10
    cmp r2, #0
    bmi 1f                         @ native divided timer restarted
    cmp r2, #19
    bls 1f
    lsls r1, r7, #30
    lsrs r1, r1, #30
    adds r2, r2, r1
    lsrs r2, r2, #2
    subs r2, r2, r0
    b 2f
1:  movs r2, #0
2:  ldr r1, =sf_clock_extra30
    str r2, [r1]
    bx lr
    .pool

    .section .text.sf_hook_level_time, "ax"
    .global sf_hook_level_time
    .thumb_func
sf_hook_level_time:
    ldr r0, [r5]                   @ current level clock
    ldr r3, [r1]                   @ bounded actor step
    cmp r0, #0
    beq 1f                         @ first update of a level has no prior interval
    push {r2}
    ldr r2, =sf_clock_extra30
    ldr r2, [r2]
    adds r3, r3, r2
    pop {r2}
1:  bx lr
    .pool

    .section .bss.sf_clock_extra30, "aw", %nobits
    .align 2
sf_clock_extra30:
    .space 4
