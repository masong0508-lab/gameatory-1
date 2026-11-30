# Station notification layout

## Goal

Closing the station's campaign Save or Show Code panel must leave both the
result notification and the nearby interaction prompt readable. Existing
captures show the campaign toast at y=124 painting over the prompt at y=128.

## Design

Use the existing bottom notification row at y=142 while the station is active.
The campaign owns that row while its notification is live; station news and
the no-nearby-object help line yield the row temporarily. Nearby interaction
prompts, room labels, terminal help, and dialogue footers remain visible.
Outside the station, the campaign toast keeps its existing y=124 placement.
The campaign modal keeps its existing internal layout.

Expose `int cp_note_visible(void)` from campaign.h as the single predicate for
the existing message pointer and expiry tick. Do not introduce state, extend
timers, or change saves. The existing campaign signature's note-live bit must
continue to invalidate both station display pages at expiry. Mix the station's
own news-liveness bit separately so the two changes cannot cancel when one
draw observes both expiries.

## Constraints and acceptance

- The shared source must build for GBA and PS1.
- Keep GBA memguard headroom at least 900 bytes; keep the PS1 12288-byte native
  stack and 48-page cache unchanged.
- Preserve all 303 missions and 11 worlds, assets, inputs, and save formats.
- No ROM bytes, extracted assets, screenshots, saves, translated game code,
  emulator cores, or firmware belong in Git.
- Exercise the actual campaign controller and station HUD. Save/Show Code
  close, last live tick, exact expiry, modal, pause, terminal, dialogue, station
  news, and no-nearby help must obey the row ownership above.
- Fresh actual GBA/PS1 builds and focused emulator checks follow source review.
  Desktop emulator evidence does not establish Android or hardware acceptance.

The user's continuing improvement request authorizes this reversible layout
choice. Source is published as a small draft PR, unmerged, for review.
