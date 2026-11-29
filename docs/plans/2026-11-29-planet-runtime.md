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

1. Start from the ROM-free reproduction in
   `/workspace/scratch/4df31ed0b698/work_20261129/planet_diagnosis/seam_regression.py`.
   Add a production-renderer regression for the three synthetic neighboring
   rectangles at altitude 35000; verify that the baseline leaves the sampled
   interior gap and that both GBA and PS1 projection paths are exercised.
2. Draw high-altitude merged map rectangles in aligned 16-cell lattice
   quads. Compute the original merged rectangle's color/haze once and retain
   it for every subcell. Keep conservative whole-rectangle rejection and
   per-cell clipping/culling. Preserve the lower-altitude path.
3. Build the identical 24-vertex horizon ring at most once per patch, lazily,
   in frame scratch. Retain both clipping work buffers, never alias the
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

## Task 3: Reuse high-altitude lattice projections after camera clipping

Exact matched GBA measurements at an altitude of 35000 showed `f6cfb8a`
was 7.07% slower at nadir and 12.08% slower at the tilted horizon than
`8d12771`. Keep the corrected, conforming mesh from Task 1 and reduce repeated
camera-space projection work. Limit changes to `stuntfox/src/planet.c`,
`stuntfox/src/render.c`, `stuntfox/src/render.h` and focused planet tests.

1. Use up to 324 bytes of existing frame scratch to hold the 81 projected
   lattice slots for one high-altitude patch. When scratch is unavailable,
   use the existing ordinary polygon path. Add no persistent state.
2. Carry the four original corner tags through the existing camera clip
   loop in the cached path. Use the same projection for new intersections
   and keep ordinary polygons free of tag handling. Keep the horizon
   geometry, rectangle color and haze, lower-altitude output and draw order.
3. Keep the B3 guest-to-native cache availability call once per patch.
   The native PS1 renderer returns null, so it uses its current ordinary
   polygon path without allocating extra scratch or converting the planet
   module to native code. Validate placement with a fresh B3 build.
4. Test ordered geometry, camera clipping and scratch fallback in both
   arithmetic configurations with GCC and Clang. Verify a broken tag or
   cache index fails, then run the ROM-free source gates. The controller
   owns fresh build and matched GBA native-frame acceptance.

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
