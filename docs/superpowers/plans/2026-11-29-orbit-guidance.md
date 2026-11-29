# Orbit Guidance Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development for the
> implementation and an independent review before publication.

**Goal:** Prevent a one-time docking ticker hint from being queued after the
flight HUD has already shown that instruction.

**Architecture:** Return an actual-draw indication from `sg_hud` and consume it
at the existing merge caller before `news_send`. Reuse the current hint bits;
add no mutable state or save fields.

**Tech Stack:** C, ARM7TDMI, native R3000A, Python host regression harnesses.

**Spec:** `docs/superpowers/specs/2026-11-29-orbit-guidance-design.md`

## Constraints and Review Focus

- Preserve all game content, settings encodings and save sizes.
- Textures, building visibility and default detail remain unchanged.
- Only actually drawn docking guidance acknowledges H_SPACE.
- Mission/boss/job ownership and early HUD exits must return false.
- Unrelated pending hints and original-game ticker messages remain intact.
- No new mutable symbols; retain GBA headroom of at least 900 bytes and native
  PS1 placement guards.

## Task 1: Actual HUD acknowledgement

**Files:** `stuntfox/src/spacegame.c`, `spacegame.h`, `merge.c` and
`stuntfox/tests/build/test_space_guidance.py`.

**Interface:** `int sg_hud(const Ship *s)` returns 1 only after drawing the
default docking line; all other completed/early-return paths return 0.

- [x] Add a failing production-body regression for default high-altitude HUD,
  low altitude, job/boss text, mission-owned line, docked/docking/dead and NOHUD.
- [x] Change the HUD return contract and consume it in the actual merge draw
  path, setting H_SPACE's existing told bit and cancelling only that pending hint.
- [x] Verify the original production behavior fails the duplicate-hint check;
  verify the changed behavior and unrelated pending hints pass.
- [x] Run focused host/ARM checks and independently review the small diff.
- [x] Isolate both swimming lessons in unused bits of the existing hint byte;
  verify independence from docking and camera help in both directions.

## Task 2: Rebuild and acceptance

- [ ] Run the full source gates against the owner ROM; freeze the source.
- [ ] Rebuild GBA and native PS1 from that exact revision, preserving all 303
  missions, eleven world packs and the original soundtrack.
- [ ] Verify both ports' controls, settings, saves, COMMS and changed HUD path;
  record exact identities and disclose assisted fixtures.
- [ ] Save each completed build/evidence checkpoint before further heavy work.
- [ ] Verify full-audio CHD roundtrip and actual final-container cold boot, then
  produce the ROM package, notes, checksums and source review results.
