# Planet seams and PS1 interpreter continuation

Baseline: `8d127715a8df2b206f2842e9f3414acd2852b2b9` (PR 59).

## Spec

Close the reproduced internal cracks in the high-altitude planet map on GBA
and PS1. Adjacent terrain must use the same projected boundary vertices.
Keep the existing world data, palette classes, merged-rectangle haze choice,
clouds, horizon clipping and detailed city rendering. Measure the geometry
and runtime cost against the exact baseline before accepting the change.

Separately evaluate the PS1 interpreter's per-instruction immediate-value
tracking loop. Preserve every interpreter result and provenance rule while
reducing work for sparse register masks. Retain this experiment only
if matched native-frame measurements support it and memory guards pass.

The low-altitude detailed-city bands, pause CD thrashing, and fully authored
STAR COAST are separate unresolved work. This pass does not claim to fix them.

## Global Constraints

- No ROMs, extracted assets, translations, discs, BIOS, emulator cores,
  saves, or game screenshots in Git.
- Preserve all 303 missions, 11 worldpacks, textures, default detail,
  buildings, view distance, and the excluded-song zero region.
- No added persistent GBA/PS1 state for these changes. Temporary renderer
  scratch use must fit the existing pool; all linked memory guards stay on.
- GBA keep headroom must remain at least 900 bytes. PS1 stack stays 12288
  bytes and all runtime/native placement regions must fit.
- Measure native page flips per emulated second, with the same emulator,
  options, media type, camera/scene and input route in each comparison.
- Report finite flicker checks and emulator-only acceptance honestly;
  Android, physical hardware, and retail BIOS are not available here.
- Work on named branches; push source and draft PRs, leave them unmerged.

## Task 1: Conforming planet map and reusable horizon

Files: `stuntfox/src/planet.c`, focused tests under
`stuntfox/tests/build/`. Do not edit generated tables or citydraw.c.

1. Run `python stuntfox/tests/build/test_planet_horizon.py` from the checkout
   root. Its merged-rectangle regression covers the three synthetic neighbors
   at altitude 35000 in both GBA and PS1 projection paths. The original
   diagnostic capture of the baseline gap is private evidence.
2. Draw high-altitude merged map rectangles in aligned 16-cell lattice
   quads. Compute the original merged rectangle's color/haze once and retain
   it for every subcell. Keep conservative whole-rectangle rejection and
   per-cell clipping/culling. Preserve the lower-altitude path.
3. Build the identical 24-vertex horizon ring lazily in frame scratch.
   High-altitude patches cache it once beside their nine grid lines. Low
   patches use the original per-footprint ring to retain their 17 grid lines. Retain both clipping work buffers, never alias the
   immutable ring to a buffer being written. Include an output-equivalence
   regression for consecutive horizon footprints and no extra persistent RAM.
4. Run the focused planet tests with GCC and Clang, existing repository
   source gates, and compile both ARM and PS1 configurations. Report measured
   scratch growth, geometry counts, and all failures. Runtime acceptance is
   owned by the controller after a fresh cartridge/native build.

## Task 2: Bounded interpreter provenance validation

Files: `ps1/stage19/interp/interp.c`, focused ROM-free tests in `ps1/tests/`.

1. Add a host differential harness around the production interpreter which
   exercises all 32768 live provenance masks with unchanged/changed register
   patterns, ARM/Thumb instructions, same-value writes, new immediate values,
   and nested interpreter runs. Test behavioral semantics, not source text.
2. Replace only the old live-mask position walk in `interp_step` with a
   compact scan that skips empty register groups. Keep active-bit guards
   and clear only value mismatches in a local mask. Preserve `ip_knew`
   processing and nested save/restore semantics, with zero added data/BSS.
3. Compile with the actual MIPS-I runtime flags and record code/BSS delta.
   Run interpreter and repository source gates. No runtime speed claim based
   on a host timing or instruction-count proxy; controller owns matched A/B.
4. If linked placement fails or runtime has no defensible benefit, keep the
   experiment/evidence privately and exclude it from the delivery branch.

The original four-group full-unroll experiment added 784 bytes and overflowed
the existing KPLAN diagnostic layout by 324 bytes. It is retained privately
as a rejected candidate. The source gates and diagnostic layouts stay intact.
Fresh stock observations found live masks concentrated in r0–r7, supporting
the compact empty-group skip instead. This revision follows the measured
memory and workload evidence; the same native runtime acceptance still applies.

## Task 3: Recover GBA projection time with exact arithmetic

Exact matched GBA measurements at an altitude of 35000 showed `f6cfb8a`
was 7.07% slower at nadir and 12.08% slower at the tilted horizon than
`8d12771`. Keep the corrected, conforming mesh from Task 1 and reduce repeated
camera-space projection work.

The first experiment reused projected lattice vertices that survived clipping.
It increased world-render cycles in both matched GBA scenes. It delivered 188
instead of 184 nadir flips and 169 instead of 182 tilted-horizon flips. Its
324-byte reservation also reduced later foreground capacity from 33 to 17
quads in the tight-pool review fixture. The experiment is rejected and its
cache removed. Keep a regression that fills the remaining pool with ordinary
foreground quads after the planet under the same starting capacity.

1. In the merged GBA renderer, multiply the reciprocal by the focal scale
   once per ordinary polygon vertex when the focal length is 0 through 255.
   The unsigned product fits 32 bits. Keep the existing signed products for
   other focal lengths and the existing projection on PS1 and standalone GBA.
   Keep the same shift, clamp and clip order. Consume no additional scratch
   or persistent memory.
2. Compare ordered output across all focal lengths from 0 through 255 and
   include signed coordinates, near and far depths, clipping intersections,
   and focal lengths outside the fast path. Run the focused GCC and Clang tests
   and ROM-free source gates. Verify the original IWRAM, polygon-pool and
   memguard limits and check that the B3 native module is byte-identical.
3. Measure native flips and world-render cycles in the same GBA scenes
   with a fresh build before accepting a runtime change.

## Controller integration and acceptance

- Independently review each task; publish small stacked draft PRs only after
  source verification. Build from clean exact committed snapshots.
- Regenerate GBA, translations, native PS1 and disc integrity evidence from
  the owner's inputs. Preserve exact baseline files separately.
- Run serial emulator sessions: GBA planet/city comparison, PS1 stock and
  accelerated matched scenes, Beetle power-on/level, and affected regressions.
- Compare native frame rates, game clocks, page reads, pixels and flicker;
  do not compare raw savestates across relocated builds.
- Save expensive build/evidence checkpoints and provide an updated package
  only after its own acceptance and content-integrity checks.
