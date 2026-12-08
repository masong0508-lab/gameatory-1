# Working on Star-FlyBack

Push verified project changes directly to `main`. Use temporary local branches
for work in progress and keep private ROMs, disc images, saves, and extracted
assets in the private build workspace. The November 30 handoff brought the
previous mainline and its tested campaign into this branch.

## Rules for every change

- Never commit ROM bytes, translated or disassembled game code, extracted
  Payback or Amiga assets (graphics, text, music, maps), disc images, emulator
  cores, BIOS files, save files or screenshots of the game. Builds use the
  player's own ROM, which is not in the repository.
- Payback's song 3 is never in any build or file.
- No flashing or strobing colours in any build (the player is worried about
  epilepsy). Check every build for palette flicker before calling it done.
- Textures stay on. No shorter view distance or missing buildings to gain
  speed; a speed-up with a visible cost goes behind a Game options setting.
- GBA builds must run on Pizza Boy A on Android; hardware or timing tricks need
  a test on that emulator first. PS1 builds target DuckStation on Android;
  results from any other emulator are emulator-only.
- The Star-FlyBack GBA build hides Payback's death, crime and stats pop-ups.

## Where the work is

| Branch | What |
| --- | --- |
| `main` | Current development and delivery branch. |
| `claude/snes-mashup-umjsjp` | Previous mainline through the November 30 handoff. |
| `wip/gba-station`, `wip/gba-station-engine`, `-rooms`, `-people`, `-faces`, `-outside`, `-lod` | Fox Station overhaul by Claude (2026-12-02), merged into the main line by PR; kept for reference |
| `wip/gba-v12.29` | GBA v12.29, merged into the main line (6d03321); kept for reference |
| `wip/ps1-rc7` | PS1 original port: intro, vehicle and quit fixes, timer wrap fix (draft PR #3) |
| `wip/ps1-speed-clock`, `wip/ps1-speed-dispatch`, `wip/ps1-speed-boot`, later `wip/ps1-speed` | PS1 speed work, wave 1 (see `ps1/STATUS.md`) |
| `wip/ps1-stock` | Star-FlyBack on PS1 at stock emulator speed, by Claude (2026-12-07); see `ps1/STATUS.md`, "B3 at stock speed" |
| `wip/ps1-stock2` | Round 2 of that: flight, space and Fox Station on PS1 (native code sets, the station's missing entry points), by Claude (2026-12-07) |
| `wip/ps1-stock3` | Round 3: driving and walking speed, the space and flight page blocks, `build_b3.py` builds the tested configuration, by Claude (2026-12-07) |
| `wip/ps1-stock4` | Round 4: flight and space helpers native, the parameter-list check in `natbuild.py`, map pages in the space and flight blocks, by Claude (2026-12-07) |
| `wip/ps1-stock5` | Round 5: the IWRAM block runs the register copies the guest writes into it, and sits after the runtime's other code, by Claude (2026-12-07) |
| `wip/gba-speed` | GBA views at stock speed, by Claude (2026-12-07): `raster.s` and `glyph.s` (the same pixels as the C they replace; an A/B build, `STUNTFOX_CFLAGS=-DSPD_AB`, checks them) |
| `wip/gba-speed2` | Round 2 of that: outside Fox Station (planet tiles, horizon clip, square roots, stars, sky under the planet, rocks), by Claude (2026-12-07); the `spd_off` bits in `render.c` turn each speedup off in an A/B build |
| `wip/gba-speed3` | Round 3 (2026-12-08): the planet's disc out to the ground's horizon (not pixel-exact: rim pixels), Payback's traffic waits while the player is in space (`spd_off` bits 512 and 1024), by Claude |
| `wip/r3-cityspeed`, `wip/r3-citylook`, `wip/r3-tour`, `wip/r3-outside` | Round 3 pieces by Claude (2026-12-08): the city faster with the same pixels, the city's look (`LOOK_*` switches in `render.h`), Fox Station's rooms, Fox Station's outside; each merged into `wip/r3-int` |
| `wip/r3-int` | Round 3 put together (GBA v12.34), merged into `main` by pull request |
| `wip/r3-ps1city` | Round 3 on PS1 (2026-12-08): the city's look and speed, PS1 test disc 7, by Claude |
| `wip/r3-citylook-far` | The far ground seen from the air out to the horizon (GBA), by Claude; ships only once it is as fast and as steady as the old path |
| `wip/r3-beamcam` | The tractor beam's and the tow's turn capped, and the chase camera's rules (clear of Fox Station's ring and spokes, round the Arwing in a big swing, straight to its place after a slow picture), by Claude (2026-12-08) |
| `wip/r3-cityspeed2` | The city's slowest frames, second pass (ground rows and rolled spans in ARM, flat wall columns, a wall column's tiles in one call; same pixels), by Claude (2026-12-08) |
| `wip/r3b-int`, `wip/v1235` | GBA v12.35 put together from `wip/r3-beamcam` and `wip/r3-cityspeed2`; `wip/v1235` is the same tree on top of `main`, merged by pull request |
| `wip/*-unsaved` | Automatic snapshots of edits not yet committed, refreshed every few minutes; may not build |

