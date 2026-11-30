# Distant city colors implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Replace pale distant-city patches with stable colors derived from their map surfaces.

**Architecture:** Precompute one raw palette index per far sector into an existing
reserved byte. Keep the renderer's geometry and all content unchanged, with a
zero-byte legacy fallback and no runtime storage.

**Tech Stack:** Python world generator and unittest; shared C GBA/PS1 renderer.

**Spec:** `docs/superpowers/specs/2026-11-29-distant-city-colors.md`

## Global Constraints

- Keep every sector's material, average height, geometry, selection, culling, texture, collision, draw distance, and all other world bytes unchanged.
- Keep all 303 missions and 11 worlds. Do not change palettes, fog tables, planet mesh, options, saves, or original-game behavior.
- Add no runtime storage, no per-frame texture averaging, and no data-pack growth. GBA keep headroom must remain at least 900 bytes. PS1 native stack remains 12288 bytes and cache remains 48 pages.
- The same world generator and renderer source serve GBA and native PS1.
- No ROM bytes, extracted assets, screenshots, saves, translated game code, emulator cores, or firmware belong in Git.
- The controller owns emulator runs, owner-ROM builds, and source publication.

## Review Focus

- Decks and water must use their real visible top, including the separate water image.
- Assigned tile ID 0 and palette-index-0 texels must not be confused with missing 0xffff entries.
- One quantization of summed RGB must not turn into an average of palette indexes or rounded per-tile indexes.
- Sector order must remain x-major, with only the reserved color byte changed.
- Zero-color legacy data and non-Merge rendering must retain existing material/fog behavior.

### Task 1: Precompute and consume distant surface colors

**Files:**
- Add `stuntfox/tools/mkfar.py` for the focused build-time calculation.
- Modify `stuntfox/tools/mkworld.py` to populate the reserved byte for Merge worlds.
- Modify `stuntfox/src/citydraw.c` to consume it, and document the packed first u16 in `stuntfox/src/world.h`.
- Add `stuntfox/tests/build/test_far_colors.py`; reuse existing test utilities and conventions where useful.

**Interfaces and exact choices:**
- `mkfar.far_colours(rom, ctex, dtex)` returns 256 palette-index bytes in x-major order (`sx*16+sz`). `ctex` and `dtex` are the existing 128-by-128 x-major u16 tile tables.
- Use `mkpal.palette`, `FOG`, `TILE_BANK`, `TILE_IDS`, `TEX_WATER`, `WATER`, and `WATER_ID` for the existing constants. Do not alter them or import prototype code.
- A valid tile ID is `0 <= tid < TILE_IDS`. Prefer valid `dtex`, otherwise valid `ctex`; normalize WATER_ID to TEX_WATER. Cache each sampled tile's exact RGB channel sums, including zero-index texels. Tile dimensions are 32 by 32. Missing samples contribute no count; all-missing sectors return zero.
- For RGB sum S over n sampled texels, quantize `3*S+n*FOG` against palette channels scaled by `4*n`. Squared-error weights are (3,4,2), search indexes 1..255 in ascending order. Keep integer arithmetic until the final palette choice.
- `mkworld.build()` computes the color array only for Merge; keep zero colors in other builds. Only nonzero/non-road far materials receive the computed color. Pack each record as `<BBh` instead of `<Bxh`, preserving all existing material/height decisions.
- Keep `draw_far(int far, V3 p)` at two arguments to avoid an extra aggregate argument spill. Pass the complete first u16 record word. Its low byte is the material; nonzero high byte in Merge chooses raw color `0x100 | index`. Zero or non-Merge follows the existing material/light/fog path. Do not change polygon vertices or the road/empty skip conditions.

- [ ] Step 1: Read the named source and spec. The private prototype `/workspace/scratch/4df31ed0b698/work_20261129_next/far_city_prototype/REPORT.md` and images are design evidence, not production code to copy or emulator acceptance.
- [ ] Step 2: Add meaningful ROM-free failing tests for the exact surface-selection and arithmetic cases. Use synthetic palettes/texture bytes with hand-derived expected indexes, including a case where averaging palette indexes gives a wrong answer. Exercise production C for raw-color, zero fallback, and standalone behavior with unchanged polygon output; don't assert source strings.
- [ ] Step 3: Preserve expected RED evidence, then implement the small generator/helper/renderer changes. Keep bytes and record orientation explicit.
- [ ] Step 4: Run focused tests, then the repository ROM-free suite once under the restored toolchain and `ASAN_OPTIONS=detect_leaks=0` (container ptrace blocks LeakSanitizer). Record all gate results; controller later runs owner-ROM integration gates.
- [ ] Step 5: Self-review and commit only task paths/spec/plan. Write complete report with test evidence, exact commit, and any concern. Do not push or use emulators.

## Integration acceptance (controller)

Run the fresh candidate build after independent task review. Compare all 11
embedded worlds with the immutable a0 baseline using the private allowed-byte
audit and leave the compact SF3M exact-hash check in place. Inspect matched
low-altitude and takeover views on GBA and PS1, confirm unchanged coverage,
memory budgets, mission payload, and palette stability, and preserve outputs.
