# Distant city surface colors

## Goal and evidence

The low-altitude city background uses flat sector quads. Its material fog
maps many different sectors to the same pale color, producing angular bright
patches. Existing camera replays reproduce their coverage; this change addresses
their color, without changing projection or hiding geometry.

A private prototype compared actual surface means and a modest fixed haze at
the same recorded poses. A 3:1 blend of surface color and the existing fog color
reduces the pale mismatch while preserving more visible terrain variation than
the old material fog. The decision still requires actual GBA and PS1 captures.

## Design

At world build time, average the visible top textures in each 8-by-8 sector.
Use a valid `dtex` entry before `ctex`, so the higher deck is represented. Tile
ID 0 is an assigned opaque texture, distinct from missing sentinel 0xffff.
Include palette-index-0 texels within an assigned tile in the RGB average,
consistent with the existing distant planet texture builder. Normalize the
original water marker 0x311 to the real water image at 0x317, whose image lives
outside the normal tile bank. Ignore cells with neither valid texture; if no
valid cells remain, retain the legacy fallback.

Sum RGB5 channels over all 1024 texels of each available tile. Equal tile size
gives equal cell-area weighting. For summed RGB `S` and total texel count `n`,
select palette index 1..255 minimizing `3*dr^2 + 4*dg^2 + 2*db^2`, where
`d = palette_rgb * (4*n) - (3*S + n*(22,26,30))`. Use the first index on ties.
This is a deterministic 25-percent haze blend with one final quantization.

Store the index in byte 1 of each existing four-byte far-sector record:
`u8 material, u8 color, s16 average_height`. Keep color zero for road/empty
sectors, for unavailable samples, and for non-Merge builds. Zero means the
existing material/fog path. The runtime passes the complete first u16 to
`draw_far`; Merge uses a nonzero high byte as an existing raw-palette color
(`0x100 | index`). Standalone and legacy world data retain their old behavior.

## Constraints and acceptance

- Keep every sector's material, average height, geometry, selection, culling,
  texture, collision, draw distance, and all other world bytes unchanged.
- Keep all 303 missions and 11 worlds. Do not change palettes, fog tables,
  planet mesh, options, saves, or original-game behavior.
- Add no runtime storage, no per-frame texture averaging, and no data-pack
  growth. GBA keep headroom must remain at least 900 bytes. PS1 native stack
  remains 12288 bytes and cache remains 48 pages.
- The same world generator and renderer source serve GBA and native PS1.
- No ROM bytes, extracted assets, screenshots, saves, translated game code,
  emulator cores, or firmware belong in Git.
- ROM-free behavior tests cover top-surface selection, water, tile/index 0,
  invalid/empty surfaces, sector orientation, RGB averaging/quantization, and
  the raw-color/legacy/standalone render paths.
- Private owner-input proof must show that only the reserved bytes changed
  across all 11 embedded SFW4 worlds. The older compact PS1 SF3M pack drops far
  records and must remain byte-identical; do not relax its existing hash gate.
- Actual matched-camera GBA and PS1 captures must demonstrate the result and
  check for flicker. Desktop emulator tests do not establish Android/hardware
  acceptance or complete the still-open planet performance work.

This reversible visual improvement is covered by the user's request to keep
improving world rendering. Publish a small unmerged draft PR after validation.
