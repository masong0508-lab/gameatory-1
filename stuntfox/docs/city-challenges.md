# City challenge additions

## Bounded design and implementation plan

Append two original optional challenges using the existing mission bytecode and
city geometry. The Freedom course follows connected city lanes over three legs;
the Little Chicago course links three flat rooftops to an orbital ascent and the
existing station. No campaign acts, map IDs, story flags, or existing route files
are replaced.

Implementation order:

1. Add a failing compiler/save-order test and a host fixture that runs the real
   mission VM, including completion, wrong mode, missed objectives, and failure.
2. Append authored places and missions in `gen/zz_city_additions.*`, after every
   existing generated file. Allocate stable mission IDs 301 and 302.
3. Validate all content against the player's atlas, run the host fixture, and
   confirm the generators still reproduce their existing files.
4. Rebuild the merged cartridge and downstream PS1 inputs when the owning agent
   declares the shared source ready. Source validation alone is not shipping
   evidence.

The save format records challenge completion by ordinal within each chapter.
The append-only load order preserves all 301 existing mission entries and IDs,
the five best-time slots, and existing story/medal bits. The additions occupy
Freedom challenge ordinal 9 and Little Chicago ordinal 10, within the existing
16-bit completion capacity and the content validator's 12-challenge limit.

The ROM-free fixture uses synthetic road and rooftop geometry. Actual-atlas
validation is a separate check and must not be described as emulator playtesting.

## The two routes

| Challenge | Map | Route | Time limit | Reward |
| --- | --- | --- | --- | --- |
| CROSSTOWN RELAY | Freedom City (0) | Three driving legs, 33 ordered checkpoints, 384 cells of connected lanes; returns to the starting district | 240 seconds | 350 credits, 45 score units |
| ROOFS TO ORBIT | Little Chicago (4) | Three landings at heights 9088, 7040 and 6784; explicit reboarding steps; eight transfer/ascent rings; ends with docking at the existing station | 180 seconds | 450 credits, 60 score units |

The road route uses the paired junction and turn lanes and has no sampled
undrivable cells. Checkpoints appear at every turn and at most 18 cells apart on
the straights. The skyline route uses broad flat pads, clear ring discs and clear
transfer segments. Its last gate is at cell (96, 102), height 30000, below the
runtime station returned by `space.c:station_at(4)`. The campaign's (90, 90)
hover metadata describes its orbital drop, not the station's position.
The geometry additions are the authored route and
visible guidance; the original city buildings and street geometry remain intact.

Time limits are deliberately generous author values, pending real-controller
playtesting. Host completion proves bytecode behavior and geometry validation;
it does not establish an achievable human best time or handheld performance.

## Preservation audit

Compared with commit `c09a095c5a78df259a77fa0b53d10e85d894fa5d`:

- 47 of the 48 pre-existing content files remain byte-for-byte identical.
- The remaining file, `ids.lock`, only adds IDs 301 and 302 and advances `next`
  from 301 to 303. Every prior ID and retired/auto-place entry is retained.
- All 301 prior resolved missions compare identically: titles, text, objectives,
  flags, places, radii, par times, rewards, and stable IDs.
- Every previous per-chapter mission-kind order is retained as a prefix; the
  two new challenges append to their own challenge lists.
- The shipped content blob grows from 36704 to 37752 bytes (+1048). Its global
  offsets and chapter counts change, so the entire blob is not byte-identical;
  the preservation comparison resolves references before comparing old content.

Every map still has six acts, six contracts, and six medals. Challenge counts are:

| Map | Before | After |
| --- | ---: | ---: |
| Freedom City (0) | 9 | 10 |
| Los Francos (1) | 9 | 9 |
| Corona (2) | 10 | 10 |
| Killing Zone (3) | 9 | 9 |
| Little Chicago (4) | 10 | 11 |
| Woods (5) | 9 | 9 |
| Desert Deathmatch (6) | 8 | 8 |
| Tank Warfare (7) | 10 | 10 |
| Big Track (8) | 10 | 10 |
| Real Park (9) | 10 | 10 |
| Isla Nublar (10) | 9 | 9 |

On 2026-11-29, all 60 fetched remote branches were checked for content, content
generator, world, arena, stunt-spot, and stage-two build changes absent from this
base. No additional unmerged content commits were found in those paths. This
does not claim that unrelated engine or PS1 work on those branches is merged.

## Validation

`tests/content/test_city_additions.py` first failed with the two challenges
absent, then passed with the authored additions. The actual mission compiler
and actual `src/mission.c` are exercised, not a replacement mission evaluator.
The host checks cover all three relay legs, ordered checkpoints, correct driving
mode, three settled roof landings, reboarding, eight rings, docking, rewards,
death/timeout failure, and cleanup that preserves the original level goal.

The complete content suite passes 69 tests with the real atlas cache, including
all content validators and unchanged deterministic generator output. The new
four-test suite also includes a ROM-free compiler/VM fixture and a frozen digest
of all 301 old mission IDs and per-chapter order. Target-emulator validation and
the final cartridge/disc identities belong in the build's delivery report.

The docking destination test also links the real `space.c` and checks the last
ring against `station_at(4)`. It first failed when the new route used the
campaign's drop coordinate, then passed after only the new ascent was corrected.
