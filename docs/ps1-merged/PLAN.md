# Milestone B: Star-FlyBack merged guest on PlayStation 1 — design handoff

This November 2026 design handoff records the gates and ownership proposed before implementation. The [native port](../../ps1/merged/README.md) and [B3 residency guide](../../ps1/msb/B3_RESIDENCY.md) describe the implementation.

**Source of truth:** [Stage 8 merged-ROM scout and M0–M6](../../ps1/stage8/merged_plan.md), with [PS1 status](../../ps1/STATUS.md) and later rc7/rc8/rc9 runtime evidence taking precedence over the historical November 15 scout estimates.

**Owners:** Claude owns Milestone A's PS1 runtime, speed, rig, ISO and the private rc9 disc; GPT-6 owns this review document, not any live PS1 runtime path. Coordinate via [AGENTS.md](../../AGENTS.md) and PR #2. No ROM, ISO, game text, screenshots, generated translation, BIOS, save state, memory-card image or private QA log belongs in GitHub.

## 0. Milestone A is a hard prerequisite, not an invitation to start coding

Claude's rc9 must first land with the packed-PSX.EXE/symbol-handling and SwanStation 400%-state reload rig fixes. Then the owner/private rig must run the [one-command matrix](../../ps1/qa/run_rc8_matrix.py) (#21) and [pause-picture probe](../../ps1/qa/pause_resume_latency.py) (#23) at both stock and CPU 400% / CD read 10x / instant seek. The matrix's 108,000 console frames, 600 guest seconds, 11 renderer-map scans, save/reload and Beetle-stock comparison are distinct gates; R2's renderer-map selector does **not** certify naturally playable maps. The rc8 stock freeze is a measured pre-rc9 baseline, not an rc9 result. Verify the intro films, whole credits, pause-picture return and true game-clock progress separately. The owner's DuckStation **Android** controls, playable experience and card/audio acceptance remain necessary; passing SwanStation/Beetle alone does not certify that target.

Keep the accepted original 8 MiB disc and its matching private symbols as a rollback artifact. Make a separate Milestone B branch **only after** rc9 acceptance; do not merge the two guest address spaces in the rc9/speed branches.

## 1. One exact, reproducible guest image and map of its code versus data

For B's first PS1 disc, pin the original owner ROM and the merged Star-FlyBack source commit, options **--merge --no-remixes --amiga**, and a SHA-256 digest in the **private** ps1/rebuild input manifest. The [PaybackRom builder](../../payback-mod/paybackmod/rom.py) always emits exactly **16,777,216 bytes (16 MiB)** for this selected merged configuration: **4,096 distinct 4-KiB ROM pages**, GBA image range **0x08000000–0x08FFFFFF**. The original 8 MiB guest is 8,388,608 bytes, 2,048 pages, 0x08000000–0x087FFFFF. The 32 MiB image appears **only when** optional remix streams/title songs/radio edits are placed; it is not part of B and has no 8,192-page release row. The PS1 radio will use CD audio, so do not expand the window for those optional streams.

**Code is NOT in the upper 8 MiB.** [stuntfox/src/merge.ld](../../stuntfox/src/merge.ld), [stuntfox/build.py](../../stuntfox/build.py) and [payback-mod/paybackmod/rom.py](../../payback-mod/paybackmod/rom.py) place Stunt Fox's new ROM-linked code at **0x081B0000–0x082F6000**, within the original first 8 MiB, reusing space formerly occupied by Payback's column table. That **data** table moves above **0x08800000**; the merged image then adds grids/worlds and mission/station blobs from approximately **0x089E0000**. Do not describe 0x08800000 as the beginning of new executable code. Do not reuse stale original-ROM translation, cold-code table, or resident page-list data: even first-8-MiB pages **0x1AA–0x1AC**, referenced by the old [t/resident62.txt](../../ps1/stage19/t/resident62.txt), have changed roles.

**Nonnegotiable line-47 identity gate:** Every read in the merged 0x08800000+ span returns its correct upper-half byte, NEVER an aliased lower-half 0x08000000–0x087FFFFF byte. This includes direct byte/halfword/word loads, blob translated loads, interpreter fallback, DMA, paging and CD-backed readers, and region-9 mirror semantics. Pin disc layout and normalized guest-address range to the one private size/hash manifest; a synthetic ROM-free fixture should exercise page IDs **0, 2047, 2048 and 4095** plus loads crossing **2047/2048**, a cross-page DMA transfer, and a region-9 radio-table read. Include false-negative regression fixtures for the historic **pg &= 2047** behavior. Reject out-of-span pages instead of wrapping silently.

