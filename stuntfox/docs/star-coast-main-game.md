# Star Coast in the main game

## Current implementation

The warehouse district from the standalone STAR COAST world is connected to
the existing road network in Desert Deathmatch, chapter eight. From the
island's north road, cross the causeway and turn east or west at the quay.
Both lanes lead back to the island. The station briefing and the ground-level
arrival banner identify the district. Payback uses the same coast geometry
for collision and traffic that Star-FlyBack uses for rendering.

The campaign still reserves its twelfth chapter (`map=11`, `CH_RESERVED`)
for the larger streaming world. The final act of Isla Nublar executes
`GATEWAY 0` before finishing. Its weak `bigmap_enter()` provider reports
unavailable and leaves the stage-2 ending intact. The intra-city causeway
uses the existing map 6 and save slots, independently of that future gateway.

## Gateway contract

`stage2.h` names the results of `bigmap_enter(arg)`:

| Result | Mission VM behavior |
| --- | --- |
| `BIGMAP_UNAVAILABLE` (0) | Continue the existing stage-2 ending when no provider is linked. |
| `BIGMAP_ACCEPTED` (1) | The provider accepted the request; continue to the next objective. |
| `BIGMAP_FAILED` (-1), or any unknown value | Fail this attempt through normal mission recovery, without running later objectives or paying completion rewards. |

The VM calls the provider once when the objective begins and retains its
answer in the objective's existing scratch state. Pause, later objectives,
and failure recovery do not submit another request. A new mission attempt
submits a new request. Debug stepping and autopilot cannot turn rejection
into success. Gateways are sequential objectives; the content validator
excludes them from objective groups.

Acceptance is an acknowledgment, not a world load. A provider must not change
the current world, replace mission data, or re-enter the VM from this call:
the caller still owns pointers to the current mission. A future provider
needs a queued transition with cancellation and a safe commit point after
mission completion. The current code supplies no such provider or queue.

## Requirements for a playable integration

1. Recover or implement the actual authored Star Coast world builder and
   content. Keep the coherent geography and long road borders requested in
   `AGENTS.md`; do not substitute existing cities for that world.
2. Define a destination record with the logical world identifier, the actual
   loadable level/window identifier, spawn coordinates, heading, and return
   destination. Validate the destination before accepting the request. A
   logical chapter number must not be passed directly to Payback's loader:
   its level-grid table has eleven entries.
3. Implement the live world window and coordinate conversion. Payback and
   `world.h` currently use a 128-by-128 grid. A moving window must keep the
   visible geometry, collision, roads, entities, mission places, station,
   and minimap consistent. Update map recognition in `merge.c` too: an
   unrecognized grid currently falls back to Payback's renderer and releases
   the Stunt Fox memory. The reserved streaming range and headroom in
   `memmap.txt` remain memory limits to satisfy.
4. Connect the accepted transition to campaign completion and station travel
   at a safe game-loop boundary, with a return route. The current final-act
   handler deliberately opens the stage-2 epilogue. Keep chapter 11 reserved
   until its real destination works. Put finale/unlock side effects after
   gateway acceptance: the current `m10.sfm` sets `FLAG_FINALE` before the
   gateway, so a future rejected entry would otherwise have already set it.
5. Generate the matching worlds, collision data, signatures, and planet and
   station tables. `build.py`, `world.h`, `planet.c`, and `space.c` currently
   cover eleven maps. Simply increasing their counts does not add a valid
   level, spawn points, or a streaming world.
6. Preserve save compatibility before enabling the new chapter. The native
   `Prog` image already reserves twelve chapter slots and remains 260 bytes.
   The 16-letter password format stores only eleven completed chapters and
   rejects a current chapter of 11. Extending that format needs an explicit
   backward-compatible encoding and tests; this gateway change does not
   alter save data or chapter indices.
7. Rebuild the merged GBA ROM, its ELF, and all generated tables together.
   PS1 `natbuild.py` reads ROM-symbol addresses and pins variables from that
   exact GBA ELF. Mission code is currently guest-interpreted in the B3
   default profile, so rebuilding only the native PS1 renderer does not put
   this gateway change on a disc. Check the 16 MiB merged-disc limit and
   translation exclusion ranges before regenerating the PS1 translation,
   native module, page caches, and disc.

## Validation boundary

The ROM-free mission tests cover unavailable, accepted, failed, and unknown
provider outcomes, one request per attempt, pause, retries, blocked rewards,
debug stepping, and autopilot. Existing VM golden traces, campaign ending,
and save tests cover the fallback game behavior. These checks do not test a
Star Coast world or establish emulator performance.

A real integration needs ordinary controller travel into the coast and back,
walking/driving/flight across window boundaries, collision and road
continuity, station return, pause, death/retry, and save/load on both sides.
Run the existing memory/build checks and flicker checks, then verify the GBA
build on Pizza Boy A and the PS1 build on DuckStation for Android. Keep all
ROM-derived content and private build artifacts outside the repository.
