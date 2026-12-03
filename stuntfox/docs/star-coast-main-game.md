# Star Coast in the main game

## Play the waterfront

The warehouse district from the standalone STAR COAST world is connected to
the existing road network in Desert Deathmatch, chapter eight. From the
island's north road, cross the causeway and turn east or west at the quay.
Both lanes lead back to the island. The station briefing and the ground-level
arrival banner identify the district. Payback uses the same coast geometry
for collision and traffic that Star-FlyBack uses for rendering.

| Platform | Open | Enter or leave a car | Drive |
| --- | --- | --- | --- |
| GBA | The 16 MiB original-music or 32 MiB remix `.gba` | L beside a car | A to accelerate, B to brake, D-pad to steer |
| PlayStation | The `.chd`, or the `.cue` with its `.bin` alongside | L1 beside a car | Cross to accelerate, Circle to brake, D-pad to steer |

Both GBA editions include the same 303 campaign missions. The separate
`Star-Coast.gba` preview opens the full standalone waterfront. To visit
the integrated district from a campaign save, open Desert Deathmatch.
On GBA, import your existing battery save with the emulator's save manager.
On PS1, attach the memory card containing the profile to port 1 and load
the profile from the game menu.

## City rendering and collision

The city builder reads shoreline faces and slopes from the European GBA
cartridge. The optional Amiga maps supply water, bridge and lower-road
materials for the four matching cities. Desert Deathmatch uses its GBA
geometry and the authored STAR COAST extension. The water renderer uses
the cartridge's reflection and wave displacement.

The lower road and upper deck each have their own surface and clearance.
The chase and first-person cameras check the path from the player to the
camera under low roofs. Flight projectiles check the cells and moving
hulls crossed between updates, allowing a deck or railing to stop a shot
before it reaches a target behind it.

## Stock emulator settings

Use 100% speed on GBA and PS1. Leave the PlayStation CPU and the CD read
and seek settings at their defaults. With those settings the mission clock
counts about 30 ticks per second. Drawing a new 3D view takes longer,
especially while driving on PS1.

| Tested build | Freedom City, walk / drive | Desert Deathmatch, walk / drive |
| --- | --- | --- |
| GBA original music, mGBA | 17.67 / 13.44 fps | 21.65 / 17.92 fps |
| GBA remixes, mGBA | 20.66 / 15.68 fps | 22.15 / 18.42 fps |
| PS1, SwanStation | 2.29 / 0.75 fps | 2.69 / 1.54 fps |

These November 30 measurements used the `c72f026` cartridge and the
`0e46339` native PS1 runtime. They count new 3D pictures over the same
walking and driving routes. Desktop emulator checks also covered crossing
the quay and returning, both sides of an underpass, projectile hits and
misses, and cold-loading a saved profile. Pizza Boy A, DuckStation on
Android and physical hardware remain unverified.

## December 3 waterfront checks

On the full-music Fox Station build, both the pedestrian and saloon reached the quay
from the retained island road and returned under controller input. In Freedom City, both passed beneath the low road and stopped when
aimed into its support. Seven shots tested direct hits, near misses, cover
from walls and the roof, and a bolt crossing the Arwing between updates.

Measurements on the December 3 Fox Station releases counted complete 3D
pictures with the emulator at 100% speed and the PS1 drive at normal speed.
Each cell gives walking / driving FPS on the same starting street.

| Build | Freedom City | Desert Deathmatch |
| --- | --- | --- |
| GBA full music, mGBA | 17.92 / 14.43 | 18.67 / 17.92 |
| PS1, SwanStation | 2.44 / 1.05 | 3.24 / 2.54 |

The PS1 mission clock measured 29.0–30.2 ticks/s on these routes. The
low city picture rate is still visible, particularly when driving in
Freedom City.

At the Freedom City quay, the gray rectangle on the far bank is the city's
outer wall. The original GBA map assigns it the same masonry tile across
eight adjoining cells. The texture is visible up close. At the reported
viewpoint the wall is about 8,358 units from the camera, beyond the
5,000-unit wall texture cutoff. In a 240-refresh stock mGBA comparison,
the released renderer presented 121 frames. Two attempts to keep the
distant masonry visible presented 93 and 83. The current release still
shows the flat wall at that distance. Broad daylight sky bands remain
visible from the water.

## Reserved streaming chapter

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

## Future work for a streamed world

1. Extend the authored standalone STAR COAST world beyond its current
   128-by-128 window, preserving its geography and long road borders.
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

## Streaming gateway test coverage

The ROM-free mission tests cover unavailable, accepted, failed, and unknown
provider outcomes, one request per attempt, pause, retries, blocked rewards,
debug stepping, and autopilot. Existing VM golden traces, campaign ending,
and save tests cover the fallback game behavior. The playable map 6
district and its emulator checks are described above.

A future streamed chapter needs ordinary controller travel into the coast and back,
walking/driving/flight across window boundaries, collision and road
continuity, station return, pause, death/retry, and save/load on both sides.
Run the existing memory/build checks and flicker checks, then verify the GBA
build on Pizza Boy A and the PS1 build on DuckStation for Android. Keep all
ROM-derived content and private build artifacts outside the repository.