### Places that must agree before this gate can pass

| Owner/path | Existing risk | Milestone B change and assertion |
| --- | --- | --- |
| Stage19 / rc7 [ps1rt/rt.c](../../ps1/stage19/ps1rt/rt.c) ROM page cache | rom_pg[2048] and pg &= 2047 wrap at 8 MiB | Size from validated 16 MiB manifest; all cached loads and eviction use full page identity |
| `t/t2m.py` (prepared/private translator) blob translation fast path (speed D3 uses it) | A second 0x7FF mask; D3 path does not set the reference bit | Preserve high page IDs and cache CLOCK/reference semantics on hot loads |
| rc7 [interp_glue.h](../../ps1/stage19/ps1rt/interp_glue.h) | Interpreter also masks 2047, and can accept region 9 | Interpreter and translated loads return identical guest bytes in 8/9 regions |
| [t/mkrompages.py](../../ps1/stage19/t/mkrompages.py), `t/disc.py` (prepared-tree discovery) | Generated page catalogue and discovery cap at 8 MiB | Rebuild their output for the exact 4096-page guest; assert zero lower-page aliases |
| [rt.c](../../ps1/stage19/ps1rt/rt.c) resolve()/gread() | ROM DMA uses resolve() and gread(), **not** a nonexistent ROM case in g2h() | Cross-page and region-9 DMA checks cover the *real* copy path |
| [stuntfox/src/radio.c](../../stuntfox/src/radio.c) | Radio accesses region-9 tables, with semantics different across old readers | Verified region-9 lookup consistent in translator, interpreter and DMA |

Paths above refer to historical stage source where appropriate. Claude's **actual rc9 final prepared tree**, plus any uncombined speed branches, must be reviewed before implementation. A plan that merely disables the 8 MiB check is incorrect.

## 2. 2 MiB RAM: distinguish actual bytes, source-only bounds and private release measurements

Source-only [ps1/tools/check_native.py](../../ps1/tools/check_native.py) reserves **98,304 B = 96 KiB** for runtime and **94,208 B = 92 KiB** for ragdoll/renderer. The old figures **96,320 B runtime** and **92,316 B renderer** were **private linker usage** in earlier builds; neither number is a source-only allocation size. Do not state "96 of 98 KiB" or "92 of 94 KiB": those mix units and reports. The rc7 release report instead has **93,504 B** of runtime in that 98,304-B region (**4,800 B free**), only **1,504 B free** in TEST_assist, and **1,192 B free** in .rtcold. All four measurements are historical; repeat the exact linked-symbol check on rc9 before designing B's cache.

The rc7 implementation already uses CLOCK frame descriptors **fr_pg** (62 resident + 8 replacement frames) and **rom_ref[2048]** alongside the 2,048-entry ROM map. Naively doubling to 4,096 entries costs about **+10 KiB total**, not just +8 KiB for rom_pg, before additional translation state. Speed D3 instead places rom_pg in the fixed **8 KiB ROMPG at 0x8002A000**: that region cannot grow in place; interpreter stacks start at **0x8002C000**, and dsp_boot checks blob stubs near **0x80030000**. **Never require 8 MiB PS1 RAM** to make this work.

Prototype a **4,096-byte u8 page→frame index map** with an invalid sentinel and a small separate frame/ref table, or an equivalently measured compact representation; first prove frame count fits in u8 and every slot and invalid page is representable. Ensure the translator fast path, frame replacement and cold loads all mark/use the same CLOCK reference bit. Measure the additional lookup per vehicle/Arwing/space/station scene, successful cache-hit time, CD misses, eviction, and worst-case link headroom. Reserve no new persistent framebuffer, and do not sacrifice native renderer RAM to a guessed page-table size.

Stage 8's approximately **3.45 MiB translated code universe**, **0.5–0.85 MiB per-scene hot sets**, ~**1.15 MiB** possible translated-code arena, and projected CPU cost are **scout estimates**, not measurements on rc9. The old fixed-home **COLD1PASS** approach cannot hold all merged code. **Cold-overlay eviction, splittable or variable-sized groups, per-scene prefetch and interpreter fallback are Milestone B prerequisites**, not optional late polish. Keep the physical 2 MiB linker, both cache/scratch protections, PS1 VRAM atlas budgets and strict overflow-fails-link checks; any candidate scheme must be measured and reverted if it exceeds them.

## 3. Translation/overlay correctness and B0 versus B1 graphics

