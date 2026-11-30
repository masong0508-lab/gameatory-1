# Station notifications implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Keep campaign result messages and station interactions readable together.

**Architecture:** Reuse the station's bottom row for campaign notifications and
give it one owner at a time. A shared live-note predicate preserves the existing
expiry and display-page invalidation behavior.

**Tech Stack:** C, Python unittest, host C fixtures, ARM GBA and native PS1 builds.

**Spec:** `docs/superpowers/specs/2026-11-29-station-notifications.md`

## Global Constraints

- The shared source must build for GBA and PS1.
- Keep GBA memguard headroom at least 900 bytes; keep the PS1 12288-byte native stack and 48-page cache unchanged.
- Preserve all 303 missions and 11 worlds, assets, inputs, and save formats.
- No ROM bytes, extracted assets, screenshots, saves, translated game code, emulator cores, or firmware belong in Git.
- Do not change notification lifetimes, campaign inputs, or modal layouts.
- The controller owns emulator runs and integration builds; no emulator use by the task implementer.

## Review Focus

- Closing Save and Show Code must not hide the nearby interaction cue.
- A notification's last live tick and exact expiry must update the row and cache signature together.
- Both display pages must redraw when one draw observes both notifications expire.
- No-nearby help and station news must return when campaign row ownership ends.
- Terminal help and dialogue footers must remain unobscured.
- Nonstation gameplay, pause, and campaign modal behavior must remain intact.

### Task 1: Assign the station bottom row to the live campaign notification

**Files:**
- Modify `stuntfox/src/campaign.c`, `stuntfox/src/campaign.h`, `stuntfox/src/station.c`.
- Extend `stuntfox/tests/campaign/test_ending.py` and `stuntfox/tests/campaign/t_ending.c`; adjust the existing fixture only as needed to exercise production behavior.

**Interfaces:**
- Add `int cp_note_visible(void)` returning the existing `msg && s2f.ticks < msg_end` condition.
- For a closed campaign modal, `cp_hud()` draws its news at y=142 when `st_active()` and y=124 otherwise.
- `st_hud()` suppresses only its no-nearby help at y=142 and its own bottom news while `cp_note_visible()` is true. It retains near prompts at y=128, labels, title, credits, terminal help and dialogue.
- Use the shared predicate in existing campaign HUD/signature sites where it expresses the same condition. Avoid unrelated cleanup.
- Mix station news liveness before the final campaign signature mix so both expiries cannot cancel.

- [ ] Step 1: Read the source and existing test fixture. The private diagnosed reproducer is `/workspace/scratch/4df31ed0b698/work_20261129_next/station_hint_diagnosis/repro.py`; it confirms the overlap but its proposed suppression assertion is superseded by this separate-row design.
- [ ] Step 2: Extend the fixture to record the real draw rectangles/text extents and add failing behavioral cases for Save and Show Code close. Assert both notification and near prompt are present at nonoverlapping vertical extents, without copying HUD logic. Add boundary cases for last live tick, exact expiry, signature change, station news/no-nearby help yielding and returning, and terminal/dialogue/pause/modal states. Preserve existing assertions.
- [ ] Step 3: Run the focused tests and retain expected RED evidence before production edits.
- [ ] Step 4: Implement the predicate and row ownership in production source, with no extra state or changed timings.
- [ ] Step 5: Run the campaign suite, then the repository's ROM-free `python3 tools/check.py` once with the provided toolchain active. Preserve complete logs privately; report any failing gate by name. Do not broaden emulator testing. The controller runs ROM-linked build gates.
- [ ] Step 6: Self-review the scoped diff, commit only task paths and these spec/plan docs if not already committed, and write the report with RED/GREEN evidence, exact commands, commit and limitations. Do not push or create reviews; the controller handles publication.

## Integration acceptance (controller)

After independent task review, build the new shared source with the owner's
inputs. Run focused station Save/Show Code close checks and capture actual
GBA/PS1 output, with one emulator active at a time. Check palette flicker and
the existing release gates. Publish source as an unmerged draft PR and preserve
private build/evidence. A passed host fixture alone is not a playable-ROM claim.
