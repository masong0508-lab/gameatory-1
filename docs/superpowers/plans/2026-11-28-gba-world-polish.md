# Shared World Polish Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development or
> superpowers:executing-plans task-by-task. Preserve independent file ownership.

**Goal:** Restore compatible options/HUD improvements, reduce lossless planet
clipping cost and deliver tested GBA and PS1 builds without content loss.

**Architecture:** Continue from the complete PR 50–55 stack in an isolated
worktree. Shared engine changes feed a rebuilt GBA cartridge and newly generated
PS1 native translations. Runtime acceptance remains distinct by platform.

**Tech Stack:** C, ARM7TDMI, R3000A, LLVM 18, Python, mGBA and libretro PS1 cores.

**Spec:** `docs/superpowers/specs/2026-11-28-gba-world-polish-design.md`

## Global constraints

The spec's content, memory, privacy, visual-quality and platform constraints
apply to every task. Changes remain reviewable source-only commits. Private
artifacts and exact evidence are preserved separately.

## Review focus

- Tree and retrieval choices must survive combined roundtrips without changing
  any unrelated setting or the older canonical default.
- The ambiguous old PR 27 Simple byte pattern must not silently turn retrieval
  back on or pretend an impossible version inference is reliable.
- Menu scrolling, defaults and campaign save must handle both virtual rows
  without extending the fixed `pos` array.
- Horizon interpolation must preserve endpoint, sign, normalization and integer
  rounding behavior on both targets, including enclosing/intersecting tiles.
- Runtime metrics must count actual rendered pictures/page flips; a 60 Hz tick
  clock and fast host execution are not frame-rate evidence.

## Task 1: Native GBA baseline and reusable acceptance

**Files:** Existing `stuntfox/tests/emulator/smoke.py` and
`payback-mod/harness/retro.py`; private mGBA adapter/evidence outside the repo.

- [x] Verify baseline ROM and matching ELF hashes.
- [x] Run the existing nine controller-only smoke assertions on stock mGBA.
- [x] Record walking, turning, flight/planet and menu presentation rates with
  exact input traces and no guest writes; inspect images/flicker evidence.
- [ ] Repeat the same route on the final ROM and test both virtual settings.

## Task 2: Restore tree detail and modal station HUD

**Files:** `stuntfox/src/settings.c`, `settings.h`, tree consumers, `station.c`,
the corresponding progress/ending/prompt/emulator tests and feature docs.

- [x] Add failing legacy/current packing fixtures and all combined tree/retrieval
  values, invalid value handling, menu edits/defaults and independent choices.
- [x] Implement the virtual tree row using reserved packed bits, preserving
  `pos[31]`, `pk[4]`, the 13-byte option payload and existing field positions.
- [x] Restore the old tree rendering choices, keeping Normal output unchanged.
- [x] Restore station modal suppression and verify normal HUD visibility.
- [x] Run focused sanitizer/ARM compilation tests and document save ambiguity.

## Task 3: Lossless clipping arithmetic

**Files:** `stuntfox/src/planet.c`, `render.c`, `render.h` and focused build tests.

- [x] Establish the actual normalized interpolation domain and compare exact
  quotients, ordered output geometry and bounded resource use with the baseline.
- [x] Make the common helper available to terrain clipping; use the existing
  platform conditional for PS1's native division implementation.
- [x] Verify representative, randomized, endpoint and maximum-domain cases;
  compare ARM/native compiled costs and sizes without claiming whole-game FPS.
- [x] Run the complete planet regression suite and check mutable-memory growth.

## Task 4: Integration, rebuild and delivery

- [x] Independently review both source changes and resolve concrete findings.
- [x] Audit all current missions/world inputs and run `tools/check.py --rom`.
- [ ] Freeze source; rebuild GBA, check headroom, and run Task 1's final acceptance.
- [ ] Regenerate exact matching PS1 translations, native code, world data and
  disc; verify budgets, instructions, image identity and sector checks.
- [ ] Run actual PS1 controller smoke and targeted changed-feature checks.
- [ ] Preserve soundtrack bytes, verify/roundtrip final CHD, and save deliverables.
- [ ] Publish source commits/reviews, record exact CI heads and report actual
  improvements, measured performance and remaining limits.

## Source checkpoint evidence

At publication, the complete `tools/check.py --rom` run passed all 21 gates.
The source change preserves all existing mission and world inputs. Both changes
received independent review; the station HUD mutation regression and the
negative-odd clipping endpoint finding are covered by passing tests. Final
rebuilt-ROM, native placement, gameplay and disc acceptance are still open at
this source checkpoint and will be recorded against its exact commit.
