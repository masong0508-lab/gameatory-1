# Shared world polish and native GBA acceptance

## Intent

Continue the owner's request for playable, coherent world rendering and more
options while preserving all accumulated content. The accepted starting point
is `bab491d6e36d9e670eaf43f4de957a94e212404f`, the complete PR 50–55 stack.
The native GBA build contains that stack, but its preceding release evidence
was predominantly PS1. Establish an actual native GBA baseline and deliver a
fresh GBA cartridge plus a matching rebuilt PS1 disc for the shared changes.

## Approach and implementation decisions

Use the shared engine rather than maintaining divergent GBA gameplay changes.
Restore the previously reviewed tree-detail and station-HUD work (old PR 27 and
28), adapting the former to coexist with Auto retrieval. Directly reusing the
old two-bit allocation would corrupt that option. Store tree detail in two
currently reserved bits, with a virtual menu row, so existing mutable objects
and packed payload sizes do not grow. Normal detail remains the default.

The old PR 27 Simple encoding and current Auto retrieval Off encoding are
identical. No automatic migration can distinguish them. Preserve the current
release meaning, document the ambiguity, and retain other old values where
they have an unambiguous representation.

For rendering, preserve the exact clipping results. Compare the existing BIOS
division and the renderer's reciprocal helper on their actual normalized
domain. Reuse the reciprocal algorithm for GBA when exact equivalence is
established; use the existing PS1 platform conditional for its efficient native
division. A blanket algorithm substitution on both targets is rejected because
the PS1 already has a hardware divider. Lower detail by default is rejected:
textures, buildings and view distance must remain intact.

## Constraints

- Preserve all 303 current mission records, eleven world packs, music policy,
  wrap behavior and saved Auto retrieval choice.
- No song 3, flashing palette effects, or proprietary content in GitHub.
- Keep default visuals unchanged by the optimization and tree-detail option.
- Maintain at least 900 bytes of GBA keep headroom after reserve and margin.
- Rebuild the PS1 from its exact updated guest; do not reuse stale translations.
- Desktop mGBA/SwanStation/Beetle evidence is emulator-only. Do not claim Pizza
  Boy A, DuckStation Android or physical-console acceptance.
- Existing STAR COAST hooks are not a complete authored world. This pass does
  not rename another map or substitute unrelated content for STAR COAST.

## Acceptance

Pin old/current settings byte fixtures and all new tree/retrieval combinations.
Exercise station modal suppression and ordinary HUD visibility. Compare ordered
planet polygons and resource bounds against the previous implementation,
including clipped/enclosing footprints and integer edge cases. Run the required
source gates, exact guest/native/image checks, actual native GBA controller
flows and matching PS1 runtime smoke/flicker checks. Report rendered frames per
emulated second separately from simulation clocks and host execution speed.
