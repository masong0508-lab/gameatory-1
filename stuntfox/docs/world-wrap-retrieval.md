# Map wrapping and player retrieval

The playable area now repeats across Payback's two-cell safety border. A player
crossing one edge appears at the corresponding opposite edge, keeping the
crossing overshoot, altitude, heading and momentum. This covers ordinary walking,
the car, the Arwing, swimming, space walking, the player's ragdoll and the abandoned
ship. Orbital rocks, mission gates, medals and enemy home positions stay reachable
inside that repeating area.

## Controls

In **Game options**, select **Auto retrieval**. Right selects **Off**; left selects
**On**. A restores the default, **On**. Hold **SELECT** for a manual retrieval when
floating, ragdolling or stuck after leaving a damaged vehicle. Manual recovery
continues to work with automatic retrieval disabled.

With **Off**, floating without a pack or far from the ship does not automatically
summon or replace the ship. A player ragdoll is not towed to shore, forced to get up
or removed solely for exceeding its recovery timer. A pending automatic get-up or
ship approach is cancelled. A flooded vehicle does not eject its driver solely
because the automatic rescue timeout elapsed.

Natural gravity, collisions and settling still apply. Ordinary death and respawn
remain owned by Payback. Explicit player recovery remains available. Invalid
or dead player records are still cleaned up; disabling retrieval does not make
them safe to access.

## Persistence and compatibility

Old saves default to **On**. Off uses the previously reserved bit 30 of the fourth
packed settings word. Existing option positions, campaign progress and save
layout remain intact. The option persists through the game's existing settings
save path; opening and closing a menu by itself is not a memory-card save.

No mutable global storage was added. Existing settings, space-walk and ragdoll
objects retain their sizes. Automatic/manual ship-call provenance shares unused
bits of the existing call byte.

## Boundary contract

The wrapping interval is `[2 * CELL, 126 * CELL)` on x and z, a span of 124 cells.
The upper edge is exclusive. World units, 8-bit fractional physics coordinates
and Payback's half-unit positions use the same modulo definition. Taking the
remainder before applying the origin avoids signed overflow at extreme inputs.
The y coordinate is unchanged.

A Payback entity's two historical positions are rebased at a crossing. This
prevents the collision code from treating a seam translation as a sweep through
all intervening buildings. Ordinary moves retain their previous history.
Player ragdolls translate their shared origin before collision checks, preserving
the local current and previous joint coordinates that encode their momentum.
Nearest-shore recovery and space-walk navigation use shortest wrapped distances.

This provides actual player/map warping. The current renderer does not duplicate
the entire city across the seam, and some projectile and line-of-sight paths
still use local coordinates. Continuous combat across both sides of the seam is
not an acceptance claim. A future streamed STAR COAST world must define its own
logical boundary rather than wrapping each streaming window independently.

## Verification

`tests/build/test_world_wrap.py` compiles the actual boundary and Payback record
functions. It checks signed extremes, all supported fractional formats, repeated
crossings, all eight car edge/corner directions, whole-car state preservation and
both collision history samples.

`tests/physics/test_retrieval.py` exercises the actual walker and ragdoll code
under address/undefined-behavior sanitizers, including Off/On timeout behavior,
manual override, pending automatic calls, body expiry and seam crossings.
`tests/physics/test_merge_retrieval.py` extracts the production merge recovery
functions to test dry/wet/manual recovery, failed vehicle exits, pending get-up,
flooded vehicles, death/respawn ownership and shortest-way shore towing.
`tests/save/progress.py` verifies default behavior, the reserved bit, old saves,
reset and preservation of the other settings/progress fields.

Host tests are separate from controller-driven emulator acceptance. Build and
emulator reports must name the exact guest ROM, PS1 executable and matching ELF.