Build on [Stage 8's M1 translator scout](../../ps1/stage8/merged_plan.md), not a fresh translator plan. Its measured GBA-side work identified Thumb inline PC-relative TBH/TBB-style branch tables (48 sites), ARM veneers, new pointer-region hazards and IWRAM double occupancy; the stage-8 patches are prototypes, not proof that current rc9 safely executes them. Re-run ELF-guided census, native-to-guest call graph, data/code boundary scan and ARM-vs-MIPS lockstep on the *new exact merged* ROM and linker output. Intro-site and dsp_boot's original-ROM signature guards must be intentionally regenerated, never silently bypassed. Keep separate provenance for every translated cold entry, original resident list, GBA executable page and injected-code veneer.

Specifically extend rc7's overlay guard into **versioned IWRAM code**. The [merge.ld](../../stuntfox/src/merge.ld) banks **hot, hot2, hot3, hot5, hot6b and hot9** are installed/restored during frames, menus or replay and may share *addresses* with Payback code; the same address can carry two distinct code versions. Validate version transitions and copied words over pause, death, reload, Arwing launch and landing. The **keep** region is SF-private state (not a reusable generic PS1 cold table), and the sound interrupt's persistent music control lives in the **radio** region. Hot4/6/7/8/10/11 have their own different lifetime rules; do not blanket-version every bank or overwrite Payback's saved words.

**B0, bring-up:** translate the actual SF software rasterizer and upload its 240×160 Mode-4 8bpp page + palette to PS1, for title, city, Arwing, planet, hangar, station, settings, and phone/menu screens, until all reachable scenes render without RT_MISS. B0 is allowed to be slow and is a reference/fallback, not the final speed target.

**B1, production:** preserve translated Star-FlyBack *scene traversal* (world, missions, models, planet, station). Replace only the explicit **r_*/d_** drawing APIs with a checked PS1 GPU/GTE backend, retaining **sf3** for the existing city path where appropriate. This is the Stage 8 preferred route; do NOT hand-write a second station/planet/gameplay engine, nor claim B0 page-upload alone meets acceptance. Cover clipped polygons (including 26-vertex planet limb), sky, stars, tile-ID texture atlas, PAL shadows, 2D panels/fonts, models and HUD; compare rendered frames with B0 and test GPU primitive/ordering-table limits. The original Payback BG/OBJ graphics still need PPU-lite. Preserve city roofs, buildings, pedestrians, ramps, Arwing geometry, hangar cameras and the station scene. Run independent flash, black-image, texture persistence and perspective tests without publishing any captured frame.

Per [AGENTS.md](../../AGENTS.md): **"Textures stay on. No shorter view distance or missing buildings to gain speed; a speed-up with a visible cost goes behind a Game options setting."** Never inflate FPS by deleting geometry or using obvious LOD pop-in. Profile **guest game ticks/s**, **visible picture changes/s**, GPU list load and CD seeks separately.

## 4. Correct save premise: one 8 KiB guest EEPROM, not a second campaign image

The merged GBA [campaign.h](../../stuntfox/src/campaign.h) has a **260-byte Prog** containing the **32-byte sg/SgProgress member**. This is **not a separate 32-byte ship-equipment image**. Campaign save blocks starting at EEPROM block 64 are already part of the guest's **whole 8,192-byte EEPROM**, and the existing PS1 [hw_card.h](../../ps1/stage16/merge/ps1rt/hw_card.h) card file stores that entire image. Keep that container and all guest EEPROM bytes intact. Do not propose a second independent save file or assume the 260-byte structure is the entire PS1 card payload.

Real gaps to address and regression-test:
- **Collision:** the original and merged discs would otherwise select the same PS1 memory-card file name. Assign a unique merged-disc game/card filename and do not overwrite original progress.
- **Torn writes:** the existing full-image CRC can invalidate everything after a partial write. Use verified **A/B atomic copies** or an equally recoverable journal with sequence, CRC, power-loss injection and rollback; coordinate with Milestone A if this is already being fixed there.
- **Migration:** offer importing an original 8 KiB EEPROM **only with explicit player action**, preserving a backup, and validate the merged game's revised block ownership before accepting it; never silently auto-migrate incompatible states.
- **Tests:** new save, update, aborted write, cold-boot reload, full story/ship/spacewalk/campaign progress, filename isolation, version changes, and back-compat behavior. Do not treat emulator execution savestates as save-file correctness.

## 5. Controls, radio and CD behavior

Preserve the release Milestone A PS1 [hw_pad.h](../../ps1/stage19/ps1rt/hw_pad.h) digital mapping as the base. The **existing PS1 radio** holds Select with R1/L1/Triangle/Square. The merged game uses **Select hold for Arwing**, **Select tap for phone** and a **Select+R radio chord**; these conflict, so drop the **PS1-only Select radio chord** and drive CD-DA from the game's own [radio.c](../../stuntfox/src/radio.c) hooks. Also drop the PS1-only **L2/R2 renderer-map switch and Triangle bailout extras** on the merged retail disc; the R2 map tour is a diagnostic of the old renderer, not a desired game control. Keep test-only routes behind TEST builds when needed. Document and test Arwing dock/summon, phone, car/helicopter, pause/retry, station menus, digital/analog and Android touch-pad mappings; final assignments require owner confirmation.

Use **one 16 MiB ROM.BIN** loaded on demand by 4 KiB page via the existing CD-backed runtime, not a pile of per-station images or a new public game-data directory. Size the working cache using task-6 scene page counts measured on the *private merged image*. Prefetch at level load, climb/space transition, docking and station entry, not every frame. Exercise **radio on and off** during every scene and log *audible music-on time*, **CD page fetches/minute**, seek count and frame time. Never hide page misses by claiming the audio worked when the test disc carries silent tracks. Respect the permanent song-3 exclusion.

## 6. Stage 8 M0–M6 implementation sequence (gated, not started here)

| Stage | Work after accepted rc9 | Exit evidence |
| --- | --- | --- |
| **M0 — archived scout** | Keep the original GBA-side measurements/patches in Stage 8 as hypotheses; pin new source options and baseline. | Source/provenance and no protected Git data |
| **M1 — merged translation** | Exact 16 MiB page mapping, ELF/TBH/veneer discovery, versioned IWRAM, full region-9 and DMA reads, private guest/MIPS lockstep. | 400 city ticks and Arwing launch with matching IO/draw/memory checkpoints; no upper-half alias |
| **M2 — B0 bring-up** | Software Mode-4 page/palette upload over the merged scene tour; isolate translation failures. | Title, driving, Arwing, planet, hangar, station, settings visible in emulator; no RT_MISS |
| **M3 — B1 GPU path** | r_*/d_* native backend with unchanged SF scene traversal; sf3 city, tiles, models, clip/OT, HUD and correct fades. | Per-scene B0 parity, textures/geometry intact, no GPU buffer overflow |
| **M4 — cache and coverage** | Measured compact ROM map, reference-bit semantics, cold eviction/splitting, mode prefetch and complete interpreter fallback. | 40,000-frame GBA input coverage, long PS1 scene tour, safe physical RAM/CD profile |
| **M5 — save, audio, PPU** | Whole-EEPROM card container with unique name/A/B, CD-DA SF radio hooks, Payback HUD/phone PPU-lite. | Cold-boot save tests, radio-on time, correct original+merged card coexistence |
| **M6 — performance and acceptance** | Stock/recommended SwanStation, Beetle-stock, private Android owner tour, long soak, flash and credit/ending checks. | Recorded logic FPS versus changed pictures/s, per-scene CD/memory budgets, no unsafe flashes, complete campaign and user acceptance |

Stage 8 permits M1/M2 prototyping in parallel after the initial translator boundary and M3/M4 in parallel after M1, but neither is authorization to work in Claude's rc9 release branch. The old B0/B1 speed and RAM numbers remain **estimates** until compiled, linked and benchmarked on actual release hardware/emulators.

### Source and release safety gates

Before every M1–M6 candidate: source-manifest/prepare check, Python and C native tests, [check_native.py](../../ps1/tools/check_native.py), [mips1_lint.py](../../ps1/tools/mips1_lint.py), PS1 cache/overlay memory guards, renderer+flicker tests, all applicable [AGENTS.md](../../AGENTS.md) rig tests and clean private level boots in **both** SwanStation and Beetle. GBA changes also need tools/check.py --rom and the **at least 900-byte memguard headroom** gate. Then repeat the owner's DuckStation Android checks; emulator-only results remain labeled as such. Keep all frame captures, game graphics, audio, text, ROMs, discs, exact executable symbols, raw private logs and card images out of the repository, PR descriptions and CI artifacts. Public PRs may contain only authored source/tests, numeric summaries and sanitized human reports.

**Unresolved until rc9 is accepted:** exact frame-cache layout within the 2 MiB linker, verified 16 MiB image digest, source-commit pin, translator/cold-cache byte counts, scene-specific CD/audio measurements, finalized user control map and A/B card recovery design. Claude's rc9 performance/credits QA must settle first.