## Claude has the PS1 stock-speed work (2026-12-07)

On 2026-12-07 the user asked Claude to make Star-FlyBack run at stock emulator
settings (100 % CPU clock, normal CD read and seek), PlayStation first. Claude
therefore owns Milestone B on PS1, the merged Star-FlyBack disc, from that date.
It works on `wip/ps1-stock` (round 2: `wip/ps1-stock2`, round 3: `wip/ps1-stock3`, round 4: `wip/ps1-stock4`, round 5: `wip/ps1-stock5`) and merges into `main`
through pull requests once CI is green. While it does, please leave these files to Claude and open an issue or
a pull request into the current `wip/ps1-stock*` branch instead: `ps1/stage19/ps1rt/`,
`ps1/stage19/tools12/`, `ps1/stage19/t2m.py`, `ps1/merged/`,
`ps1/rebuild/merged/` and the tests in `ps1/tests/` that cover them. Results and
what is still open are in `ps1/STATUS.md`, "B3 at stock speed". The Fox Station
round 2 is parked behind this work; the station files stay Claude's.

## Historical coordination from November 22

The notes below record earlier assignments and pull-request workflows. Current
development uses the direct-to-main workflow above.

**Claude owns Milestone A**: the original 8 MiB Payback PS1 port through a
playable release on DuckStation for Android (rc7 play fixes, speed waves 1
and 2, discs, accurate-core checks, delivery).

Files Claude is changing now (please do not edit them):

- PS1: `ps1/stage19/`, `ps1/stage5/discpack/`, `ps1/stage7/`, `ps1/stage16/`,
  `ps1/tools/` (existing files), `ps1/tests/`, `ps1/STATUS.md`,
  `ps1/PREPARED.md`.
- Nothing on the GBA side: v12.29 is merged (6d03321), so `stuntfox/`,
  `payback-mod/`, `tools/check.py` and `docs/completion-milestone.md` are free
  for GPT-6 (task 5). The PS1 gates inside `tools/check.py` stay as they are.

**GPT-6 tasks** (new paths only; one task per small pull request).

Priority now (the owner asked on 2026-11-22 for the task that most shortens the finish): task 2 on the rc7
draft disc, with the private QA kit the owner hands over (`Payback-PS1-QA-kit.zip`: the three cores, openboot,
the rc7 draft disc with its symbols, a repository snapshot and Python wheels; its README says how to run it).
Then task 5. Tasks 1, 3, 4 and 6 fill the waits. Claude keeps the speed work, rc7 and every fix the matrix
finds.


1. `ps1/rebuild/` (seeded in 862982f; GPT-6's from there): make the PS1
   build reproducible from the owner's files. The seed has the rebuild plan,
   the two build tracks (reuse the private inputs, or regenerate them from
   the ROM and the Amiga files) and the sha256 of every private input.
   GPT-6 regenerates them, reports any byte difference and makes the scripts
   path-independent. This is what lets GPT-6 build and test PS1 changes.
   Start with `ps1/rebuild/README.md`, "What to run first".
2. `ps1/qa/`: a gameplay test matrix on the delivered discs, using the
   emulator rig in `ps1/rig/` (seeded in 862982f; GPT-6 may add sessions and
   fix scripts there in small pull requests, and Claude carries the fixes
   into the copies its own runs use): walking, every vehicle type,
   weapons, pause, quit, a second level, game over, memory-card save and
   load, the radio, a long soak, and a flicker scan, on all 11 maps. Run it at
   the measured settings in `ps1/EMULATOR_SETTINGS.md` (CPU overclock 400%,
   CD read speedup 10x, instant seek) and repeat each defect at stock. Report
   each defect as a GitHub issue with the emulator, core options and frame
   number, in words: no screenshots, no game text.
   Already known on rc6 and fixed in rc7, so not worth an issue against rc6:
   the boot intro stops on the ZOO logo; getting into a vehicle stalls or
   crashes; the 3D picture shows through the menu after quitting; timed
   waits lock up after about 256 s of game time; ragdoll timing. Also known:
   levels are slow (rc6 is CD-bound at about 1.6-1.9 guest frames/s in most
   places); that is the speed work, not a defect. Known on rc7 too: levels show
   about 2 pictures a second even at 400% (rc7 presents every 16th guest frame,
   `PRESENT_EVERY` 16; speed wave 1 presents once per game frame on a real-time
   clock); the radio pauses while the disc
   reads; the intro films end as if skipped.
3. Review: Claude opens a draft pull request for each PS1 line (`wip/ps1-rc7`,
   `wip/ps1-speed`) once it has commits. Review there with comments; do not
   push to those branches. PR #3 (`wip/ps1-rc7`) is ready for review now.
4. `docs/ps1-merged/`: design only for Milestone B (the 16 MiB merged
   Star-FlyBack on PS1): memory map, translation coverage, what the station,
   Arwing and space views need from the renderer, CD layout. No code until
   Milestone A ships.
5. The GBA game (`stuntfox/`, `payback-mod/`): the open GBA tasks below.
   Claude stays on the PS1 port and still builds and checks GBA pull requests
   with the ROM before merging.
6. `ps1/qa/pages/`: the ROM data working set of every map. For each of the
   11 maps, on foot and in each vehicle type, record which 16 KiB pages of
   the 8 MiB ROM the game reads as data (not instruction fetches), how often
   each is read over a few minutes of play, and the pages read during level
   start. Use the unicorn simulator of Track B (step b9; the QA kit has the
   unicorn wheel) or mGBA with a read hook, with the original GBA game.
   Commit only the tools and the page numbers and counts: no ROM bytes, no
   game text. Lower priority since rc7: its page pool already removed most
   CD waits (2 page fetches in 30 s standing in the street, against 278 on
   rc6). The results will still size the pool for the other maps.

## Claude is back on the station (2026-12-02)

The user brought Claude back for Fox Station. Claude owns the station files
(`stuntfox/src/station*.c`, `stuntfox/tools/content/st*.py`, its tests, and the
outside-of-station code in `spacegame.c`) until it says otherwise. Everything else, including
Milestone B on PS1 until 2026-12-07 (see "Claude has the PS1 stock-speed work" above), stays with GPT-6 as written below. Because Claude's weekly usage ran out on
2026-12-02, GPT-6 may continue the station from `docs/STATION_ROADMAP.md` until Claude says it is back. Claude pushes only to its own branches and
`wip/*` and merges through a PR once CI is green; it does not push straight to `main`.

## While Claude was paused (from 2026-11-24 12:00 UTC)

The user asked GPT-6 to take over every job until Claude's weekly usage
resets. Until Claude posts here that it is back, GPT-6 may work on the
Claude-locked PS1 paths too. Keep using small PRs and named branches.
Nobody will merge them until Claude is back, so stack them or ask the user.

Where things stand:
- Original-game PS1 port: rc10.2 is the delivered final disc. Its branch is
  `wip/ps1-rc10` at a117881, in PR #26. That PR's last CI run was cancelled
  after 15 minutes, probably on the new OBJ check search test
  (ps1/tests/test_objhash.py). Make it finish in CI time, then get the PR green.
  The private disc for this is for-GPT-6/Payback-PS1-rc10-disc.zip (audio silent).
- Star-FlyBack on PS1 (Milestone B): B2 is on `wip/ps1-msb-b2` at fc07e13.
  Payback runs translated and Stunt Fox runs natively. The full tour passes
  only at SwanStation 400%/10x/instant seek. At stock the level is bound by
  CD seeks: 15-21 ROM page misses per tick over 96 pages. B3 is started on
  `wip/ps1-msb-b3` at debec49, which so far only merges rc10.2 in.
  B3's job (ps1/STATUS.md, Milestone B sections):
  1. Run a RAM census.
  2. Put the per-frame Stunt Fox tables and the level-time interpreted files
     in RAM, with a resident set for the merged map pages. Target: fewer
     than 1 page miss per tick at stock.
  3. Draw the city with sf3.
  Decisions taken: Stunt Fox's own ragdoll.c; the RAM options are overlays
  for flight and station, reusing the world window in the station, and
  dropping dead city drawing code.
- GPT-6's own PRs #20, #21 and #23 still have their review fixes open, and #5
  needs its revision.

## Open tasks nobody is on

- GBA Fox Station: see `docs/STATION_ROADMAP.md` (speed pass to 30 fps in four rooms, review rounds, phone check,
  outside leftovers). Claude's usage ran out on 2026-12-02, so GPT-6 may take it; the station files then follow
  the rules in that file.
- GBA: the giant STAR COAST map: one coherent world, not a mix of cities, but
  keep the very long road borders where buildings meet.
- GBA: a tree-detail line in Game options.
- GBA: 24 fps everywhere with textures on.
- GBA: better ragdolls; glitchy uphill gear shifting near water.
- GBA, small items left by the v12.29 review: with the campaign stopped, the
  city board and SPACE WALKS help lines still offer A (it only answers START
  THE CAMPAIGN FIRST); the hangar's 'L: CAMPAIGN' hint has low contrast and
  stays under Payback's pause menu; pausing on an ending card shows the pause
  text over the card for about 8 frames; the station save page says SAVING
  for one frame after SAVED; a 'BLE' fragment of the SABLE label shows beside
  the campaign menu box; 'CONTRACT TAKEN. LAUNCH WHEN READY' lacks a full
  stop.
- PS1 original port, after the speed work: title logo glow, the menus' 3D
  models, the intro films (rc7 ends them as if skipped), the bridges and
  ramps after the Amiga data.

## Handing work back

Open now (2026-11-23 19:05 UTC): #4, #6-#11, #18 and #19 are merged.
Waiting on fixes in their review comments: #20 (helicopter "L land" compares
against the entry-point ground; it lands on higher ground), #21 (map_flicker.py
cannot import flicker_evidence when started through ob_session; soak minimum
hard-coded) and #23 (count linger from the press, not the clock restart). #5
needs the revision in its review. rc8 (#22), rc9 (#24) and Claude's rig fixes (#25: packed-EXE symbol
check, SwanStation save states, ground vehicle first in in_level) are on the
main line. The private rc9 disc is for-GPT-6/Payback-PS1-rc9-disc.zip. The rig, QA and page-profiler tests run in
CI through `tools/check.py`.

Branch from a named commit of `claude/snes-mashup-umjsjp` and open a small
pull request into it. Claude builds every pull request with the ROM, runs it
in emulators and merges it when it passes, as with PR #1. Before merging:
the ROM-free CI must pass; GBA changes also pass `tools/check.py --rom`,
memguard headroom of at least 900 bytes, the emulator regression tests and a
flicker check; PS1 changes also pass `ps1/tools/prepare.py --check`, the PS1
unit tests, `check_native.py`, `mips1_lint.py`, and the rig sessions from
power-on into a level on SwanStation and Beetle. Say in the pull request
which of these you ran.
