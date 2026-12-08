# PlayStation port: current handoff

For the current merged **Star-FlyBack** campaign, use the
[stock emulator settings and STAR COAST play guide](../stuntfox/docs/star-coast-main-game.md)
and the [merged disc build instructions](rebuild/merged/README.md).
The stage history below also covers the earlier 8 MiB plain Payback port.

The December 3 Fox Station disc includes the new station interior and
the boosted Arwing mast collision fix. See the [Fox Station test results](../docs/STATION_ROADMAP.md#december-3-fox-station-build)
and the [stock city frame rates](../stuntfox/docs/star-coast-main-game.md#december-3-waterfront-checks).
The December 7 stock-speed work (wait before a level 95 s to 6 s, walking 6.3 to 16.0 pictures a second on
SwanStation, emulator only) is in [B3 at stock speed](#b3-at-stock-speed-2026-12-07). Its round 6 (December 8, test
disc 7: the sharp 256-pixel picture, the sky drawn by the GPU, Payback's traffic held in space, new page lists) is in
[round 6](#b3-at-stock-speed-round-6-the-sharp-picture-the-sky-by-the-gpu-traffic-held-in-space-new-page-lists-2026-12-08).

The repository now has a reproducible, ROM-free assembly of the **stage16 runtime
plus stage17 models/trees, stage18 model refinements and the stage19
accurate-emulation fixes**. The combined native modules compile and link with
checked RAM allocations. A private 8 MiB baseline builds with the strict
physical linker; with the stage19 sources its disc, as built, plays from
power-on into the first level on the accurate cores SwanStation and Beetle
([stage19](#stage19-accurate-emulation-fixes-rc5-rc6)). No DuckStation, Sony BIOS
or hardware run exists yet.

The source manifest starts from repository commit
`109c747067bc4ab6ced2d9713656c658f00c9441` and explicitly records the integration
changes in this cleanup. Historical stage directories remain available for
comparison. Earlier plans and milestone READMEs describe their own snapshots,
not the current aggregate.

## Commands to use now

From the repository root:

```sh
# No ROM or compiler required; needs Python 3 and the standard patch utility.
python3 ps1/tools/prepare.py --check

# Assemble into a new directory; an existing destination is never replaced.
python3 ps1/tools/prepare.py --output /tmp/payback-ps1-work

# ROM-free build-driver, assembly, ABI, VRAM and PPU-cache regression tests.
python3 -m unittest discover -s ps1/tests -v

# Compile/link the native modules with Clang, LLD, LLVM objcopy and LLVM nm.
python3 ps1/tools/check_native.py
```

Preparation verifies **152 source files and four ordered patches**, checking the
SHA-256 of every input, each patch's starting file and its exact result. It
produces a deterministic `SOURCE_MANIFEST.json` in the assembled tree. A changed
input, incompatible patch or incorrect result aborts before publication.
`tools/source_manifest.json` is intentionally reviewed and updated when its
source inputs change; silently accepting local drift would defeat this check.

The prepared tree includes a [build handoff](PREPARED.md). Inspect the private
build prerequisites there with:

```sh
cd /tmp/payback-ps1-work
ROM=/absolute/path/to/Payback-Europe.gba sh ps1rt/build.sh --check
```

That preflight requires the matching translated guest, boot state and extracted
map data, plus the disc tools. Source preparation does not manufacture those
inputs. The old `stage7/integration/build_ps1.sh` is a historical snapshot build
script with environment-specific assumptions; it is not the supported release
orchestration entry point.

## Integration problems closed in this cleanup

| Problem | Current behavior |
| --- | --- |
| Compiler failures were filtered through `grep ... || true`; stale objects could reach a later link. | Each build has a fresh directory, every command must succeed, and full step logs are retained. |
| Earlier EXE/ISO outputs could be replaced before the two-pass sector check finished. | New artifacts are published only after both complete passes agree on required disc-file locations. Failed builds preserve earlier outputs. |
| Outer wrappers hid errors or embedded an obsolete private ROM path. | The stage16 wrappers require `ROM`, preserve the caller's relative ROM path and propagate failures. |
| The stage17 runtime patch was based on stage13 and failed against stage16. | An explicit stage16 integration patch preserves PPU, controls, map-follow and interpreter behavior while adding the model fields. Runtime and renderer use one checked `SfEnt` definition. |
| The combined model/tree renderer exceeded its reserved region with the old `-O2` default. | The renderer defaults to `-Os`, with `SFOPT` available for measured experiments. Linker bounds remain enforced. |
| PPU and cold-veneer scratch occupied memory used by the enlarged renderer, and the old scratch areas overlapped each other. | All three linker variants reserve separate 4 KiB PPU and veneer areas at `0x8017a000` and `0x8017b000`; ragdoll growth is checked against the first area. |
| PPU OBJ uploads overwrote model textures/palettes; the PPU page overwrote world atlas page 6. | Shared VRAM allocations move the models and PPU page into separate regions. All persistent regions are checked for bounds and overlap. |
| The direct build's default 64-page cache overlapped ragdoll code. | The default is eight pages. Partial four-page CD fetch groups are rejected, and the actual compiled cache bounds are checked against resident pages and the actual ragdoll location. |
| A larger merged ROM could be passed to an eight-MiB runtime window. | The build rejects ROM sizes other than 8 MiB. Extending the merged Stunt Fox address space is explicit remaining port work. |
| Physical cache bounds were also applied to the extended-memory discovery simulator. | Only the simulator linker permits a bounded virtual cache below `0x80800000`; both physical linkers still reject that address space. The 512-page discovery cache is explicitly tested. |
| The interpreter-disabled discovery build referenced an interpreter-only diagnostic counter. | Its diagnostic reports zero without interpreter code; normal physical runtime allocations are unchanged. |
| The discovery translator's old cold-code gap began after the new PPU scratch reservation. | Translation excludes `0x8017a000..0x80200000`, and the simulator's CD copy predicate uses the linker's `__ppu_start`. A straddling 16 KiB CD group preserves scratch and guest RAM. |

The PPU backdrop cache now uses two pages. Opaque blits copy their pixels into
the guest framebuffer immediately, so eviction cannot erase a previously drawn
backdrop. A native host test runs the production cache/blit functions using
synthetic pixels: it covers a maximum-sized cached image, eviction, preservation
of the other guest page, reloading and the direct-copy fallback.

The revised GPU allocation leaves all seven world atlas pages intact. Models
occupy `(960,64)` with a 32-halfword by 128-row atlas and palettes at `(992,0)`.
The PPU backdrop cache uses the two pages beginning at `(576,256)` and `(704,256)`;
its display page starts at `(832,256)`. The existing OBJ pages remain at
`(960,256)` and `(960,384)`. Model uploads, texture-page selection and UV offsets
use the same definitions as the allocation checks.

## Stage19: accurate-emulation fixes (rc5, rc6)

`stage19/` holds full copies of the prepared-tree files the fixes change
(`ps1rt/{build.sh,crt0.s,hw_cdda.h,hw_pad.h,ppu12.h,rt.c}`, `rd/ps1.h`,
`sf/{ps1.h,sf3.c}`, `t/{disc7.sh,final.sh,mkrompages.py,resident62.txt}`,
`tools12/{build.sh,build_test_assist.sh}`); manifest profile `stage16-19-source`
points those targets there. The two stage17 integration patches are folded
into the stage19 `rt.c` and `sf3.c` and removed. The faults are those the
accurate-core rig reported (DuckStation-class cores, openboot firmware):

| | Fault | Fix |
| --- | --- | --- |
| F1 | GP0 parameter words waited on GPUSTAT bit 26: the first frame never completes | Only command words wait for bit 26; parameters are written plainly; long A0h uploads go by DMA2; C0h keeps its bit-27 poll. Two-parameter commands share one out-of-line sender, so `gpuwait_classify.py` reports 0 parameter waits. |
| F2 | `teq` (MIPS II) after every division | `-mno-check-zero-division` in every build and in `check_native.py`; `tools/mips1_lint.py` checks every linked ELF and fails the build. |
| F3 | A DualShock starting in digital mode was left in configuration mode | The pad driver never switches modes; an ID 0xF3 reply gets Exit config; the button latch stays. |
| F4 | Interrupt state inherited from the kernel | `crt0.s` sets SR (CU2 on, IEc/IM off) and I_MASK 0, and acknowledges I_STAT and CD flags before `gpu_init`/`cdda_init`. |
| F5 | Kernel calls without an argument area | `dbgc`/`flush_icache` reserve 16 bytes and clobber every caller-saved register, `hi`/`lo` included. |
| F6 | Undefined picture at power-on | Display off, mode set, both buffers black; the display comes on with the first finished picture. |
| F7 | The CD driver took any interrupt as its answer and could not recover | Drain/acknowledge, expect specific answers, retry on INT5 or timeout, error screen (data never taken as good), DRQSTS wait, 924h-byte sectors with a header address check. |
| F8 | Picture outside the 224-line safe area | Guest 160 lines scale to 224 at y 8 for 2D, sprites and the 3D viewport; proportions and HUD alignment kept. |
| F9 | `t/final.sh` could hide failures and used its own memory geometry | `set -euo pipefail`, no output filter; its last step builds through `t/disc7.sh`, which derives the cache, ragdoll, world and cold geometry like every other disc build. |
| F10 | The menu assist (KPLAN) was in the release | Release builds without it; `tools12/build_test_assist.sh` makes the TEST variant (`*_TEST_assist`). |
| F11 | CD-bound speed | `PCACHE1` with 62 measured resident pages (`t/resident62.txt`); no page-trace (`PGTRACE`) instrumentation in any build; no Pause between reads that follow each other. |

The review of rc5 found five more faults; rc6 fixes them (same files):

| | Fault | Fix |
| --- | --- | --- |
| R1 | CD audio (the radio) resumed from the data track: the position was taken with GetlocP while the Play seek still ran, when GetlocP reports the last data sector read | `hw_cdda.h` takes a position only while Getstat shows Play without Seek and GetlocP reports the playing track, index 1 or more and an address inside the track's TOC range (GetTD); until then a resume is Play(track) from the track's start. |
| R2 | With the radio on, every ROM page miss paid a Pause, a Setloc and a Play: 0.17 instead of 1.33 guest frames/s | Data reads never resume the music. It comes back at a present once the disc has had no data read for 8 guest frames (doubled up to 64 when it is held again soon after); data is read at double speed with the radio on too; a resume the drive did not take is retried; music found stopped twice in a row (Getstat every 30 guest frames) is resumed. |
| R3 | The CD read error screen came up once per power-on, showed buffer 0 and left the draw offset at 240 | It comes up for every failure episode and the next picture replaces it once a read completes; it shows the buffer `present()` is not about to draw into and restores the draw offset. `-DCD_FAILTEST=N` (TEST builds only) makes two reads fail. |
| R4 | Sprite tiles' top edges were one line high in 28 % of the rows (`floor(7y/5)`) | Rounded, `round(7y/5)`: 14 % of the rows one line off, either way. A probe disc measured on SwanStation and Beetle that the GPU samples the page quad with a half-texel bias (GBA line L from PS1 line 8 + floor((7L+1)/5)); with that, `ceil(7y/5)` would put 28 % one line low. |
| R5 | The release carried the `PADDBG` pad/entity log | Only the TEST variant has it; `check_native.py` compiles both profiles and `tests/test_build_pipeline.py` checks the flags each profile passes. |

Results with the rc6 release disc as built (`tools12/build.sh`, US licence area,
CD audio, no test patches), openboot unless noted, all times emulated:

| Check | SwanStation | Beetle |
| --- | --- | --- |
| Power-on to the first level by pad presses | 13 PASS, level clock at 43 s (RC v2: 174 s) | 13 PASS, 45 s (RC v2: 160 s) |
| In the level: idle, walk, turn, weapons, fire, pause | 20 PASS with the pause press held until the game read it (unchanged session: 18 PASS, 2 FAIL, see below) | The same, with the core showing lines 8-231 (320x224) like SwanStation; its default bordered 350x240 frame stays under the classifier's 80 % lit pixels |
| openboot `strict`, `irq`, `f06` | 12 PASS each; with `irq` no CD timeout and all 15 tracks in the CD audio table | 12 PASS each |
| Open-source BIOS of the core | No halt; 12 PASS, level at 51 s | not run |
| DualShock starting digital / forced analog | ID 41 / 73, no configuration transfer, Down seen in 77 of 90 samples | not run |
| CD read speed-up 8, 10, instant seek, both | 12 PASS each; game retries 0, 53, 0, 53 (header mismatches, all recovered), no failure | not run |
| CD read error (TEST build, two reads made to fail at the level start) | The message comes up for both episodes (32 retries, 8 drive resets, then the reads succeed); the game's next picture replaces it, 4 s and 6 s after the disc reads again | Both episodes show it; the first is replaced within 4 s, the second still showed when the run ended 6 s after the disc read again (no new picture yet) |
| Radio (CD audio) from the level state | A walk runs at 1.33 guest frames/s with the radio on and off (rc5 with the radio on: 0.17). In five pause menus the music sounds in 89-94 % of the frames, 13 frames after each resume, from positions inside track 2 that move forward | Five pause menus: 89-93 %, 22 frames after each resume, positions as on SwanStation |
| Picture changes without a flip | Menus (TEST disc) as rc5: 816 changes for 888 presents, the 6 'extra' changes right after flips; level 7 changes for 6 presents; black only between screens (the game's own fades) | Level 6 changes for 5 presents |
| Memory card save | Created, checksums correct | Created, checksums correct |

The pause step needs the Cross press on "Return to game" to be held until the
game has read the pad. The rig's tap means to do that (it holds until the
runtime has polled the pad twice) but lets go early as soon as "PAUSED" is
missing from its read-back of the drawn text, and in the pause menu that
read-back is empty for 2 of every 7 frames with no input at all. The pause menu
of rc5 and rc6 gives the same trace frame for frame (8.6 pad reads and guest
frames a second; 258 of 900 frames without "PAUSED" in the read-back), so
whether the game read the press first depends only on where the press falls.
With the same rig the unchanged session passes that step on rc5 on SwanStation
(Cross held 6 frames, read once) and fails it on rc5 on Beetle and on rc6 on
both cores (4 frames, not read; the game stays paused: 18 PASS, 2 FAIL).
Holding the press until one read gives 20 PASS on both cores. A pause and
return from the level state passes on rc5 and rc6 with either kind of press,
with the same timings.

On PCSX-ReARMed (`run_all.sh`, rc6 release disc) the pad route, replay, maps,
save/load, state, speed and both CPU-interpreter sessions pass, as with rc5. The
FAILs are the known gaps that RC v2 shows too (the intro film is not drawn and
the title menu does not follow it; the in-level vehicle is out of reach), the
soak's 600 s of game time (148 s in its 33 minutes; rc5 157 s, RC v2 12 s; its
random presses follow the pad reads, so each build walks elsewhere), the rig's
classifier on a large grey wall, the assist session, which needs the TEST
variant (8 PASS there), and the in-level pause step as above: the game stays
paused, so the death and vehicle steps after it fail too (18 PASS, 6 FAIL).
With the press held until one read, the in-level session gives 29 PASS and
the one known vehicle FAIL (rc5: 28 PASS, the same FAIL).

The TEST variant, with the session the findings used for rc4 (before: rc4
test-patched; menu rate: RC v2; then rc5 -> rc6):

| Speed | SwanStation | Beetle |
| --- | --- | --- |
| Level clock starts | 994 s -> 93.1 s -> 93.1 s | 873 s -> 97.3 s -> 97.6 s |
| Guest frames/s in the menus | 1.11 -> 12.7 -> 12.7 | 1.27 -> 12.3 -> 12.3 |
| Guest frames/s in the level | 0.54 -> 6.60 -> 6.60 | 0.61 -> 6.36 -> 6.02 |
| Pictures/s in the level | 0.036 -> 0.44 -> 0.44 | 0.040 -> 0.42 -> 0.40 |
| CD fetches/s in the level | 3.56 -> 1.26 -> 1.26 | 3.89 -> 0.96 -> 1.23 |

SwanStation runs rc5 and rc6 identically here. On Beetle the first 119 page
fetches are the same pages in the same order; rc6 reaches the late steps of the
session (weapon change, shooting) a few guest frames later relative to the
emulated frames, and those steps fetch 12 pages more inside the measured window.

Limits: the resident pages were measured on the assist's route. The pad route
starts the rampage elsewhere and fetches about 9 single pages per second there
(each a seek of about 140 ms), standing or walking: about 1.3-1.9 guest frames
and 0.1 pictures per second (one present per 16 guest frames, unchanged). The
radio cannot play while the drive reads data, so at that spot its music stays
held (silent) during play and sounds in the pause menu; it plays during play
only where the page cache holds what the game needs. Read speed-up mostly slows
openboot's own loader (45 retries at 8x); the level starts at 51 s (8x) and
92 s (10x). The first picture of the level (about 1.1 s) shows the menu's
bridge in the level's colours, in rc5 as in rc6 (the PPU's unfinished BLDY
fades). After a CD read error the message stays up until the game's next
picture, which during a level load comes several seconds after the disc reads
again. Short presses (a few frames) can be missed where the game reads the pad
only a few times a second (about 8.6 in the pause menu). There is still no
DuckStation, Sony BIOS, hardware-renderer or console run.

## Stage19 rc7: a disc that plays

rc7 changes only stage19 copies (`ps1rt/{rt.c,interp_glue.h,build.sh,ps1.ld}`,
`interp/{interp.c,interp.h,interp_asm.s,test_host.c}`, `rd/doll.c`) and adds
`tools/check_intro_site.py`; the manifest points the targets there (153 files).
The faults are those that kept rc6 from being played through:

| | Fault in rc6 | Fix in rc7 |
| --- | --- | --- |
| I1 | The boot intro never ended: `prune.py` STUBS id 3 (`0x080234be`) is not a function but the join point of the ZOO-logo wait, and its stub returned into the wait | The stub site is patched at boot into `li $25,0x080234be; j RT_MISS`, so the interpreter runs the untranslated intro code. `intro_fix_init` checks every word it relies on (stub id, site, `RT_MISS`, the `RT_BX` hash code, the overlay-area hash slots) and stops on a PORT ERROR screen if one differs; `tools/check_intro_site.py` makes the same checks on every linked ELF and fails the build (proved on altered scratch copies: 0 stub sites, a changed `RT_BX` word). The real fix is a translation-input change: drop `0x080234be` from `prune.py` STUBS at the next regeneration and translate the intro. |
| I2 | The film player (code overlay 1 at IWRAM `0x03000d84`) cannot run: rc5 ran the overlay-0 translation in its place | While overlay 1 is resident the hash slots whose keys lie in the overlay area point at `rt_ovmiss` (nothing added to `RT_BX`; `h_miss` and `ip_lookup` keep the `ov_stale` check); a call of the player ends the film as a key press does (picture cleared, DISPCNT 0x404, r0 = 1 'skipped'), so the intro takes the game's own skip path and film 2 is never called. No clock skip and no film-header parsing remain. The raw timer and the overlay loader that the intro calls are performed natively by the interpreter; the extra timer advance of the first attempt (`IP_TIMER_EXTRA`) is gone: title 1632 frames after the language press with it, 1630 without (SwanStation). |
| I3 | No key left the intro | Cross and Circle (GBA A and B) skip where the GBA skips (guest frames 250..526 after the language press); the title comes 35 guest frames later (GBA: 22). Start never skips; a press on the Nintendo screen or during the ZOO fade (from guest frame 527) does nothing, as on the GBA. |
| I4 | The guest time base (TM3:TM2) wrapped after 256 s of GBA time: deadlines set before the wrap were never reached (View intro black or locked, 41 raw-timer callers such as the white fades at `0x080273c6` / `0x08022e40`) | `io_hi` carries `io_cyc` into a 64-bit cycle count wherever it grows, and the timers count from the 64-bit difference to `tm_t0`: TM3:TM2 wraps after 72.8 hours, as on the GBA. (`io_hi` is the virtual-clock build's time base; the rc8 release, built with `RTC_TIMERS`, counts the timers from `clk.h`'s line clock, see rc8 row M.) |
| L1 | Getting into a vehicle crashed the game: the interpreter folded a computed `height << 23` into a host EWRAM address and the span loop wrote past the VRAM shadow into the 3D renderer's code | A shift folds only a value that an immediate move put into its register (`ip_km`, saved and restored around nested runs); a host VRAM pointer that runs past the shadow is folded back the way GBA VRAM mirrors, and the first such fold is reported on the TTY ('overflow', a rig fault word). |
| L2 | In a vehicle the level read 17 pages beyond the resident set in a cycle: with 8 FIFO slots each came from the CD again about every second guest frame (tank 0.48 guest frames/s) | From the first level on, the 62 resident pages and the 8 slots are one pool with CLOCK replacement (a reference bit set by every read of a page in RAM); the hit path is a load, a store and a test (`cd_fetch` out of line); `rom_read` looks a page up once per page, not per byte. |
| L3 | After Quit to title the held 3D view showed through every index-0 pixel of the game menu | The last 3D view is held only while the guest still has its level's entity table (count 0..100 at IWRAM `0x0300000c`). |
| L4 | A second level took about 3.4 M interpreter steps and 54-83 s of the menu picture: with the renderer up, the menu and level-loader code (`0x0803c4cc..0x0803cf4c`, cold groups 42/43 over the renderer's world window) was refused and interpreted | When the guest leaves a level (entity count -1 and the level clock standing still for three pictures) the renderer goes off, the menus present at their own rate and that code runs natively; the next level start runs the deferred `sf3_init` again. |
| R | Ragdoll events assumed one 3D frame per 30 Hz tick: leaving a car that crawled against a tree read as a bail-out at about 300 m/s and the player's doll hid him for minutes; a quit from a moving vehicle carried the doll into the next level | Velocities are the position change over the level-clock ticks between two gathered frames (jumps count as no movement); the player's own doll is released after 90 ticks (3 s of game time); leaving a level clears every doll and restarts the events. |
| ROOM | The runtime region had 6,832 bytes left and the fixes needed more | One-time and fault-only code (`main`, `gpu_init`, `cd_init`, `cdda_init`, `sv_load`, `intro_fix_init`, `fatal_screen`, `cd_error_screen`, `text`) is in a new `.rtcold` section at `0x80028040..0x8002a000`, RAM nothing else uses (between the helper table and t2m's ROM page-table area); `ps1.ld` asserts both ends, no constant of the hot blob, the cold code or the runtime points into it, and it is part of the EXE image, so the BIOS loads it and flushes the cache with the rest before `main` runs. |

Callers: the overlay loader `0x08077508` has two callers in the whole ROM
(`0x080235a6` loader(1), `0x08023616` loader(0)) and the film player
`0x03001660` is named only in the boot function's literal pools (`0x080236c0`
film 1, `0x08025534` film 2); a scan of every Thumb and ARM `bl` and every
literal word finds no other. Only the boot intro and View intro (the same
function) call them. Credits never calls the film player. On the fast core
the credits end by themselves; on the accurate cores they run almost entirely
in the interpreter (3.6 guest frames/s on Beetle, 6.1 on SwanStation at a 400 %
clock, against 60 on the GBA, which returns to the title after about 140 s)
and did not end within 11 emulated minutes. Cross leaves them in 0.7-1.8 s.

Memory of the rc7 release (rc6 in brackets): runtime ends at `0x80026d60`,
93,536 of 98,304 bytes, 4,768 free below `0x80028000` (6,832); `.rtcold`
`0x80028040..0x80029c38`, 7,160 bytes, 968 free below `0x8002a000` (new);
page cache `0x8015e000..0x80166000` and the 62 resident pages unchanged;
ragdoll `0x80166000..0x801797a4`, 2,140 bytes free below the PPU scratch
(2,428); renderer ends `0x801af23c`, 3,524 bytes free (3,524). The TEST_assist
variant has 1,456 bytes of runtime left, TEST_introfail 5,184.

The rig's ROM-cache view: the compiler drops `slot_owner` and `rom_miss_last`
in this mode (nothing reads them under `PCACHE1`; neither is in
`payback_rc7.nm.txt`). The pool is read from `fr_pg` (u16 per frame: page + 1,
0 = empty; frames `0..pool_rp-1` are the resident pages, then the 8 slots of the
page cache), `pool_rp`, `rom_ref` (one byte per ROM page: the CLOCK reference
bit), `pool_hand` and `rom_miss_count`.

Results with the rc7 discs as built (`tools12/build.sh`; the full US disc, or
its data track as a test image where a rig check needs it), openboot unless
noted, all times emulated (core frames / 59.94):

| Check | SwanStation | Beetle |
| --- | --- | --- |
| Hands off from the language press to the title (the GBA, which plays its films: 4,538 frames, about 76 s; rc6: never, ZOO loop) | 27.2 s | 32.7 s |
| Black between the last ZOO fade step and the first title fade step, every frame | 174 frames, 2.9 s | 209 frames, 3.5 s |
| Cross / Circle at guest frames +310, +461, +521 | title 35 guest frames later, 3.4-3.5 s; Start, +159 and +545..+590 do not skip | the same at +303, +459 (3.3-3.4 s); +527 is in the fade: no skip |
| View intro three times in a row; started at a time base of 236.0, 254.2, 254.4, 254.6, 255.3 s; white flash across 256.0 s | title back after 25.7-26.0 s every time (I1-I2 without I4: black until a key at 236.0 s, hung for good at 254.4 s) | not run |
| Power-on to the first level by pad presses | 13 PASS, level clock at 42.9 s (rc6 43.2 s) | 13 PASS, 45.4 s (rc6 45.1 s) |
| In the level (`in_level.py`): idle, walk, turn, weapons, fire, pause, death | 30 PASS | 30 PASS |
| Tank: enter, drive, turn, fire, reverse, pause, exit | PASS, renderer code unchanged | PASS, renderer code unchanged |
| Car: enter, drive (4,800 units, into a tree), steer, exit | PASS | PASS, with a pause in the car |
| Helicopter: enter, take off (L1), fly, land (L1), exit | PASS | PASS |
| Guest frames/s on foot (standing / walking), tank, car (rc6 on foot about 1.3; rc5 tank 0.48) | 7.7 / 7.6, 4.4, 4.1 | 6.1 / 6.0, 3.6, 3.3 |
| Quit from foot, tank, car; GAME OVER | clean game menu and GAME OVER pictures, no SF3 hold line | foot and tank: the same |
| Play game to the second level's city (rc6: 54-83 s, 3.4 M interpreter steps) | 13.0 s after a quit on foot (6 interpreter steps), 12.1-14.1 s after a vehicle quit (0.8 M) | 13.9 s on foot (0 steps), 12.1 s after a tank quit |
| Picture changes without a flip | level 0 (30 changes, 29 flips in 60 s); vehicles 0; second level 0; intro and menus: only the fade steps of the logos and title (menus identical to rc6) | level 0; vehicles 0; intro: fade steps |
| Radio on the full disc, 2 min walking in the level / 2 min in the menus after it | music 51 % / 95 % of the time (rc6 0 % / 96 %); page fetches 6 / 0.5 a minute (rc6 533 / 0.5); CD-audio pauses 3 / 1 a minute; longest silence 16.6 s / 3.9 s | not run |
| openboot `strict`, `irq`, `f06`; open-source BIOS | 12 PASS each; open-source BIOS 12 PASS, level at 50.6 s | `strict`, `irq`, `f06`: 12 PASS each |
| CD read speed-up 8, 10, instant seek, both | 12 PASS each | not run |
| DualShock starting digital / forced analog | ID 41 / 73, Down seen, no configuration transfer | not run |
| Memory card | save created, CRC good, a cold boot with the card lists and loads it | the same |
| Europe disc (licence area E, PAL console; PAL display since the review round) | language screen and title, picture in PAL lines 21..244 of 268 | language screen and title, picture in lines 31..254 of 288 (before: black) |

On PCSX-ReARMed (`run_all.sh`, data track of the release) the map tour gives 30
PASS; pad route, replay, save/load, state, speed and both CPU-interpreter
sessions pass. The FAILs left are by design or the rig: the intro film is not
drawn (films end as skipped), the soak's 600 s of game time and its "3D city
missing for more than a second", the assist session (8 PASS on the TEST
variant) and one vehicle check where the classifier calls the grey 3D view
'menu' (the picture shows the vehicle in the city). `in_level.py`'s own vehicle
step steers to the nearest parked vehicle, which on the accurate cores is the
helicopter: Cross does not drive a helicopter on the ground and L1 is its
take-off, on the GBA too, so its five drive checks fail there; vehicles are
judged with the `vtest` plans above.

Limits: the music plays about half the time in the level: each of the 6 holds
in 2 minutes was followed by 11-17 s of silence, because the quiet interval
(8 guest frames, doubled up to 64 when the music is held again within 64 guest
frames of coming back) sits at 64 guest frames, 8 s at the level's 7-8 guest
frames a second, plus the length of the burst of reads; now that the level
fetches about 6 pages a minute a lower ceiling would shorten the gaps (not
tried). The films are not shown. The pause
menu stays on the picture until the next 3D frame (2-4 s). After a vehicle quit
the next level start still interprets about 0.8 M steps. The game runs at about
an eighth of the GBA's speed in the level (3.9 level ticks a second of 30).
There is still no DuckStation, Sony BIOS, hardware-renderer or console run.

Review round (rc7 as shipped): the Europe disc was black on Beetle, because
the licence area makes the console PAL and the runtime always programmed the
GPU for NTSC; Beetle/Mednafen shows nothing in that case. `gpu_region()` (in
`.rtcold`, once at boot) reads the licence sector (LBA 4) and, when it names
Europe, programs PAL (GP1(08h) bit 3) with the 240 lines centred in PAL's
range (Y `2Bh..11Bh`); the US disc and data-only test discs stay NTSC. On a
PAL console the display runs at 50 Hz; the game is CPU-bound, so the intro
still takes 27.2 s of emulated time on SwanStation. Not fixed: a line of
coloured dots along the bottom picture line from the first pause on (it
predates rc7). It is drawn by `pp_obj`: the pause effect's two affine,
double-size, additive 8 bpp sprites (OAM 8 and 12, 64x64 magnified 2x at
y = 128, tiles `0x300`/`0x310`) put texels on PS1 line 231 that the GBA
does not show at row 159 (page row 159 is empty, the page quad and the CLUTs
were ruled out with marker lines in a test build). The fix belongs in the
edge rounding of affine tiles in `pp_obj` and was not made in this round.

## Stage19 rc8: rc7 + speed wave 1

rc8 merges speed wave 1 (`ps1speed` 81d4087: one clock, dispatch D1-D4,
boot/CD changes) into rc7 (`ps1play` e9791f5) and fixes what the two together
and the open issues showed. Speed is in emulated time (core frames / 59.94).

| | Problem | rc8 |
| --- | --- | --- |
| M | rc7's `.rtcold` overlapped wave 1's D1 table and D2 queue; rc7's CLOCK pool and `io_hi` time base overlapped D3 and the Stage 1 clock | One guest clock: in the release (`RTC64`/`RTC_TIMERS`) the timers count from `clk.h`'s 64-bit GBA-cycle count `G`; `io_hi` is only compiled in the virtual-clock build (round 2: `G` was computed from the 32-bit line count, see row K). The D1 table (`dsp_mcache`) and the D2 queue (`dsp_lq`) are BSS/`.sfbss` arrays, not fixed addresses. D3 keeps the ROM page table in `ROMPG` (`0x8002a000`, every build) and the rc7 CLOCK pool marks a page unmapped there, so a D3 hit still sets the reference bit. `.sfbss` is NOLOAD and cleared first in `main`. `ps1.ld` asserts every region end (runtime, `.rtcold`, ROMPG, the cold table at `0x8011c000`, ragdoll, renderer). `check_native` links all eight layouts. |
| C | Car hang at clock multiplier 5 (wave 1): entering a vehicle overwrote the renderer's code (6 words at `0x80199000`, frame 2694 in a helicopter, a traffic car froze the run at 28 ticks/s) | This is rc7's L1 (`height << 23` folded into a host address); rc8 carries rc7's `ip_km` / VRAM-fold fix over wave 1's dispatch. Renderer code unchanged in every rc8 vehicle run (tank, car k9/k14, helicopter). |
| #14 | Vehicle `k17` unknown | `k17` is the helicopter: on the GBA (mGBA) ground inputs do not move it, L takes off, A flies (85k units), L lands; the PS1 does the same. No fix needed. Parked: `k11` tank, `k17` helicopter, `k9` sports car; `k3..k7`, `k14` are traffic. |
| #15 | Map 3 at 400 % showed more picture changes than presents | A counter artifact: `g_pres` counts at the start of `present()`; every extra change is a real display flip. New `g_flips` counts display-start changes. 11 maps x 1200 frames at 400 %: 6,604 changes, 54 extra, all flips, 0 changes without a flip, 0 black. |
| B | Junk on the last picture line (231) in the pause menu, game menu and View replay | The pause effect's 2x affine sprites (OAM 8/12) put texture row 16 on line 231: the PS1 GPU rounds an interpolated texture coordinate to the nearest texel, the GBA truncates. `pp_obj` places each affine texture corner half a texel further on. The 224-line area is not cropped. Line 231 clean on SwanStation and Beetle in the pause menu, the game menu and the View replay screen. |
| R | Long music gaps (rc7 level 51 % sound, silences to 16.6 s) | `CDDA_HMAX` (= `CDDA_QMAX/2`): after a hold of 4 s or more the radio resumes after the short quiet interval (1 s) and the back-off resets; ROM page reads are never blocked. Round 2: this early resume backs off too (row H). |

Memory of the release (round 1 / rc7 in brackets): runtime ends `0x800270f0`,
3,856 bytes free (4,464 / 4,768); `.rtcold` ends `0x80029fb4`, 76 free (76 / 968);
ROMPG `0x8002a000`; page cache `0x8015e000..0x80166000`, 62 resident pages;
ragdoll 2,140 free (2,140 / 2,140); renderer ends `0x801afe2c`, 468 free (468 / 3,524).
`check_native` runtime free: Release 3,948, KPLAN test 636, SPEEDPROF 220,
virtual clock 5,884, D1CHK 2,188, D3 only 9,804, D2 only 8,652, D1 D4 5,084.
TEST_assist 544.

Speed, SwanStation, emulated time; stock = 100 % CPU and 1x CD,
recommended = `CPU_Overclock=400`, `CDROM_ReadSpeedup=10`,
`CDROM_SeekSpeedup=0`. Driving rows are level ticks/s / 3D pictures/s
(the GBA: 30 / 30).

| build | settings | language s | title s | power-on to level s | on foot | idle | tank | car | menus pictures/s (language/title/game menu) |
|---|---|---|---|---|---|---|---|---|---|
| rc7 | stock | 13.05 | 26.21 | 43.86 | 3.83 / 0.48 | 3.50 / 0.43 | 2.18 / 0.28 | 2.06 / 0.26 | 19.2 / 5.0 / 19.5 |
| rc7 | rec | 2.07 | 6.57 | 11.08 | 15.94 / 1.98 | 15.32 / 1.92 | 14.79 / 1.84 | 13.73 / 1.72 | 59.9 / 20.0 / 59.9 |
| wave 1 | stock | 10.88 | 18.30 | 27.58 | 6.12 / 1.47 | 3.70 / 0.77 | renderer overwritten | no car reached | 19.2 / 12.0 / 19.9 |
| wave 1 | rec | 1.94 | 6.27 | 9.58 | 28.62 / 16.15 | 28.52 / 15.75 | renderer overwritten | hang after entering | 59.9 / 30.0 / 59.9 |
| rc8 round 1 | stock | 11.18 | 18.67 | 27.98 | 27.74 / 10.88 | 29.02 / 12.08 | 28.97 / 13.05 | 26.63 / 8.67 | 19.9 / 12.0 / 19.9 |
| rc8 round 1 | rec | 1.94 | 6.29 | 9.66 | 29.80 / 29.62 | 29.87 / 29.80 | 29.81 / 29.61 | 29.23 / 28.29 | 59.9 / 30.0 / 59.9 |
| rc8 | stock | 11.14 | 18.57 | 27.78 | 27.57 / 11.97 | 28.54 / 11.40 | 28.81 / 12.59 | 28.77 / 9.41 (traffic car) | 19.9 / 12.0 / 19.9 |
| rc8 | rec | 1.94 | 6.26 | 9.56 | 29.85 / 29.77 | 29.90 / 29.87 | 29.71 / 29.31 | 29.85 / 29.83 (traffic car) | 59.9 / 30.0 / 59.9 |

Music, round 1, full US disc, SwanStation stock: level 91.4 % of the time
with sound, longest silence 3.3 s; menus 97.5 % (rc7: 51 % / 95 %, longest
16.6 s). The review showed that the same build without `CDDA_HMAX` gave the
same 91.4 % from that state (4 page fetches in 2 minutes): that figure was not
caused by `CDDA_HMAX`, which mattered only under steady page reads and there
cost 12-20 % of the level speed on SwanStation (row H).

### rc8 round 2: review findings

| | Finding | Fix |
| --- | --- | --- |
| H | (medium) `CDDA_HMAX` resumed the music every 4 s under steady page reads (fast driving, teleports): 19-23 resumes in 2-4 min, each a seek to the music and back that the game waits for, 12-20 % of the level ticks/s on SwanStation | The early resume backs off: when music that came back through it is held again before it has played 4 s, the hold needed for the next early resume doubles (`cdda_hmax`, up to `CDDA_HMAXX` = 32 s); music that plays 8 s sets it back to 4 s. Data reads are still never delayed. |
| K | (low) `clk_gba` computed `G` from the 32-bit `clk_lines`: at its wrap (75.8 h after power-on) TM3:TM2 stepped back about 3 h, `g_gframes` jumped by about 11,500 and the level clock stood still | `clk_hi` counts the wraps of `clk_lines` in `clk_poll`; `G = (lo*K >> 16) + (hi*K << 16)` (two 32x32 multiplies) is the exact 64-bit value. `clk_now32()` and its differences stay 32-bit. |
| D | (low) Overlay-area targets with a cold-table entry (`0x03000da8`, `OV1_INIT`) went through the D2 link and the D1 fill, which could later run overlay-0 code while the film overlay is resident | `h_miss` never D2-links an overlay-area target (a call site cannot be unlinked); it fills D1 only while overlay 0 is resident, and `ov_slots(1)` (the film overlay comes in) empties D1. Not caching them at all cost the menus 4-7 % (pad route 66 frames later on SwanStation, 114 on Beetle), so D1 keeps them. |
| G | (low, not reproduced) A bail-out at 191 m/s after a Beetle helicopter crash | The bail-out launch is halved until the sum of its absolute x and z speeds is 64 m/s or less (the sum taken unsigned). Driving bail-outs were 9-95. |

Measured on the round-2 release discs, emulated time:

- Radio under page-read stress (radspeed, a teleport every 600 frames, 2 min, level
  ticks/s): SwanStation 22.60 as built, 23.59 with the early resume disabled
  (rc7 behaviour), 25.13 radio off (round 1: 21.15 / 24.68 / 24.02); Beetle
  24.71 / 25.70 / 25.76. Every 450 frames over 4 min, SwanStation: 12.88 /
  13.74 / 14.14 (round 1: 11.19 / 14.02 / 14.14). The cost against the rc7
  behaviour is 4-6 % (round 1: 14-20 %); sound under this stress 13 % / 4 %
  (round 1 25 %), longest silence 37 s.
- Radio in normal play (radspeed without teleports, 2 min, 8 page fetches):
  SwanStation 78.0 % sound, longest silence 5.3 s, 27.95 ticks/s; with the
  early resume disabled 69.5 %, 16.9 s, 28.18. Beetle 82.2 %, 4.9 s, 28.94;
  disabled 80.4 %, 14.9 s, 29.05. music.py (level, then menus): SwanStation
  stock 78 % / 94 %, recommended 95 % / 96 %; Beetle stock 82 % / 97 %,
  recommended 80 % / 93 %. The level share depends on the state (8 fetches in
  these 2 minutes against 4-5 in round 1's state, which gave 91 %).
- Clock: `clk_lines` moved to 20 s before its wrap (rig intervention): the
  level clock keeps running (1,771 ticks in the last 60 s of 10 min on
  SwanStation, 1,796 of 2 min on Beetle), `g_gframes` advances with the frames,
  `clk_hi` = 1. The TM3:TM2 pair wrap: clock recovers (as round 1).
- View intro after a level (both cores): D1 held `0x03000da8` in the level
  and at the title, held no overlay-area key while the film overlay was
  resident, back at the title after 1,020 / 1,110 frames, Play game works.
- Pad route to the level: SwanStation 1,665 frames (27.78 s), Beetle 1,615;
  recommended 573 / 873 (round 1: 1,677 / 1,611 / 579 / 871).

Verified on the round-2 release discs (SwanStation and Beetle unless noted):
the static gates (`mips1_lint`, gpuwait, loaddelay, `prepare --check`, 71
unit tests, `check_native`, `check_intro_site`, `disp_patch_check`,
`verify_inputs` 40/40, `rtcold_proof`); pad route 13/13 at stock and
recommended; the two boot logos and the title (own `logos.py`); tank, a
traffic car (SwanStation stock and recommended, Beetle stock) and the
helicopter (enter, fly, get out; renderer intact); quit from foot, tank, car
and helicopter, a second level; GAME OVER (SwanStation); the in-level session
35/35 (SwanStation; the man is moved by the rig and held there for 30 frames
before L1, and entered the traffic car next to him); flicker in the level and
while driving (0 changes without a flip, 0 black), the 11-map scan (6,600
changes, 0 without a flip); memory card save and cold-boot load; invariant
soaks (code, page pool, pages equal to `ROM.BIN`, interpreter stacks, D1
overlay keys, black pictures): SwanStation stock 30 min, Beetle stock 20 min,
SwanStation recommended 30 min, all clean; a 30-minute soak at recommended
settings (1,800 s of game time, no fault); the Europe disc to the title on
both cores and to the level (Beetle; SwanStation reaches the level, its city
classifier misreads the PAL picture, the picture shows the city).
Expected FAILs: `boot_to_title` (5: the GBA's third logo and the intro film
are the film overlay, which this port skips, rc7 design I2; its logo samples
at fixed GBA frames land on fades and the title), the `clkprobe` control run
(a jump of one hour that leaves TM3:TM2 in its upper half: the game stops its
clock there, as on the GBA), the soak's "3D missing 10 s" (the man stood
against a grey wall, picture viewed), the TEST_assist level check "three
lives" (the assist takes a mode with five lives). Open: the intro film still
does not play, the pause picture lingers 2-4 s after the pause menu.

## Stage19 rc9: pause, Credits, renderer room

rc9 is rc8 (bd3b080) plus five changes, and the fixes of its review (below). Speed is in emulated time (core
frames / 59.94); stock = SwanStation 100 % CPU and 1x CD, recommended =
`CPU_Overclock=400`, `CDROM_ReadSpeedup=10`, `CDROM_SeekSpeedup=0`.

| | Problem | rc9 |
| --- | --- | --- |
| P | The paused picture stayed 2-4 s after Return to game at stock | The cause was the CD: resume ran interpreted resume code and pause graphics from about 25 ROM pages, one seek each. `PZBLOCK`: the 59 pages that pause and resume need are one file (`PAUSE.BIN`), read with one CD read while the menu is up (`pz_load`). Review fix: only after Start in a running level (`pz_arm`; both triggers also check the clock, the entity table and a quiet stretch in `pz_ok`), never for a clock that stands for another reason; the first build read it in the Credits and, on Beetle at 400 %, in play (a 100-frame freeze). SwanStation stock, frames after Cross: walked level clock 189 -> 31, new picture 207 -> 36; PR #23 probe clock 142 -> 48, first playable picture 185 -> 84; in the tank 140/182 -> 66/88. Recommended: probe 7 / 10. Beetle stock (walked): clock 60, picture 70 from the final build's level state (96 / 123 from the first build's; CPU bound there; the PR #23 probe's own pad route does not reach the level on Beetle). |
| C | Credits slow, and never back at the title on the accurate cores | ROM page thrash before the first level: until a level starts the 8 page slots are a FIFO, and the Credits' interpreted text code cycles through more pages than that (3,318 misses in 10 min, 1,186 of about 2,200 guest frames). `POOL_THRASH=32`: a ring of the last 16 evicted pages counts refetches; `pool_refetch` is a level (+1 per refetch, -1 per other fetch, -4 while the menu pool is on), and at 32 the CLOCK pool (`rom_pool`) turns on as in a level. Review fix: the first build counted refetches for the whole session and kept the pool for good, so a minute of Credits slowed the route to the level after it from 518 to 806 frames. The menu pool now goes off again at level 0 or after 60 pictures without a fetch; the FIFO, page pairs and resident set come back (a resident page the hand gave away is read into its own frame at its next miss). After a minute of Credits and View intro the route is 562 frames (rc8 518), Beetle 556 (526); the pad route is unchanged. Credits to the title: SwanStation stock 320 s (rc8: not after 600 s), Beetle stock 380 s (360 s with the first build's pool for good), recommended 100 s (rc8 130 s). The GBA (mGBA): 7,900 frames = 132 s. At stock the remaining gap is CPU: 11.7 M interpreter steps for the Credits. |
| R | Renderer room: 468 bytes free | The sine table is kept as a quarter wave (1,025 entries, `fsin` folds the index), bit-exact with the full table (host test, 4 M angles). Renderer 468 -> 6,304 bytes free. `-Oz` for the renderer gave 16,132 free but cost 12 % of the 3D pictures/s at stock and was not taken. Map tour (11 maps, start views) against rc8: the 3D picture is the same where the camera had settled; differences are the welcome text, the fist icon and the camera of maps 0, 3 and 4 (the two states start at different level times). 6,600 changes in the 11-map scan, 0 without a flip, 0 black. |
| F | Intro films | Measured with the TEST build `FILMTEST` (the films interpreted): at recommended settings the player draws 2.5 full-picture equivalents per second against the GBA's 23.3, and the PPU has no bitmap mode 3 (black picture). Not feasible this round; the release still skips the films, and Cross still skips. |
| T | Rig: `check_native` | Links the release runtime with `PZBLOCK` and `POOL_THRASH`; the fixture `pz_pages.h` has 60 placeholder pages (release size). The KPLAN test layout, like `TEST_assist`, has neither. |

The rig fixes are on the branch `rig-fix` (from bd3b080): `_syms_match`
accepts a packed `PSX.EXE` (`exe_image()` unpacks it like the build's
unpacker; `tests/test_exepack_syms.py`); SwanStation save states: every state
the core refused to load ('unserialize failed') had timing events with a
negative time since their last run (frames where the runtime waits for a CD
sector, at every setting, with and without a card), but most such states load
(the review loaded 137 of 138), so `save_state_file` steps past such frames and
`load_state_file` tries the core first and names the cause only when it
refuses (`tests/test_swanstation_state.py`); `in_level` drives a ground vehicle
instead of the helicopter, which flies with other controls.

Memory of the release (rc8 in brackets): runtime ends `0x80027b90`, 1,136
bytes free (3,856); `.rtcold` 76 free (76); ragdoll 2,140 free (2,140);
renderer ends `0x801ae760`, 6,304 free (468). `check_native` runtime free:
Release 1,212, KPLAN test 636, SPEEDPROF 220, virtual clock 5,884, D1CHK
2,188. TEST_assist (no pause block, no menu pool) 544.

Speed, SwanStation, emulated time (driving rows: level ticks/s / 3D pictures/s):

| build | settings | language s | title s | power-on to level s | on foot | idle | tank | car | menus pictures/s (language/title/game menu) |
|---|---|---|---|---|---|---|---|---|---|
| rc8 | stock | 11.14 | 18.57 | 27.78 | 27.57 / 11.97 | 28.54 / 11.40 | 28.81 / 12.59 | 28.77 / 9.41 (k0) | 19.9 / 12.0 / 19.9 |
| rc9 | stock | 11.14 | 18.57 | 27.81 | 27.39 / 12.00 | 28.49 / 11.25 | 29.17 / 13.27 | 28.23 / 9.23 (k3) | 19.9 / 12.0 / 19.9 |
| rc8 | rec | 1.94 | 6.26 | 9.56 | 29.85 / 29.77 | 29.90 / 29.87 | 29.71 / 29.31 | 29.85 / 29.83 (k6) | 59.9 / 30.0 / 59.9 |
| rc9 | rec | 1.94 | 6.26 | 9.56 | 29.87 / 29.79 | 29.90 / 29.87 | 29.61 / 28.93 | 29.65 / 29.47 (k6) | 59.9 / 30.0 / 59.9 |

Pad route to the level (frames): SwanStation 1,667 (rc8 1,677), recommended
573 (579); Beetle 1,606 (1,611), Beetle at 400 % 1,166 (1,168). After a minute
of Credits and View intro (review tour): SwanStation 562 (rc8 518), Beetle
556 (526). View intro in the title session: 846 / 866 frames (rc8 852 / 884).

Verified on the final rc9 discs (after the review fixes): the static gates
(`mips1_lint` 55,865 words, gpuwait 15/15, loaddelay 0, `prepare --check`, 71
unit tests, `check_native`, `check_intro_site`, `disp_patch_check`,
`verify_inputs`, `rtcold_proof`); disc layout (15 tracks, no song 3) and
`chdman verify` of both discs; boot to the title on both cores (the same 5
expected FAILs as rc8: logos and film are the skipped film overlay); pad route
13/13 at stock and recommended on both cores; `in_level` on SwanStation,
Beetle and recommended: every drive check passes with the tank, the only
FAILs are the picture classifier on the grey concrete of the tank's corner
(pictures viewed: the city is drawn) and, on SwanStation stock, the idle
push by a pedestrian (game behaviour, as before); tank on both cores, the
sports car (k9), the helicopter; quit from foot and from the tank, a second
level; flicker in the level and while driving (0 without a flip, 0 black), in
the menus (1,640 / 1,633 changes, 0 extra) and the 11-map scan (6,600
changes, 0 without a flip, 0 black); memory card save and cold-boot load on
both cores, rc8's card loads; music (level / menus): SwanStation 90 % / 98 %,
recommended 95 % / 94 %, Beetle 77 % / 95 %; Credits to the title: SwanStation
320 s, recommended 100 s, Beetle 380 s (the menu pool goes on and off 3 times);
the review's cases: no pause block read in play without Start (SwanStation
stock and recommended, Beetle stock and 400 %), one per pause, none in the
Credits or at game over, the Credits followed by a level with pauses, the
death/respawn run (game over on the last life as expected); the pause
numbers (SwanStation stock walked clock 31 / picture 36 frames, tank 66 / 88,
recommended 13 / 16, PR #23 probe 48 / 84 and 7 at recommended; Beetle stock
60 / 70); a 30-minute soak at stock and at recommended (no fault; the
"3D missing" stretches are the man and a limo at grey walls, pictures
viewed); the Europe disc to the title on both cores (the bin rebuilt for the
test has the release's SHA-256). Speed rows above are unchanged against the
first rc9 build.
Known, not changed: a Cross tap shorter than a guest frame can be lost in
the pause menu (the guest reads the pad once per frame of its own; seen at 9
emulator frames per guest frame with a close wall behind the menu: 20 of 30
tap offsets of 6 frames taken there, 24 of 24 elsewhere); the same mechanism
as rc8.
Open: the intro films; Credits at stock take 2.4x the GBA's time; the pause
return at stock is 0.6 s walked but 1.4 s in the PR #23 probe.

## Stage19 rc10: the final release of the original game

rc10 is rc9 (c8bf431) plus speed wave 2 and is the final release of the original Payback port (the Star-FlyBack
mods come next, on top of it). Speed is in emulated time (core frames / 59.94); stock = SwanStation 100 % CPU and
1x CD, recommended = `CPU_Overclock=400`, `CDROM_ReadSpeedup=10`, `CDROM_SeekSpeedup=0`. Where the time went at
stock before the changes: `rc10/PROFILE.md` in the work area (one level picture 1,399 hblank lines on foot, a quarter
of it the CPU waiting for the GPU and the vertical blank; a menu picture 774 lines, mostly a polled VRAM read-back).

| | Change | Flag (all on in `tools12/build.sh`, `RC10F=` turns them off) |
| --- | --- | --- |
| D | The 2D layer's full-screen backdrop is read back from VRAM by DMA2 (16-word blocks, as for uploads) instead of a polled word loop | `PP_RBDMA` |
| U | CLUT and OBJ tile uploads only when the palette (exact compare) or the OBJ tiles changed (rc10.2: two nonlinear per-word checks per 2 KiB block, every used block uploaded again within 2 s) | `PP_DIRTY` |
| R | Blits read ROM pages that are already in RAM directly | `PP_ROMDIRECT` |
| I | The ring replay `ppu_flush` lives in the renderer region (runtime room for D/U/R) | `PP_INSF` |
| A | Asynchronous level picture: `present()` sends the 3D list and returns; the next present finishes it (2D layer, `pres_finish`) and the flip is done at a poll point that falls in the first 16 lines of a vertical blank (renderer loops, `io_read`, the ring replay), or the old way (`fl_sync`) before anything is drawn into the shown buffer; a picture stays on screen for at least two vertical blanks (`FL_MINL`). Every GP0 command waits for DMA2 first | `PRES_ASYNC` |
| Q | The limiter's elapsed time is rounded up to whole 2-frame steps from 5 units on (was 6), so an iteration of 5 units costs no game time | `RTC_QUANT_MIN=5` |

Tried and not taken: a carry of the rounded-down remainder into the next limiter read (`RTC_CARRY`: 16.8 pictures/s on
foot but the game clock fell to 24 ticks/s, because the game's own wait reads restart from the shown time).

Review fixes (7f139f6; the release below is built from it):
- Frame pacing (`PRES_ASYNC`, medium). The first rc10 build flipped a waiting level picture at the first vertical blank a poll
  point saw, so after a late flip the next picture could replace it after one 60 Hz frame: 4-13 % of the level pictures with
  an overclock were shown for a single frame (rc9: 0 % at 200 %), a visible judder at the recommended settings. Now
  `fl_poll` and `fl_sync` flip only when the shown picture has been up for at least two vertical blanks (`FL_MINL` 400 lines
  since the last display-start change; flips land within 16 lines after a blank begins, so one blank apart is 247-279 lines,
  two blanks 510-542, PAL 297-329 / 610-642). `fl_nhold` counts the blanks passed up. Measured with per-frame video
  hashing (`rc10/qa/tools/rv.py`, the review's tool): pictures shown for exactly one frame 0.0-0.1 % at every setting on
  both cores (tables below); before the fix, on the review's states, 200 % CD 2x 9.9 % walking / 12.9 % idle, 400 % 2.6-6.1 %,
  Beetle 400 % 7-8 %.
- OBJ tile change detector (`PP_DIRTY`, medium). The first hash (rotate by 5 and xor, plus a sum) repeated every 32 words, so
  a 16x16 sprite's tiles moved or swapped by 4 tiles kept the hash and the texture upload was skipped. Now djb2 (h*33+w) and
  sdbm (h*65599+w), shifts and adds only; `ps1/tests/test_objhash.py` checks the review's two cases and random whole-tile
  moves and swaps against a copy of the C expression. Menu speed unchanged (22.0 / 15.1 / 21.8 at stock). Both were still
  linear: replaced in rc10.1 (below).
- Read-back DMA (`PP_RBDMA`, low): `pp_vread_rows` now uses the same 16-word blocks plus one remainder block as the uploads
  (`gpu_dma_x`), not one block of up to 9,600 words.
- Release notes (low): speeds are now given per core and as measured ranges (below and `ps1/RELEASE.md`).

Memory (rc9 in brackets): runtime ends `0x800272d0`, 3,376 bytes free (1,136); `.rtcold` 8 free (76); ragdoll
2,140 free (2,140); renderer ends `0x801aff30`, 208 free (6,304: the ring replay and the poll points moved in).
Budget for the Star-FlyBack mods (review, low): `.sf` and `.rtcold` are full. The largest block that can move is
`ppu_flush` (5,884 bytes in `.sf`, more than the runtime's 3,376 free), so the mod work has to start by making room:
e.g. build without `PP_INSF` and move other runtime code out, or give `.sf` part of the draw-ring slack after measuring
it. No mod code was added in rc10.

Speed, SwanStation, emulated time (level rows: ticks/s / 3D pictures/s from the rig's scenes; the GBA runs 30 ticks/s;
the car rows drive whichever car the session finds, kind in brackets, so they are not comparable between rows; rc9 rows
from the first rc10 table, rc9 was not rebuilt):

| build | settings | language s | title s | power-on to level s | on foot | idle | tank | car | menus pictures/s (language/title/game menu) |
|---|---|---|---|---|---|---|---|---|---|
| rc10 | stock | 11.08 | 18.44 | 27.58 | 28.10 / 13.82 | 28.62 / 14.17 | 29.67 / 14.77 | 25.85 / 12.11 (k7) | 22.0 / 15.1 / 21.8 |
| rc9 | stock | 11.14 | 18.57 | 27.81 | 27.39 / 12.00 | 28.49 / 11.25 | 29.17 / 13.27 | 28.23 / 9.23 (k3) | 19.9 / 12.0 / 19.9 |
| rc10 | 150 %, CD 1x | 11.01 | 17.15 | 24.09 | 27.29 / 20.90 | 28.00 / 22.62 | 26.87 / 17.54 | 29.17 / 14.43 (k16) | 34.1 / 20.1 / 34.4 |
| rc9 | 150 %, CD 1x | 11.01 | 17.17 | 24.94 | 27.54 / 14.12 | 28.87 / 14.33 | 28.85 / 14.35 | 28.59 / 13.77 (k9) | 29.9 / 15.0 / 29.9 |
| rc10 | 150 %, CD 2x | 8.54 | 14.43 | 21.14 | 27.79 / 17.25 | 28.12 / 14.92 | 24.42 / 14.75 | 28.03 / 18.42 (k13) | 34.1 / 20.1 / 34.4 |
| rc9 | 150 %, CD 2x | 8.61 | 14.45 | 21.59 | not run (state not saved) | | 29.59 / 14.77 | 27.95 / 13.59 (k13) | 29.9 / 15.0 / 29.9 |
| rc10 | 200 %, CD 1x | 11.54 | 17.57 | 23.77 | 28.77 / 27.04 | 28.54 / 26.05 | 25.16 / 20.58 | 26.59 / 24.18 (k0) | 34.4 / 29.7 / 34.4 |
| rc9 | 200 %, CD 1x | 11.61 | 17.67 | 24.24 | 27.24 / 16.90 | 27.69 / 16.24 | 29.29 / 15.98 | 27.07 / 16.94 (k10) | 30.0 / 20.0 / 30.0 |
| rc10 | 200 %, CD 2x | 9.21 | 14.95 | 21.02 | 28.95 / 27.07 | 28.69 / 26.57 | 29.21 / 27.31 | session found no car | 34.4 / 29.7 / 34.4 |
| rc9 | 200 %, CD 2x | 9.28 | 15.10 | 21.27 | 27.39 / 24.22 | 27.74 / 21.57 | 28.97 / 15.88 | 28.45 / 14.07 (k3) | 30.0 / 20.0 / 29.9 |
| rc10 | 300 %, CD 1x | 13.01 | 18.94 | 24.31 | 27.94 / 26.52 | 29.12 / 28.49 | 29.87 / 29.77 | 27.11 / 25.71 (k5) | 59.9 / 30.5 / 59.9 |
| rc10 | 300 %, CD 2x | 10.68 | 16.38 | 21.65 | 28.09 / 26.70 | 29.09 / 28.47 | 29.89 / 29.77 | 28.93 / 28.15 (k6) | 59.9 / 30.5 / 59.9 |
| rc10 | recommended | 1.94 | 6.27 | 9.48 | 29.95 / 29.97 | 29.95 / 29.95 | 29.89 / 29.73 | session found no car | 59.9 / 59.3 / 59.9 |
| rc9 | recommended | 1.94 | 6.26 | 9.56 | 29.87 / 29.79 | 29.90 / 29.87 | 29.61 / 28.93 | 29.65 / 29.47 (k6) | 59.9 / 30.0 / 59.9 |

Pacing, 60 s from the same level states, every video frame hashed (`rv.py`: ticks/s / picture changes seen in the video
per second / share of pictures shown for exactly one 60 Hz frame; walk = Cross with a Left turn every 6 s; 0 changes
without a flip and 0 black frames in every run):

| core | settings | walk | idle | tank driving |
|---|---|---|---|---|
| SwanStation | stock | 26.12 / 12.57 / 0.0 % | 28.02 / 13.69 / 0.0 % | 28.32 / 12.70 / 0.0 % |
| SwanStation | 150 %, CD 1x | 26.11 / 19.31 / 0.0 % | 27.82 / 26.44 / 0.0 % | |
| SwanStation | 150 %, CD 2x | 27.02 / 14.59 / 0.1 % | 27.69 / 15.83 / 0.1 % | |
| SwanStation | 200 %, CD 1x | 27.62 / 24.64 / 0.0 % | 28.27 / 27.27 / 0.0 % | |
| SwanStation | 200 %, CD 2x | 27.94 / 24.09 / 0.0 % | 28.54 / 27.59 / 0.0 % | |
| SwanStation | 300 %, CD 1x | 27.47 / 26.17 / 0.0 % | 28.06 / 27.17 / 0.0 % | |
| SwanStation | 300 %, CD 2x | 27.46 / 25.87 / 0.0 % | 28.35 / 27.44 / 0.0 % | |
| SwanStation | recommended | 29.95 / 29.97 / 0.1 % | 29.95 / 29.97 / 0.1 % | 29.94 / 29.89 / 0.0 % |
| Beetle | stock | 28.14 / 11.24 / 0.0 % | 29.72 / 14.80 / 0.0 % | 27.26 / 10.77 / 0.0 % |
| Beetle | 400 %, CD 10x | 28.67 / 28.21 / 0.0 % | 29.37 / 29.05 / 0.0 % | 28.11 / 26.84 / 0.0 % |

So the game speed per core and setting is: stock 26-29.7 ticks/s (87-99 % of the GBA; walking 87-94 %), 200 % 27.6-29.0,
recommended 29.9-29.95 on SwanStation and 28.1-29.4 on Beetle at 400 % (27-29 pictures/s there). The level clock stands
still in the pause menu on both cores (rv pause runs: e.g. 224 for 12 s at SwanStation stock, 1128 on Beetle).

Targets of this round at stock, and where they stand:
- 24 3D pictures/s at 29+ ticks/s on foot, idle, tank and car: not reached. 12.6-14.8 pictures/s (rc9 9.2-13.3), about
  10 short. The game's limiter steps in 2-frame units, so 24 pictures/s needs most iterations within 33 ms = 526 hblank
  lines; the renderer's own CPU work is 420 lines and the guest logic 200, so 100 % CPU cannot get there without a
  renderer about twice as fast. From 200 % CPU the level runs at 24 to 27 pictures/s; 300 % within 1 to 4 pictures/s
  of the GBA; 400 % (recommended) is the GBA's 30/30 on SwanStation.
- Menus 30+ pictures/s: not reached at stock (22 / 15 / 22, rc9 20 / 12 / 20); reached from 150 % (34 / 20 / 34;
  the title animates at its own rate) and 300 % (60 / 30 / 60).
- Pause return under 30 frames: not reached on the final discs. SwanStation stock walked: clock 35, first changed picture
  3 frames after Cross (the menu leaving; the moving level follows the clock), tank 83 / 121, PR #23 probe 73 / 90,
  Beetle 69 / 75 (probe 84 / 92); recommended 12 / 15 (probe 7 / 9). rc9: 31 / 36, tank 66 / 88, probe 48 / 84,
  Beetle 60 / 70. The time is the CD: after the return the pages the pause menu pushed out are read again one by one
  (9-12 misses of about 11 frames each), and which pages those are changes from run to run.
- Route to the level no slower than rc9: 27.58 s (rc9 27.81 s); pad route 13/13 at stock and recommended on both cores.
- Credits closer to the GBA's 132 s: SwanStation stock 300 s (rc9 320 s), Beetle 340 s (380 s), recommended 100 s
  (100 s). Still CPU: 11.7 M interpreter steps.

Verified on the final rc10 discs (built from 7f139f6; `rc10/logs/v5.log`): the static gates (`mips1_lint` 56,827
words, gpuwait 15/15, loaddelay 0, `prepare --check`, 74 unit tests, `check_native` with clang 18,
`check_intro_site`, `disp_patch_check`, `verify_inputs`, `rtcold_proof`, `tools/check.py`); disc layout and
`chdman verify` of both discs; boot to the title on both cores (the same 5 expected FAILs as rc9: logos and film are
the skipped film overlay); pad route 13/13 at stock and recommended on both cores; `in_level` on SwanStation (34/1),
Beetle (33/2) and recommended (32/2): every game check passes; the FAILs are the rig's: the picture classifier calls
the tank view a menu (the saved pictures show the city drawn around the tank) and at recommended the state faces a
wall; on Beetle the man was pushed 377 units during the idle wait (an idle run of 1,500 frames from the same state
shows two pushes at clock 1280 and 1399, health unchanged: the city's traffic, no input); tank on both cores and at
recommended, the sports car (k9), the helicopter (k5: no parked k5 in the state, as rc9); quit from foot (both cores)
and from the tank (stock and recommended), a second level; flicker in the level and while driving on both cores (0
changes without a flip, 0 black); menus 2,178 / 2,189 (SwanStation) and 2,175 / 2,186 (Beetle) picture changes /
flips, 0 without a flip, 0 black (the `g_pres`-based `flicker.py` reports 527 / 511 "extra": a present now starts
before the previous flip is sampled); the 11-map scan (6,605 changes, 0 without a flip, 0 black; `maps.py` map 1 as
rc9); memory card save and cold-boot load on both cores, rc8's and rc9's cards load; music (level / menus):
SwanStation 83 % / 97 %, recommended 95 % / 94 %, Beetle 69 % / 95 %; Credits to the title on SwanStation, Beetle and
recommended; the pause numbers above; 30-minute soaks at stock and recommended and 15 minutes on Beetle (no fault, no
black picture, no lost 2D command; the "3D missing" stretches are close walls and grey plazas, the saved pictures show
the city); the Europe disc to the title on both cores (the bin rebuilt for the test has the release's SHA-256); the
TEST_assist disc reaches the level by itself (5 lives, as rc9's test build).
Known, not changed: the intro films are skipped (Cross still skips); a Cross tap shorter than a guest frame can be
lost in the pause menu (as rc8/rc9). The PR #23 probe FAILs on Beetle with the clock 21 -> 26: the probe reads the
clock before it presses Start, and the game runs on until the pause menu is up (on Beetle 60 frames after the press,
`pdiag`); once the menu is shown the clock stands still on both cores (rv pause runs above), so this is the probe's
order of reads, not a running clock.

### rc10.1: OBJ tile check without linear cancellation (review of PR #26)

The PP_DIRTY check above (djb2 h*33+w and sdbm h*65599+w) was linear with odd multipliers: adding 2^31 to any two of the
4,096 tile words changed neither hash (review: `a=[0]*4096; b[0]^=b[32]^=0x80000000`, both 0x016a1505), so the 16 KiB
upload was skipped and stale sprite graphics could follow. Fixed in 5f34116 + b760a90; the release discs are rebuilt
from b760a90 under the same names (`payback_rc10*`).
- Real change tracking is not possible cheaply: the translated code writes OBJ VRAM with plain stores to host addresses
  (t2m relocates the guest's 0x06xxxxxx constants to the VRAM shadow at 0x80181000), so no write passes the runtime.
- `pp_objck` (ppu12.h): check A per pair of words `a=G(a+w0); a=G((a+w1)*0x9e3779b1)`, `G(x)=x^(x>>15)` (nonlinear: the
  shift feeds bit 31 into the next add and multiply) and check B = djb2 per word, the independent second check that is
  the safety net; 64 bits compared, upload when either differs. Every step of A and B is a bijection of its state, so a
  change of any one word always changes both. Hand-scheduled MIPS I loop (one MULTU per two words, B in its shadow):
  28.3-28.8 hblank lines per call at stock against 34.2-34.5 for the rc10 hash (OBJH_PROF test build); uploads as rc10
  (none in the menus, 8 per minute walking).
- A timed forced upload was built and measured and not taken: the title menu's present sits on a vertical-blank boundary,
  and a full upload every 4 / 8 / 16 presents cost 14.17 / 14.63 / 14.87 title pictures/s at stock (rc10 15.07) and
  47.6 / 52.9 / 55.9 at the recommended settings (rc10 59.34), each forced upload making its present miss a blank (a
  hitch); one 16-row block per present in turn 13.03 / 54.6. The first rc10.1 commit (sdbm as B, forced upload every 4)
  fell to 12.77 / 39.77 and was replaced before release.
- `ps1/tests/test_objhash.py` cuts `pp_objck` and the upload decision out of ppu12.h, runs the C on the host and the MIPS
  loop under Unicorn (checked against the C and a Python model): the review's fixture, bit-31 pairs at every distance from
  word 0, 3,000 random bit-31 pairs/triples, 3,000 single-bit flips, 3,000 multi-word changes, tile moves and swaps,
  3,000 changes built to cancel A (B must see each), the upload decision. Mutating the asm, dropping G, or deciding on
  B alone makes it fail.
- Memory: runtime ends `0x80027370`, 3,216 bytes free (rc10 3,376); ragdoll 2,140 and renderer 208 free, unchanged.
- Verified on the rebuilt discs (`rc10/logs/v6.log`, gates `rc10/logs/gates101.out`): static gates as above (56,867 words,
  0 R3000A faults, 0 load-delay hazards, gpuwait 15/15, 81 unit tests, `check_native`, `verify_inputs`, `rtcold_proof`,
  `tools/check.py`), disc layout and `chdman verify` of both discs; boot to the title on both cores (the same 5 expected
  FAILs); pad route 13/13 at stock and recommended on both cores; `in_level` SwanStation 34/1 (the rig's tank-view
  classifier FAIL, as rc10); on Beetle the full session passed its 22 checks up to the vehicle step, then the walk of 87
  cells to the parked tank across traffic cost the two lives the death step had left: the game's GAME OVER screen, drawn
  correctly, and the rig stopped on the missing player (`runs/r101_be_inlevel_np`); without the death step 31/1, the same
  classifier FAIL (`runs/r101_be_inlevel_veh`; the 5f34116 discs: 34/1); tank on both cores and recommended 7/7; level flicker both cores 2/2; menu flicker
  against `g_flips` 2,178 / 2,189 (SwanStation) and 2,175 / 2,186 (Beetle), 0 without a flip, 0 black (identical to
  rc10); memory card save and cold-boot load on both cores; TEST_assist reaches the level by itself.
- Speed, SwanStation, emulated time: menus at stock 21.97 / 15.10 / 21.84 pictures/s (rc10 21.97 / 15.07 / 21.84),
  recommended 59.94 / 59.94 / 59.94 (rc10 59.94 / 59.34 / 59.94); power-on to level 27.58 s (27.58). Level rows move
  with the route the code timing gives (each disc saves its own level state): stock foot 27.05 / 13.72, idle
  28.22 / 13.92, tank 29.65 / 14.81, car 25.77 / 12.25 (rc10 28.10 / 13.82, 28.62 / 14.17, 29.67 / 14.77,
  25.85 / 12.11); recommended foot 29.95 / 29.94, idle 29.95 / 29.95, tank 29.83 / 29.43 (rc10 29.95 / 29.97,
  29.95 / 29.95, 29.89 / 29.73). Side by side from one power-on route each on data-only test discs (rc10 rebuilt, which
  reproduces the rc10 rows exactly, against rc10.1), eight 60 s level windows: 13.79 against 13.62 pictures/s mean
  (-1.2 %; single windows -5.9 % to +1.3 %, while one build alone spreads 12.6-14.7 between windows; the
  CPU work of the check itself fell by 5.7 lines per present).
- Per-frame pacing (`rv.py`, 60 s): pictures shown for one frame 0.0-0.2 %, 0 changes without a flip, 0 black, SwanStation
  stock walk / idle / tank / pause 12.62 / 13.72 / 12.02 / 10.07 pictures/s, recommended 29.97 / 29.97 / 29.85 / 24.14;
  Beetle stock 12.10 / 14.39 / 10.12, recommended 28.60 / 29.05 / 24.86 (walk / idle / tank).

### rc10.2: OBJ tile check per block, two nonlinear mixers, refreshed within 2 s

An independent attack on rc10.1's check found structured misses: an edit confined to the top nibble of words (one 4 bpp
pixel of column 7 moved by an even number of rows: about 1 in 744 such edits), the pair w0+d / w1-33d (about 1 in 3,000),
a deterministic 4-word change with 6 bit flips, and no time bound (a miss stayed on the screen for good). Fixed in
61a94e7 + e66dd27; the release discs are rebuilt from e66dd27 under the same names (`payback_rc10*`).
- `pp_objck` (ppu12.h) checks each block of 64 tile slots (512 words, 16 rows of either texture) with two independent
  per-word mixers: A `a=(a+w)*0x85ebca6b; a^=a>>15`, B `b=(b^w)*0x27d4eb2f; b^=b>>13` (different multipliers, 3 and
  7 mod 8, both 3 mod 4, so neither is 1 modulo any power of two above 2; different shifts; a right xorshift after every
  multiply). 64 bits per block are compared; a block is uploaded when either differs. Hand-scheduled MIPS I loop (two
  MULTU per word, no MULT within two instructions of an MFLO, load delays filled), 24 instructions per pair of words.
- Only the blocks the drawn sprites use are checked (`pp_objmask`: the same filters as the draw loop) and only changed
  blocks are uploaded. Time bound (`pp_objdec`): a used block older than 1.5 s is uploaded again, one per present, and
  every used block older than 2 s is uploaded on that present, so any miss is gone from the screen within 2 s of
  presents. Rolling per block was taken over "everything every 2 s" and over no refresh: the menus measured within 1 %
  of each other (SwanStation stock), and rolling never puts the whole upload into one present.
- Why rc10.1's timed upload cost title pictures: the title and the menus draw four 64x64 double-size affine 8 bpp
  sprites over all 512 tile slots, and all their tiles are index 0. Their 256 transparent quads cost about 110
  GPU-paced lines per present, which left the title iteration a few lines short of a vertical blank (PPSTAMP: vsync wait
  55 -> 221 lines with +6.5 lines of check), so any extra work made the present miss its blank. pp_obj now records
  which tiles were all index 0 when their block was uploaded (`pp_obj_z`) and sends no quad for them (the picture is the
  same: texel 0000h draws nothing). That more than pays for the stronger check (35 lines per present on SwanStation,
  rc10.1 28.5; Beetle, which times MULTU, 65).
- What the check guarantees: a change of any single word of a used block always changes both checks (every step is a
  bijection of the state), so it is always uploaded. Any change that both checks miss is uploaded again within 2 s.
  What it does not guarantee: two or more changed words can in principle collide in both 32-bit checks (no hash of 64
  bits can rule that out); the search below found none in 150 million structured tries, and a change deliberately
  built from the stored check state could still cancel both, for at most 2 s.
- Tests (ROM-free): `ps1/tests/objck_search.py` (C harness `objck_search.c`) cuts the check out of ppu12.h and searches
  15 classes: random sparse edits (anywhere / within 64 words), 4 bpp and 8 bpp pixel moves and swaps along every
  column, top-nibble and top-byte zero-sum / flip / swap pairs at every distance 1..64, two-word +d / -d*k pairs for 16
  multiplier relations, changes built to cancel A (B must see them) and to cancel B (A must see them) next to each other
  and up to 64 words apart, the attack's 4-word construction generalised plus its exact shape, tile and sprite moves,
  copies and swaps, in-tile edits, the same bit in two words at every distance. `--tries 10000000`: 10 M tries per class,
  0 misses (61 s; the built classes cancel one check almost every time and the other check sees every one). A single
  check was equal 1 time in class 6 and 53 / 214 times in class 14 (a bit-31 / bit-30 pattern per chain); the different
  shifts keep the two from cancelling together. `ps1/tests/test_objhash.py` (14 tests, 8 s): the constants rule, C =
  Python model, a 20,000-per-class search, the MIPS loop under Unicorn against the C on dumped samples of every class,
  a schedule checker on the disassembly (MULT/MFLO distance, load delays), the rc10.1 attacks (top nibble, w0+d/w1-33d)
  and the review fixture, single-word changes, the upload decision and the 2 s bound simulated at 1-60 presents/s, the
  block mask against the drawn tiles, the zero-tile map. Eight mutations of the C, the asm, the decision and the mask
  are all caught.
- e66dd27 made the new code smaller after `check_native` found the Test (KPLAN) and SPEEDPROF layouts overflowing the
  runtime: one 24-word zero map written a word at a time, one repack loop for both textures, and the non-PP_DIRTY path
  back to rc10.1's per-texture use test (it uploads every block anyway).
- Memory: runtime ends `0x80027970`, 1,680 bytes free (rc10.1 3,216); ragdoll 2,140 and renderer 208 free, unchanged.
- Verified on the rebuilt discs (`rc10/logs/v7_e66dd27.log`, gates `rc10/logs/gates/`): static gates (57,179 words,
  0 R3000A faults, 0 load-delay hazards, gpuwait 14/14 before a command, 85 unit tests, `check_native`, `verify_inputs`,
  `rtcold_proof`, `tools/check.py`), disc layout and `chdman verify` of both discs; boot to the title on both cores (the
  same 5 expected FAILs); pad route 13/13 at stock and recommended on both cores; `in_level` SwanStation 34/1 (the rig's
  tank-view classifier FAIL, as before); Beetle as rc10.1: the full session reached the vehicle walk after its death
  step and the rig stopped on a missing player, without the death step 31/1 (`runs/r102_be_inlevel_veh`, the same
  classifier FAIL); tank on both cores and recommended 7/7; level flicker both cores 2/2; menu flicker against `g_flips`
  3,340 / 3,358 (SwanStation) and 3,001 / 3,017 (Beetle), 0 without a flip, 0 black (more pictures than rc10.1's
  2,178 / 2,175: the menus run faster); memory card save and cold-boot load on both cores; TEST_assist reaches the level
  by itself (its known "three lives" FAIL: assist gives 5).
- Speed, SwanStation, emulated time, against rc10.1: menus at stock 32.87 / 16.04 / 30.47 pictures/s (language / title /
  game menu; rc10.1 21.97 / 15.10 / 21.84), recommended 59.94 / 59.94 / 59.94 (same); power-on to level 26.41 s (27.58).
  Level rows move with the route (each disc saves its own level state): stock foot 27.34 / 12.98, idle 29.07 / 14.42,
  tank 29.53 / 15.09, car 22.88 / 10.55 (rc10.1 27.05 / 13.72, 28.22 / 13.92, 29.65 / 14.80, 25.77 / 12.25);
  recommended foot 29.90 / 29.75, idle 29.92 / 29.82, tank 29.89 / 29.77, car 29.91 / 29.81 (rc10.1 29.95 / 29.94,
  29.95 / 29.95, 29.83 / 29.43, car not reached). Side by side on data-only test discs (`discs/tf` = rc10.1, `discs/fin`
  = e66dd27), six 60 s level windows: 13.85 against 13.78 pictures/s mean (+0.5 %; single windows 12.95-14.68 against
  12.43-14.58). The car row depends on where the drive goes: started 200 / 300 / 400 frames after the state, 9.47 /
  10.55 / 12.79 against 8.91 / 12.25 / 12.31; the OBJ work while driving is 129 block uploads in 50 s (all refreshes,
  no tile changed), well under 1 % of the time.
- Per-frame pacing (`rv.py`, 60 s): pictures shown for one frame 0.0-0.1 %, 0 changes without a flip, 0 black;
  SwanStation stock walk / idle / tank / pause 13.35 / 13.72 / 13.85 / 13.67 pictures/s (rc10.1 12.62 / 13.72 / 12.02 /
  10.07), recommended 29.64 / 29.94 / 29.77 / 23.73 (29.97 / 29.97 / 29.85 / 24.14); Beetle stock 12.82 / 14.54 / 10.47
  (12.10 / 14.39 / 10.12), recommended 27.86 / 29.47 / 28.27 (28.60 / 29.05 / 24.86) (walk / idle / tank).

## Milestone B: Star-FlyBack on the PS1

The merged Star-FlyBack GBA ROM (`stuntfox/build.py ROM --merge --no-remixes --amiga DIR`, 16 MiB, built from the
player's own Payback ROM) goes through the same pipeline as rc10. The plan is `msb/PLAN.md` in the scratchpad (not in
the repository). The discs are **test discs** until B7. The ROM, the translation and the discs stay private.

### B1: the merged ROM to the title with "Game options" (branch msb-b1)

msb-b1 sits on the released rc10.1 (`b760a90`, the OBJ tile check without linear cancellation).

How to build it:

```sh
# in a prepared tree (python3 ps1/tools/prepare.py --output TREE); SEED: cov_L3.pkl, rank_S0/rank_B/rank_S.pkl of the original's pipeline
ROM=/abs/merged.gba ORIG=/abs/Payback.gba SEED=/abs/seed bash TREE/tools12/translate_msb.sh TREE
cd TREE && ROM=/abs/merged.gba bash tools12/build_msb.sh NAME      # tools12/build.sh (rc10) is unchanged
```

What changed. Everything new is behind `-DMERGED`, `MERGED=1` or environment variables that only `build_msb.sh` and
`translate_msb.sh` set. With none of them set, the code is the same as rc10's.

- Translation (`tools12/translate_msb.sh`; full copies of `disc.py`, `t2m.py`, `prune.py`, `mkps1.py` in stage19).
  - `PB_DATA_SPANS` makes discovery treat Star-FlyBack's code `0x081b0000..0x082f6de8` as data. So does the rc7
    overlay loader at `0x08077508`, which stays interpreted.
  - Result: 221,016 translated instructions, none of them inside the spans. Calls into SF go `RT_MISS`, then the
    interpreter.
  - `PRUNE_DROP=3`: the intro join `0x080234be` is now translated (rc7 I1's "real fix"). `intro_fix_init` checks that
    and patches nothing.
  - `T2M_ROMPG_N=4096`: a 16 MiB page table at `0x8002a000..0x8002e000`. The interpreter keeps 8 stacks
    (`IP_MAXD`) in `0x8002e000..0x80030000`. `Cfg.BASE` did not move.
  - The IWRAM image and `SF3M.BIN` are identical to the original game's (`87e0ea7e...`). `boot.bin` comes from
    lockstep2.py, with the same return address `0x800325c0`.
  - The hot blob is about 10 KiB longer, because the intro is translated. The level tier `pr_l` therefore uses
    `rank_S0` (172 functions) so that the world window stays at `0x800cd800`. The 44 `extra_touch` functions are
    interpreted in levels.
- Runtime (`rt.c`, `interp_glue.h`, `ppu12.h`, `hw_card.h`, `build.sh`, under `MERGED`):
  - a 16 MiB ROM window (`ROM_NPG` 4096);
  - `pg_fr[4096]` in the ragdoll region;
  - a fatal screen "ROM PAGE PAST THE IMAGE" (`rom_past_n`) instead of the old page mask;
  - open-bus answers for `0x09xxxxxx` (SF's radio probes `0x09500000`; counted in `rom_obus_n`);
  - interpreter **SWI 6 (Div)**: SF's ARM libgcc divide uses it. Without it the title card's fade never ran;
  - **PPU mode 3** with the BLDY fade, for SF's title card;
  - **stale IWRAM keys**: SF copies its ARM code over parts of Payback's IWRAM image and patches single words of it. The
    hot hash and the cold table still hold Payback's translations at those addresses. At boot every IWRAM key (35 in B1)
    keeps the two halfwords at its address, and the interpreter's `ip_lookup` answers "interpret" for a key whose
    halfwords differ now (`iwk_stale_n`). In a level these are exactly the six keys inside SF's code (`0x03005bd4`,
    `0x03005f68`, `0x03005ff0`, `0x0300603c`, `0x030060f8`, and `0x03006930`, SF's `model_draw`). Payback itself changes
    two keys at the title (`0x03000d78` holds data, `0x03005a90` is an immediate it patches; rc10 shows the same words).
    Calls from translated code (direct calls, the BX hash) are not covered; B2's native SF removes the overlap;
  - a **canary** at `0x8002e000`, the lowest word of the interpreter stacks: if a stack reaches the ROM page table the
    game stops with "INTERP stack reached the ROM page table";
  - its **own save file** `BESLES-99903STARFLY` ("STAR FLYBACK SAVE"). It never reads or writes rc10's
    `BESLES-99902PAYBACK`.
- `build_msb.sh` uses 61 resident ROM pages (`t/resident_msb.txt`) and the 59-page pause block
  `t/pause_pages_msb.txt`. Payback's map column table starts at `0x081aa8e0` (payback-mod `mapcodec.COLUMN_BASE`) and
  moves by `0x655720` to `0x08800000`. `ps1/msb/mkpagelists_msb.py` writes both lists from rc10's: an original table
  page becomes the merged pages that hold its bytes, usually two. To stay at 61 and 59 pages, the pages that hold only a
  0x720-byte tail are left out first. `check_intro_site.py --merged` is the merged-image check.

rc10 is unchanged. Built from msb-b1 with rc10's `track_a_reuse.sh` (`PADDBG` empty), the result is byte-identical to
the shipped rc10.1 (`rc10/out`): ELF `9b11cf05...`, EXE `340246b8...`.

Memory (B1 release ELF; the shipped rc10.1 in brackets):

| Region | Free in B1 | Free in rc10.1 |
|---|---|---|
| Runtime (below `0x80028000`) | 2,288 B | 3,216 B |
| `.rtcold` | 136 B | 8 B |
| Ragdoll region | 2,140 B | 2,140 B |
| Renderer | 2,112 B | 208 B |

`pg_fr` moved out of the renderer's BSS. The page cache is `0x8015d000..0x80165000`, 8 slots of 4 KiB (the build log's
"NSLOT=28" is mkrompages' candidate, not the linked cache).

Measured in emulated time (core frames / 59.94), on the release disc `starflyback_ps1_b1`. Frames count from Cross on
the language screen.

| | SwanStation stock | SwanStation rec. | Beetle stock | Beetle rec. | GBA (mGBA) |
|---|---|---|---|---|---|
| Title, hands-off | 2,016 (33.6 s) | 1,072 (17.9 s) | 2,268 (37.8 s) | 1,548 (25.8 s) | 1,269 |
| Title, pad route | 739 | 269 | 817 | 636 | |
| Black gap, ZOO logo to SF card | 483 | 360 | 430 | 377 | 343 |
| Black gap, card to title | 120 | 29 | 156 | 152 | 17 |
| Cross on Game options to the SETTINGS page | 2,196 (36.6 s) | 440 (7.3 s) | 2,108 (35.2 s) | 576 (9.6 s) | at most 46 |
| Circle back to the title | 188 | 48 | 258 | 62 | |

On every run the title reads "Play game | Delete game | View intro | Credits | Control setup | Game options". The
SETTINGS page matches mGBA's picture of the merged ROM. The mGBA captures are private. A setting changes and changes
back, and Credits, Control setup, View intro and Delete game open and return.

The following held on every run:
- no short flash (shorter than 6 frames) at stock, and no half-black picture;
- no fatal screen and no `PORT ERROR`;
- `rom_past_n` 0, `rom_obus_n` 2-4, `ip_undef` 0, `ip_depth_max` 1;
- the title stays up for 36,000 frames at SwanStation stock without a flash or a fault.

Known differences and gaps:
- **The settings page is barely usable at stock.** After Cross on Game options the title stays frozen for 36 s: 5-6
  pictures in about 2,200 frames, while the opening reads 64 ROM pages and runs SF's draw and settings code in the
  interpreter. On the page, 16 pictures came for 10,000 frames of random presses at SwanStation stock, about 10 s per
  response, so presses run together and choices overshoot. At the recommended settings one response takes about 2.4 s.
  The GBA answers within a frame. B2 must find where the time goes and show a picture (or the loading card) meanwhile.
- **Short black runs at the recommended settings.** SwanStation shows 3 runs of 4-5 frames between the boot logos.
  rc10 has the same 3, at the same frames: they are the GBA's own 18-20 frame fades, shortened by the overclock.
- **Pictures changed without a present.** The rig's tracker counts 9 such changes in the hands-off intro at stock and
  23 at the recommended settings, in the logo fades, the card and the title. rc10 has the same kind at the same logo
  frames.
- **Long dark gaps.** The GBA itself is dark for 343 frames between the ZOO logo and the card, and 17 before the title.
  The PS1 is dark for 360-483 and 29-156 frames.
- **The title's sprites are missing.** The STAR-FLYBACK logo (4 affine double-size semi-transparent 8 bpp sprites) and
  the flying ships are not drawn on the title. rc10's title lacks Payback's logo too, so this is not new in B1.
- **The title menu is slow at stock.** It runs at about 10.6 guest frames/s, because SF's title hooks are interpreted.
  A cursor step shows 16 frames after the tap.

A level (not a B1 requirement) **hangs**:
- Play game > slot > rampage > Play game. The first level frame comes 638 frames (10.6 s) after the route starts at
  SwanStation stock, 252 at recommended, 716 / 430 on Beetle.
- Then the guest stops completely: the level clock stays at 1, `g_gframes` does not move, and nothing new is
  presented. The screen keeps the title's bridge backdrop with broken colours; no input helps and no error screen
  appears.
- Interpreter slab 0 cycles through `0x03003368..0x03003384`: the halving loop of SF's ARM `clip` in IWRAM, part of
  `sf_frame`'s software renderer. Its exit conditions are never met, because its inputs come from Payback renderer
  state that the pruned stubs (`gfx_world`, `gfx_view3d`) never compute. B2: SF's software renderer must not run on
  the PS1 (route its calls to the sf3 path), and a runaway interpreter loop needs a watchdog or a fatal screen.
- The tty shows `GRIDCHK ... MISMATCH`, because rc10's diagnostic reads the original's grid table.

Not done (low): `interp_top` takes the ARM/Thumb state from ARMTAB, which does not list SF's ARM ROM code, because the
SF span is data for discovery. A top-level interpreter entry into SF ARM code through a pointer that translated code
calls would decode as Thumb. It was not seen (`ip_undef` 0), and every SF hook is a Thumb `bl` target.

Static gates on the B1 ELF:
- passed: `mips1_lint` (0 of 57,317), `loaddelay` (0), `gpuwait_classify`, `check_intro_site --merged`,
  `disp_patch_check`, `prepare.py --check`, unit tests, `check_native`;
- `bioscalls`: the same services as rc10 (A(44h), A(3Ch)). The rig tool needs a parse fix for llvm-objdump's
  `<sym+off>` operands; it fails on rc10's ELF too.

Song 3:
- its 27 sample ranges and 48 patterns are zero in the disc's `ROM.BIN`, which equals the merged ROM;
- slot 3 holds song 4's tables;
- the disc has the same 15 tracks as rc10.

### B2: Stunt Fox compiled natively next to translated Payback (branch msb-b2)

msb-b2 branches from msb-b1 (`becc518`). Stunt Fox's C is compiled for MIPS I (`ps1/merged/`, see its README) and runs
next to translated Payback. sf3 and `doll.c` are not linked; their RAM holds native SF. Build: `tools12/build_msb.sh NAME
-DMERGED_NATIVE` with `SFNAT` set to the `natbuild.py` output. Without `SFNAT` the B1 build is unchanged (it still
builds), and rc10 built from msb-b2 is byte-identical to the shipped rc10.1 (ELF `9b11cf05...`, EXE `340246b8...`).

What runs natively: render, tex, citydraw, model, fx, physics, world, draw2d, merge, ragdoll, car, ship, props,
s2core, space (the "hybrid native set"). The other SF files (spacegame, mission, campaign, station, spacewalk, hud,
radio, settings, save, title, ...) and SF's assembly hooks are interpreted from the ROM. Read-only data that the ROM
holds is read from the ROM pages, except the per-pixel tables.

Fixes found on the way (all under `MERGED_NATIVE`, `ps1/merged/` or the native build):
- **16 argument words** cross the native/guest boundary both ways (`SF_NARG`): a V3 by value is 3 words, and
  `city_scan` takes 12. With 8, its result pointers came in as 0 and it stored to address 4.
- **Stores below `0x02000000`** from native code are ignored, as the GBA's bus does, and counted (`sf_bios_wr_*`).
- **Payback's cell-slot leak** (`b2_coldfix` in `rt.c`): Payback's `CUBE_BeginModify` slots (200 x 64 B at
  `0x02003f24`) leak on the PS1 until all 199 are taken a few seconds into a level. rc10 has the same leak (the GBA
  uses 1-2). SF's polygon pool overlays these slots, so the car and Arwing pictures froze (npoly 0). The patched
  test in the cold group at `+0x6c764` now reads "not a ROM pointer"; `b2_cellfix` counts the patch (1 per boot).
- **Weak stubs**: s2core.c's weak package entries (`cp_*`, `ms_*`, `sg_foe*`, `st_*`, `hl_draw`, `s2_hud_owned`) lose
  to the interpreted packages' strong definitions, as on the GBA (`SFNAT_WEAK`). Without it the station rooms were
  not drawn (`st_view` returned 0).
- **Guest stubs** are three instructions (`lui; j sf_gstub; ori`), so R1 fits; `sf_gstub` respects the MIPS I load
  delay slot.
- `__builtin_return_address(0)` in native SF reads the guest lr of the entry being run.

Review round (commit `aeaf7b4`; the release disc below is built from it):
- **`.data` of the interpreted files**: `merge.c start()` copies `.data` from `__data_lma` at every level start, and the
  native image held only the native files' variables. So the interpreted files' variables (`settings.c`, `spacegame.c`,
  `spacewalk.c`, `campaign.c`, the globals `traffic_add`, `cam_dflt`, `prop_k`, `opt_*`, `sg_autoaim`, `sg_shield_k`,
  `sw_pack_k`) were set to 0. A new game had 0 credits, 0 missiles, 0 shield and auto-aim off. `place.py` now fills
  every byte that no native variable covers from the GBA build's `.data` (`natbuild.py` `gba_data.bin`, build directory
  only). `datacheck.py` (run by `build.sh`) fails the build when any byte differs: the old release differs in 33 bytes
  and the new one in none. In a level at all four settings: credits 300, missiles 4, shield 100, auto-aim 1, as on mGBA.
- **Level modes without sf3**: `sf3_ok` is never set in B2, so the ROM page pool, the arming of the pause block, the
  limiter present and `VF_PRESENT` stayed in menu mode. Under `MERGED_NATIVE` they now key on `nat_lvl`: the level clock
  advances between two pictures while the entity table is there. A new picture is a page flip. In a level `rom_pool` is
  now 1 and `pool_menu` 0, the pause block is read on Start (`pz_loads` 1 in the tour), and `nat_lvl` goes back to 0
  after Quit to title. The rc10 build expands to the same code (rc10 identity below). The pause-block code is now live
  in B2: the runtime has 3,008 B less free space.
- **Return address check**: `sf_pick_rand` compares `__builtin_return_address` with Payback's two chooser call sites.
  That is the guest lr only while they are interpreted. `datacheck.py` fails the build if either site (0x0803cf6a and
  0x0803cf74, host 0x800f2e1c and 0x800f2e38 in cold group 43) lies below `SF_NAT_LO`.
- **Host window**: `h_memrd`/`h_memwr` take a host address only in R1 with the native stack, R2 up to `.dlbss`, and
  `0x80180000..`. Any other host address is refused, counted (`nat_wild_n`) and reported as `BADRD host`/`BADWR host`.
  The count was 0 in every run.

Memory (B2 release ELF; B1 in brackets):

| Region | Free in B2 | Free in B1 |
|---|---|---|
| Runtime (below `0x80028000`) | 7,888 B | 2,288 B |
| `.rtcold` | 160 B | 136 B |
| R1 native SF `0x800eb430..0x80119000` (172 KiB code and data; the 41 cold groups above it are interpreted) | 13,684 B (from the ELF; `datacheck.py` prints it) | (world window) |
| Native stack `0x80119000..0x8011c000` | 12 KiB | |
| Ragdoll region (R2 native SF, 81,840 B, then `.dlbss`) | 80 B | 2,120 B |
| Renderer region (R3 native SF, 78,832 B, + `.sfbss`) | 8,320 B | 2,112 B |
| Page cache `0x8015d000..0x80165000` | 8 slots + 61 resident pages, one CLOCK pool in a level | the same |

Measured in emulated time (core frames / 59.94) on the release disc `starflyback_ps1_b2` (ELF `c9b95b8a`; runs
`msb/fx/runs`, logs in `msb/out2/logs/runs_r2`):

| | SwanStation stock | SwanStation rec. | Beetle stock | Beetle rec. |
|---|---|---|---|---|
| Title, hands-off | 2,300 (38.4 s) | 1,080 (18.0 s) | 2,356 (39.3 s) | 1,596 (26.6 s) |
| Long black, ZOO logo to SF card (frames) | 533 | 363 | 440 | 332 |
| Cross on Game options to the settings page | 480 (8.0 s; B1 36.6 s) | 30 (0.5 s; B1 7.3 s) | 224 (3.7 s; B1 35.2 s) | 96 (1.6 s; B1 9.6 s) |
| Title route to the first level frame (frames) | 5,186 | 1,232 | 5,994 | 5,144 |
| Level standing, ticks/s (the GBA runs 59.7) | 0.50 | 18.0-19.5 | 0.50 | 0.50-0.60 |
| Level standing, presents/s | 0.3 | 3.6-3.9 | 0.3 | 0.3-0.5 |
| ROM page misses/s in the level | 7.6 | 384 (768 sectors/s) | 8.1 | 10.8 |

At SwanStation recommended, per phase of the tour (presents/s, ticks/s): walk 4.3, 21.5; drive 3.6, 16.0; take-off
4.4, 21.3; climb 3.8, 18.8; station hangar 8.2, 32.8; hub 30.0, 30.0; room walk 14.0, 31.3; descent 3.9, 18.9. A
level shows a new picture only when Payback flips the page Stunt Fox drew. Presents equal flips (`g_pres` and
`nat_flips` both 3.6/s), so the picture rate is the game's own rate. The present cadence does not limit it.

At SwanStation recommended the whole tour passes (`lv.py`, 17 checks): level start, walking (6,813 units in 600
frames), camera yaw and zoom (SELECT + d-pad), a vehicle (L1), gas, handbrake slide, boost (taxi runs before the
review: boosting in 6 of 8 samples, fuel 4,096 -> 3,424; this run got a tank, which has no boost: R is its gun), bail
out at speed as a ragdoll, SELECT held calls the Arwing, take-off and climb, lasers, docking at Fox Station, the
hangar and rooms 1 and 2, LAUNCH, the descent and landing, and quit to the title through the pause menu. A second
level after the quit and an 18,000-frame random-pad soak also pass (`lv3`, 22 checks; 18.0 ticks/s, 3.7 presents/s).
There is no short black or half-black picture in the level phases and no TTY fault. Rig interventions (logged as
such): the man is moved next to a vehicle, the Arwing is moved to 12,000 units from the station before docking (docking
needs that), and to 300 units above the take-off point for the landing (mGBA's descent behaves the same).

Not reached / failing:
- **Levels are bound by CD seeks everywhere except SwanStation recommended** (instant seeks). The level needs 15-21 ROM
  page misses per game tick. At SwanStation recommended that is 384 misses/s at 18 ticks/s. With real seeks it is
  7.6-10.8 misses/s (90-130 ms each) and 0.5 ticks/s. Beetle 400%/14x is no better, because 14x speeds up reads,
  not seeks. So walking, the car and the Arwing could not be checked there (`lv`: Beetle rec 6 pass, 5 fail; both
  stocks 4 pass, 4 fail; no fault, no flicker). With the one CLOCK pool now on in levels (69 frames) nothing changes:
  `pm.py` found 96 hot pages in a level. 48 % lie in SF's span `0x081b0..0x0824f`: the interpreted files' code
  (`opt_*`, `sg_*`, `hl_draw`/`ms_draw3d`, `cp_*`, `sw_*`, `marker_draw`/`loop_point`) and the read-only tables that
  native code reads from the ROM every frame (model vertex tables `0x081ef..0x081f4`, `pb_pmap`/`pb_sky`/`pb_mesh`
  `0x081fc`, `0x08214`, `0x08240`). 39 % are Payback's moved map column pages `0x08800..0x08a7f`. B3: the per-frame SF
  tables in RAM, the level-time files native (RAM option 3.4), a resident set for the merged map pages.
- **Short black runs** at SwanStation recommended (3, as in B1 and rc10) and Beetle recommended (1).
- **Title sprites** (the STAR-FLYBACK logo and ships) are still missing: the PPU-lite OBJ path does not draw affine
  double-size semi-transparent 8 bpp sprites; rc10 lacks Payback's logo the same way.
- **Settings across a power cycle**: the disc makes and reloads its own `BESLES-99903STARFLY` ("STAR FLYBACK SAVE");
  Payback's slot comes back (no name entry). A GAME SETTINGS change made on the title page is not written to the card
  (`mc_writes` unchanged) and is back at its default after the power cycle. That is Stunt Fox's design, not the port:
  `sf_title_opts` keeps the settings only in the EWRAM mirror, and only a running campaign writes them to the save
  (`merge.c`, `campaign.c`). The GBA build has the same code path (code reading; not run on mGBA). B5 brings the campaign.
- **Lockstep against mGBA** (400 ticks) was not run: no symbol-lockstep tool for the native build exists yet. A spot
  check of SF variables against mGBA (the review's) found the `.data` fault above.
- Music share in menus and levels was not measured.

### B3 at stock speed (2026-12-07)

The owner asked on 2026-12-07 for Star-FlyBack to run at stock emulator settings (100 % CPU clock, normal CD read and
seek), PlayStation first; Claude does this on branch `wip/ps1-stock`. Every number below is pictures per second in
emulated time from the rig at stock settings, emulator only: no phone or hardware run.

| Build | SwanStation stand / walk / drive | Beetle stand / walk / drive | Wait before a level |
| --- | --- | --- | --- |
| main `abb2053` | 7.5 / 6.3 / 4.5 | not measured | 95 s |
| test disc 1 (build 17, `ccb72f1`) | 16.8 / 9.5 / 7.6 | 12.0 / 7.8 / 4.6 | 21 s |
| test disc 2 (build 24, `2d1d75b`) | 18.1 / 16.0 / 11.2 | 13.5 / 10.0 / 7.8 | 6 s |

Each build records its own scenes and a level runs on a variable time step, so driving numbers swing with the route and
its disc reads; compare one change from one save state where it matters. Build 24 also passed ten minutes of random play
(`sessions/soak.py`, SwanStation, seed 3: 8 of 8 checks, 16.1 pictures a second on average, 105 single page reads from
the disc against 390 on build 15) and a flash scan of standing, walking and driving (no flashes, no black frames).

What changed, by commit:

- `5be4a3f`, `784ab67`: translated code laid out by a play profile of the merged game (`--play-weights`); all 34 cold
  groups loadable (`--ext-pages`); the loader's RAM code pinned; 40 every-frame mod routines native (`STOCK_FUNCTIONS`);
  second-level store v2 (112 VRAM strips and SPU pages); the level block `LEVEL.BIN` and load block `LOAD.BIN`; a
  call site that calls again is linked at once instead of at the next picture.
- `3c82e63`: the vertical-blank interrupt shows the finished picture.
- `05af8e1`: mod hooks reached from translated code get their own thunks (`B3_HOOK_FAST`); the SPU store holds 127
  pages; RAM copy loops are translated.
- `ccb72f1`: the drive's Pause answer is taken before the next command instead of waited for at the next picture
  (`CD_LAZY_PAUSE=1`); the pad is read every second frame (`B3_PAD_EVERY=2`).
- `2d1d75b`: the coast water reads its wave texture through `sf_mapped` (the texture lives in the ROM copy, so every
  water line had fallen back to the general path); the sprite layer is built in one pass (`PP_OBJ2`); the runtime is
  assembled from `clang -S` with its branch delay slots filled by `merged/delayslot.py` and checked again after
  assembly (`RT_DSLOT=1`, on in the stock profile, about 5 % more pictures standing); the page lists are
  `build_b3.py --level-pages/--load-pages`.

Traps found on the way:

- Builds 12 to 23, test disc 1 included, had no `LEVEL.BIN` or `LOAD.BIN`, because the page lists were not passed to the
  build. Nothing failed: walking lost a third of its pictures and the level wait grew from 6 to 21 s.
  [The rebuild notes](rebuild/merged/README.md#stock-speed-inputs-december-7) say how to confirm both blocks are on a disc.
- `clang -S` drops a MIPS `.set sym, value` assignment (write `sym = value`) and prints `addu rd,rs,$0` as `move`,
  which reassembles to `or`; the dispatch patch check expects the `addu` word, so `rt.c` writes it with `.word`.
  `llvm-objdump` prints `rfe` as `<unknown>`.
- `tests/test_b3_spu_cache.py` had not matched the store since `5be4a3f`; it is rewritten for store v2.

Still open, by cost while driving (build 24, SwanStation, 89.6 ms a picture): native Stunt Fox drawing 42 ms,
translated Payback 10 ms, guest memory helpers 7 ms, picture output 7 ms, Payback's self-modifying IWRAM triangle
rasteriser (still interpreted) about 6.5 ms (about 13 ms on Beetle), the second-level store's oldest-slot scan
(`b3_l2_oldest`) 1.2 ms and `fl_sync` 1.7 ms. Flying, space and the station have not been measured at stock yet.

### B3 at stock speed, round 2: flight, space and Fox Station (2026-12-07)

Test disc 3 is build 34k from `wip/ps1-stock2` (build 34j's program with the canal fix below). Pictures per second in emulated time at stock settings, emulator only
(no phone or hardware run); each build records its own scenes, so a few pictures a second either way is route, not code.

| Where | SwanStation, test 2 | SwanStation, test 3 | Beetle, test 2 | Beetle, test 3 |
| --- | --- | --- | --- | --- |
| Standing in the city | 18.1 | 18.1 | 13.5 | 12.9 |
| Walking | 16.0 | 13.8 | 10.0 | 11.7 |
| Driving | 11.2 | 12.8 | 7.8 | 7.2 |
| Flying over the city | 1.0 | 14.7 | not measured | 8.5 |
| Space | not measured | 13.5 | not measured | 8.3 |
| Hangar | not measured | 13.3 | not measured | 10.4 |
| Fox Station hub, walking | froze on entry | 26.6 | froze on entry | 22.9 |

The recorded routes, each replayed from its own disc's start, walk at 14.1 (test 2) and 13.0 (test 3) and drive at 8.2
and 8.9 on SwanStation: walking is a few per cent lower (not traced yet), driving is not.

What changed:

- Native code sets (`natbuild.py OVERLAYS`, `place.py`, `sfglue.h sf_ov_check`, `build.sh` writes `OVL.BIN`): set 1
  (air: flying, space, the hangar) while `merge.c`'s mode is FLY, set 3 (Fox Station's rooms) in mode FLY while
  `station.c`'s `stw.room` is not 0, set 2 (ground) otherwise, taking turns in one 71,680-byte slot at `0x800d7430`.
  Before, the flight code ran interpreted and its functions called each other through guest stubs: about 1 picture a
  second flying. A set that is out, being read or came back wrong twice runs interpreted from the ROM: slower, never
  wrong. `OVL.BIN` starts with a directory sector ("OVL1", the count, then each set's first sector, sectors, bytes and
  word sum). Tests: `tests/test_ov_sets.py` (the loader with a fake disc) and `tests/test_native_lookup.py` (a set's
  functions are native only while it is loaded).
- Fox Station: a weak reference ("is that package there?": `spacegame.c`'s `st_enter`, `st_tick`, `merge.c`'s
  `st_city_fox`) to a function nothing native defines was left 0, so test disc 2 froze entering the station; it now gets
  the guest stub of the function the GBA build defines (`natbuild.py`; checked by a station run on both cores, not by a unit test).
- Calling convention (`natbuild.py cross_cc`, merged README): fastcc passes argument words 5 to 12 in `$8..$15`, the
  guest stubs and `__ov` stubs assume O32, so ten guest functions with five or more words (mission rings, flight hit
  tests, bolts, spawns) and the space lock-on scan got garbage; a ring armed for a mission read and wrote address 0 at
  every frame. Codegen runs no IR passes now (`-disable-llvm-optzns`), so nothing puts fastcc back.
- Pinned variables (`pin.py clamp_accesses`, `natbuild.py pinned_align`, merged README): no access above the alignment
  of the variable's GBA address. The per-file optimiser had given `s16 sf_knock[2]` (at `0x0203d636`) alignment 4, and
  codegen stored both halves with one `sw`: an address error on the console and on Beetle (openboot, the rig's boot ROM,
  skips the store; a standard kernel stops the machine for good). Tests 1 and 2 had the same store.
- The second-level store keeps its slots on lists in the order of use (`b3_spu_cache.h`), instead of comparing every
  slot for each new copy (2.7 to 4.1 % of a walking or driving picture).
- Canals and bridge edges (`stuntfox/tools/mkworld.py`, `stuntfox/tools/shorebank.py`, the world data both builds
  share): a wall could take Payback's water tile (`TEX_WATER`) from the next column: the step between two water levels
  on maps 0 and 2, a bridge deck's edge over the river on maps 0, 9 and 10. That tile holds the ripple's offsets into
  the reflection, not colours, and only the floor routine reads it, so on a wall it came out as blocks of random
  colours, the whole picture above the water for a swimmer below a step (on the GBA too; on Beetle the soak of the
  first test 3 candidate called it "3D city missing"). Such a wall now takes its pool's bank stone, else the map's,
  else flat concrete. Only world bytes change, so a GBA build gets the fix when it is next built
  (`stuntfox/tests/build/test_shorebank.py`).
- `rt.c`: a BADRD or BADWR line names who asked (the return address RT_CC saved and, while interpreting, the guest
  address), merged builds only.
- Rig: the symbol check compares the code sets with `OVL.BIN` (`ps1game._syms_match`); on a merged build the city check
  takes page flips with the level clock running as the renderer's evidence (`payback.Scan`); the soak fails when
  openboot counts a CPU exception (`ps1game.cpu_faults`) or its trace page vanishes; a state records the firmware it was
  made with and is refused under another one (`ps1game.firmware_id`, `state_firmware_problem`, `tests/test_firmware.py`).

Checked on test disc 3 (SwanStation unless named): station test on both cores (talks, terminals, the nine rooms, back
to the hangar, launch to space: all good); the canal spot below a step, swimming, on both cores (no stray colours);
flash scan of walking, driving, boarding, flying, space, launch, station and
standing (no flashes, at most one small one a second in one place); ten minutes of random play on both cores with symbols
(all nine checks passed on both; 15.3 pictures a second on average on SwanStation, 16.1 on test 2, and 11.8 on
Beetle); disc sectors, files and audio tracks (`verify_disc.py`, `qa/verify_coast_disc.py`); all port tests and
`tools/check.py`. Delivered as `builds/ps1/Star-FlyBack-PS1-stock-test3-US.chd` in the project files (not in the
repository).

Traps found on the way:

- An overlay build's code sets load at `0x9f000000` and up, outside `PSX.EXE`, so the rig's symbol check failed and
  every session ran without symbols, silently: the soak then held each input for 15 to 45 s instead of a few pad reads.
- The rig called the pale grey promenade of the coast a menu (colour below 0.105) on merged builds, which have no
  `st3_render`; a five-second "3D city missing" was that.
- SwanStation does not raise the address error for a misaligned word access that Beetle and the console raise:
  soak an accurate core before a delivery.
- Run a session on an accurate core through `tools/ob_session.py`. Started directly, `sessions/soak.py` gave the core no
  firmware file, so it ran its built-in BIOS under a state made with openboot; part of openboot runs from the ROM, which
  no state carries, and Beetle rebooted into the other BIOS seven frames after the load, which looked like the game
  restarting. The state loader refuses that combination now.
- After an edit under `ps1/` run `tools/refman.py`, or the build stops with "manifest hash is stale".

Still open: nothing reaches 24 pictures a second except the station hub. Driving still interprets Payback's
self-modifying IWRAM triangle rasteriser (about 16,000 interpreted steps a second); flying and space miss the disc one to
two times a second; Beetle runs flying and space at about 60 % of SwanStation.

### B3 at stock speed, round 3: driving, walking, space and flight blocks (2026-12-07)

Test disc 4 is build 35e from `wip/ps1-stock3`. Pictures per second in emulated time at stock settings, emulator only (no
phone or hardware run). Each disc records its own scenes, so compare the replays (the same recorded input from each disc's
own state) where it matters.

| Where | SwanStation, test 3 | SwanStation, test 4 | Beetle, test 3 | Beetle, test 4 |
| --- | --- | --- | --- | --- |
| Standing in the city | 18.1 | 18.4 | 12.9 | 13.5 |
| Walking | 13.8 | 16.3 | 11.7 | 11.8 |
| Driving | 12.8 | 14.0 | 4.5 | 7.1 |
| Flying over the city | 14.7 | 15.6 | 8.5 | 11.5 |
| Space | 13.5 | 16.1 | 8.3 | 12.1 |
| Hangar | 13.3 | 14.5 | 10.4 | 11.7 |
| Fox Station hub, walking | 26.6 | 26.4 | 22.9 | 24.6 |
| Ten minutes of random play | 15.2 | 15.8 | 11.7 | 12.5 |

Beetle's driving row starts both discs from the same place (`drivescene`'s fixed start; test 3's own driving scene gave 7.2).
The replays on SwanStation, test 3 then test 4: walking 13.0 and 14.7, driving 8.9 and 10.3, flying 7.7 and 15.3 (disc reads
3.1 and 0.3 a second), space 11.4 and 15.8 (1.6 and 0.2 a second).

What changed:

- Guest reads from native Stunt Fox (`sfmem.c`, `sfglue.h` `sf_rd8/16/32`): one assembly entry per size, 16 instructions for a
  word in a mapped ROM page where the C `sf_rd` took about 33 with empty delay slots. A walking picture makes about 3,000 such
  reads, a driving one 4,000 to 5,000 (5 to 6 % of a walking picture). The `sf_pgm` diagnostic table is gone.
- Models (`stuntfox/src/model.c`, PS1 merged build only; `sfglue.h` `sf_copy_in`): a model's points, faces and normals are
  copied into a host buffer in one go instead of about 600 single reads for a car (3 % of a walking picture).
- Flat fill (`sfspan.c` `sf_fast_fill_trap`): the screen-edge check runs once per trapezoid when both edges' steps and starts are
  small enough for the end rows to bound every row (|step| below 64 pixels a row, |start| below 8,192 pixels), else per row as
  before; whole words in runs of 16 bytes. The fill was about 6 % of a driving picture. `tests/test_b3_fastspan.py` compares
  4,000 random trapezoids (steep ones, ones leaving the screen, wild ones) with the per-row rule and the old fill.
- The level block holds up to 320 pages (`rt.c` `LV_MAX`, was 256), so the level list can carry the pages two walks and two
  drives read several times a second (the store holds 316 pages in all).
- The space block `SPACE.BIN` and the flight block `FLIGHT.BIN` (`build.sh` `SPLIST`/`FLLIST`, `build_b3.py`
  `--space-pages`/`--flight-pages`, `sfglue.h` `sf_mode_blocks`, `natbuild.py` `OV_SPACE`, `place.py` `SF_OV_SPACE_HOST`):
  the pages space and flying read, coldest first, in the level block's form, read through `lv_block` when the ship reaches
  space (mode FLY outside the station's rooms with `merge.c`'s `in_space` set) and when a flight over a city starts (mode FLY,
  not in space, not in the rooms), each from any other state. Space read about 30 pages the city never reads, each a seek of
  about 126 ms the first time; flying reads about 260 pages in its first twenty seconds, about a hundred from the disc. Pages
  in RAM or the store already cost nothing. Boarding the Arwing now stops the game's clock for about 2 s (SwanStation) while
  the missing pages load.
- `build_b3.py` builds what the test discs are: native code sets on (`SFNAT_OV=1`; since round 2 this script had left them out,
  so its discs flew interpreted at about 1 picture a second) and `--ext-pages 8` by default (was `auto`).

Checked on test disc 4 (SwanStation unless named): the station test on both cores (talks, terminals, the nine rooms, back
to the hangar, launch to space: all good); the canal spot on both cores; a flash scan of standing, walking, driving,
boarding, flying, space, launch, the station and its hub (no flashes, no black frames); ten minutes of random play on
SwanStation (nine of nine checks); disc sectors, files and audio tracks (`verify_disc.py`, `qa/verify_coast_disc.py`; the
four audio tracks are byte for byte test disc 3's); all port tests and `tools/check.py`. Beetle's ten minutes (seed 5) failed
one check: "3D city missing" for 3 s, a dark picture under a bridge on the sunk road (lit fraction too low for the rig's
city rule; the clock, the presents and the pictures went on). A second Beetle run (seed 7) passed all nine checks at 13.0 pictures a second. Delivered as `builds/ps1/Star-FlyBack-PS1-stock-test4-US.chd` in
the project files (not in the repository).

Traps found on the way:

- A flash scan's "torn" count (a picture change with no `g_pres` step) rose from about 1 to 8 to 16 per 30 s while flying on
  test 4, with no new fault: on merged builds native Stunt Fox flips its own pictures, so a faster renderer moves its flips
  against the guest's presents. Counted against display flips (`g_flips`), test 3 and test 4 show the same few (3 to 12 per
  30 s) changes without a flip; what draws them is not traced yet.
- A dock test that teleports next to the station must wait for the level clock to move again before pressing anything:
  the disc reads after a teleport stall the game, and a held button was then read as "get out".
- In a profile, interpreted time listed under a native function's name (`MOD sf_draw`) is helpers and dispatch running
  while that native function is on the stack, not the function interpreted.
- The interpreted IWRAM routine at `0x03002e14` that rounds 1 and 2 called a triangle rasteriser is the self-modifying
  scaled blitter that draws the minimap (native `sf_native_banner` calls it through `SF_PB_BANNER_DRAW`): about 6 % of a
  driving picture on SwanStation, about 10 % on Beetle.

Still open: nothing but the station hub reaches 24 pictures a second. Next levers by measured cost while driving: the
minimap blitter above (native or a cheaper path), the wall routine (`sf_fast_wall`, 9 %), the sprite layer (`pp_obj_spr`,
5 %), and Beetle, which shows 70 to 80 % of SwanStation's pictures everywhere.

### B3 at stock speed, round 4: flight and space helpers, parameter lists, map pages (2026-12-07)

Test disc 5 is build 36i from `wip/ps1-stock4`. Pictures per second in emulated time at stock settings, emulator only (no
phone or hardware run).

| Where | SwanStation, test 4 | SwanStation, test 5 | Beetle, test 4 | Beetle, test 5 |
| --- | --- | --- | --- | --- |
| Standing in the city | 18.4 | 19.4 | 13.5 | 13.2 |
| Walking | 16.3 | 19.1 | 11.8 | 12.0 |
| Driving | 14.0 | 14.2 | 7.1 | 6.4 |
| Flying over the city | 15.6 | 21.4 | 11.5 | 15.3 |
| Space | 16.1 | 20.4 | 12.1 | 16.0 |
| Hangar | 14.5 | 15.5 | 11.7 | 12.3 |
| Fox Station hub, walking | 26.4 | 27.9 | 24.6 | 25.7 |
| Ten minutes of random play | 15.8 | 16.8 | 12.5 | 12.5 |

The replays (the same recorded input from each disc's own state), test 4 then test 5. SwanStation: walking 14.7 and 15.2,
driving 10.3 and 10.5, flying 15.3 and 17.0 (disc reads 0.3 and 0.45 a second), space 15.8 and 21.3 (0.2 and 0). Beetle:
walking 11.1 and 11.0, driving 7.4 and 7.0 (both drives end within 2 units of each other), flying 10.5 and 11.8, space 12.2
and 15.8 (0 and 0). Beetle's 5 % less on the same drive is not traced: interpretation fell (16,200 to 14,200 steps a
second), cold calls fell (477 to 437 a second) and the pages read are the same, while `cold_find`'s share doubled (0.6 to
1.3 % of the samples) and call dispatch and translated resident code rose about 1 % each. SwanStation shows none of that,
which points at code placement under Beetle's cache timing (a guess, not measured). Replays of builds whose native code is
identical differ by up to 7 %.

What changed:

- Flight and space helpers (`natbuild.py` `OVERLAY_STOCK`, `OVERLAYS` set 1): a static helper whose name is unique in the GBA
  build stays interpreted behind a guest stub, so the ones set 1 calls every picture are named: the planet's ground (`gv`,
  once a vertex, and `covers`), the space display's markers (`marker`, `project`), the foe counts and the boss bar
  (`sgx_foes`, `sgx_boss_bar`, `sgx_boss_text`). Interpreting them took about 12 % of a picture in space and 4 % flying.
  `entity_put` and `swim_hold` are resident: flying calls them every tick (`man_follow` keeps Payback's man under the ship).
- Traffic hook (`rt.c` `hk_traffic`, `natbuild.py` writes `SF_HK_TRAFFIC` into the build's `sfnat_hooks.h`): keyhook.s's
  `sf_hook_traffic` is Thumb assembly with no C twin, so every call from translated Payback missed into the interpreter
  (0.4 to 2 % of a picture in every mode). The twin works on the live guest registers.
- Idle ragdolls (`merge.c` `rag_idle`, PS1 merged build only): `rag_tick` and `rag_draw` are in the ground's set, so in the
  air and in space they ran interpreted with no body down; they are skipped then. The GBA ROM is byte for byte the same.
- Parameter lists (`natbuild.py` two-step compile, `set_outside`, `add_used`, `guest_abi`; README "Parameter lists (round
  4)"): the per-file optimiser dropped dead arguments and split structs passed by value in static functions, so calls between
  native code and the guest's copy passed the wrong words. On test disc 4 that put Payback's man under the Arwing with his z
  taken from the heading (Payback then streamed the wrong map cells from the disc while flying), dressed people who appeared
  in flight through two stale registers (`dress`) and searched the wrong cells for the bank after a bail-out over water
  (`shore_find`). The build now stops if a function that crosses keeps a list other than its C one, and leaves any other
  such function out of the guest's entry table (the guest runs its own copy); natbuild.log lists both.
- RAM estimate (`b3_profile.py` `layout_bound`, `place.py`): the bound charged 3 bytes of padding to every MIPS function,
  about 1 KB over on native Stunt Fox's R1, which is what decides the cold groups. With the exact bound for whole-word code
  the new helpers fit: set 1 takes 73,719 bytes of its 73,728-byte slot, R1 268,065 bytes with the cold groups from 36, as on
  test 4. `RT_SPILL` defaults to 0x1400 (4,992 bytes used; the linker script fails the build if it outgrows that).
- Map pages in the space and flight blocks (the private page lists `SPLIST`/`FLLIST` only): Payback keeps streaming its
  level's map cells around its man (48 pages on the coast level), and in flight and space he travels under the Arwing; the
  lists now carry those pages and four code pages flying read. Space read no page from the disc in any test on either core.
  Boarding the Arwing holds the game's clock about 2 s on both cores (test 4: about 1.8 s on SwanStation, 1.4 s on Beetle).

Checked on test disc 5: the station test on both cores (all good); the canal spot on both cores (clean water); a flash scan
of walking, driving, boarding, flying, space, launch, the station, its hub and standing (no flashes, no black frames;
picture changes without a display flip: 16 per 30 s flying and 3 in space, test 4 10 and 10); ten minutes of random play on both cores
(nine of nine checks each; SwanStation seed 3, Beetle seed 5); the four audio tracks are byte for byte test disc 4's; the
CHD unpacks to the tested image byte for byte; all port tests (200) and `tools/check.py`. Delivered as
`builds/ps1/Star-FlyBack-PS1-stock-test5-US.chd` in the project files (not in the repository).

Traps found on the way:

- A function that is native in one set and called from resident code or another set reaches the guest's copy through its
  `__ov` stub while its set is out, so its parameter list must stay the C one even when every caller in its own file is
  native. Same-set interpreted callers are harmless: they only reach the native entry while the set is in.
- Keeping a function's C list with `@llvm.used` also keeps it from being inlined away, so requesting more functions by name
  grows a set: set 1 has 9 bytes left in its slot, and the next helper moved into it needs room found first.
- Replays diverge chaotically across builds: a change to the flight and space page lists alone moved the driving replay by
  6 %, so compare several modes and both cores before calling a change a gain or a loss.

Still open: nothing but the station hub reaches 24 pictures a second. Next levers while driving (SwanStation, test 5): the
minimap blitter at IWRAM `0x03002e14` (the largest part of the interpreter's 6.7 %), CD waits (`clk_poll` 4 %), the polygon
path (`sfn_poly` 4 %), `sfn_model_draw` (3.9 %) and the sprite layer (`pp_obj_spr` 3.6 %); then the boarding hold and
Beetle's driving.

### B3 at stock speed, round 5: register copies in the IWRAM block (2026-12-07)

Test disc 6 is build r5c from `wip/ps1-stock5`. Pictures per second in emulated time at stock settings, emulator only (no
phone or hardware run).

The same disc, the same save state and the same recorded input, with the new path off (`iw_block_copies` set to 0 by a rig
poke after the state loads) and on:

| Same disc, same recorded play | SwanStation, off | SwanStation, on | Beetle, off | Beetle, on |
| --- | --- | --- | --- | --- |
| Walking | 15.05 | 15.05 | 10.89 | 10.89 |
| Driving | 11.49 | 12.32 | 6.66 | 7.66 |

The replays against test disc 5 (each disc's own states, the same recorded input, routes that end within 5 units), test 5
then test 6. SwanStation: walking 15.2 and 15.1, driving 10.5 and 12.3 (disc reads 0.43 and 0.23 a second), flying 17.0
and 17.4, space 21.3 and 21.2. Beetle: walking 11.0 and 10.9, driving 7.0 and 7.7 (0.2 and 0.2), flying 11.8 and 12.2,
space 15.8 and 15.8. The modes, each from its own route on each disc, test 5 then test 6: SwanStation flying 21.4 and
20.1, space 20.4 and 21.5, hangar 15.5 and 15.5, walking in the station hub 27.9 and 28.0; Beetle 15.3 and 16.3, 16.0 and
16.2, 12.3 and 12.2, 25.7 and 25.7. Ten minutes of random play: SwanStation 16.9 and 17.0 (seed 3), Beetle 12.5 and 12.6
(seed 5). The scripted standing, walking and driving scenes start from each disc's own walk and car and went different ways
on this disc, so they are not compared.

What changed:

- Register copies in the IWRAM block (`merged/iwblock.py`, `B3_IW_BLOCK`): the guest writes plain register copies (`mov rd,
  rm`) over words of the loop the block specializes. Each one stopped the block, the interpreter ran that one instruction
  and the block was entered again. The block now runs such a copy itself (no shift, no flags, no condition, neither
  register `pc`) while the interpreter carries no immediate provenance (`ip_km` is 0, which the block already requires), and
  goes on at the next word through a switch of its own. With the first switch as a shared loop head, clang hoisted the
  block's constants out of the loop onto the stack (548 bytes more, a RAM load per word); the second switch keeps the
  block at 1,864 bytes. `iw_block_copies` (1) is the rig's switch for the comparison above.
- Placement (`stage19/ps1rt/ps1.ld`, `merged/place.py`): test disc 5 kept the block in native Stunt Fox's R3; grown, it no
  longer fits there. In the middle of the runtime's code it moved the interpreter's entry and return code, which cost
  Beetle 4 % walking on the same replay (11.0 to 10.6; SwanStation unchanged). Its section `.iwblock.text` now comes after
  the runtime's other code, so no runtime function moves; native Stunt Fox in R3 moved down 1,488 bytes (the block's old
  room). The runtime has 1,244 bytes left below `0x80028000` (test 5: 3,212) and R3 1,560 (72).
- `tests/iwblock.c`: copies written over three loop words run inside the block; flag-setting, conditional, shifted and
  `pc`-writing moves still stop it.

Checked on test disc 6: the station test on both cores (all good); the canal spot on both cores (clean water); a flash scan
of walking, driving, boarding, flying, space, launch, the station, its hub and standing (no flashes, no black frames; picture
changes without a display flip, the ticker's text, 18 per 30 s flying and 4 in space, test 5 16 and 3); ten minutes of
random play on both cores (nine of nine checks each); the four audio tracks are byte for byte test disc 5's; the CHD unpacks
to the tested image byte for byte; all port tests and `tools/check.py`. Delivered as
`builds/ps1/Star-FlyBack-PS1-stock-test6-US.chd` in the project files (not in the repository).

Traps found on the way:

- A section that a linker script does not name is an orphan placed after the image; the native build links with
  `place.py`'s script, not `ps1.ld`, so a new code section needs a rule in both.
- Code placement moves Beetle's timing by several percent and SwanStation's not at all: compare a change on one disc with a
  rig poke before reading numbers across discs.
- The longest holds while driving (up to 45 frames on SwanStation's drive replay, on the same frames on every run) are disc
  reads: two thirds to three quarters of the samples inside the two longest wait on the CD. They are not a slowdown that
  builds up.

Still open: nothing but the station hub reaches 24 pictures a second. Next levers while driving (SwanStation, test 6
replay): the sprite layer (`pp_obj_spr` 4.7 %), the wall and polygon paths (`sfn_sf_fast_wall` 4.5 %, `sfn_poly` 4.5 %,
`sfn_sf_fast_fill_trap` 3.4 %, `sfn_model_draw` 3.1 %), CD waits (`clk_poll` and `cd_waitint` 3.8 %, the long holds), the
block's guest reads (`ip_rd` from inside the block, 1.3 %) and Payback's `0x08019b80` interpreted (1.3 %).

### B3 at stock speed, round 6: the sharp picture, the sky by the GPU, traffic held in space, new page lists (2026-12-08)

Test disc 7 is build t13H of `wip/r3-ps1city` at 5e709b5: GBA round 3 (`wip/r3-int` 406d04a, the tree of main's v12.34)
with the tractor beam's capped turn and the chase camera's rules (`wip/r3-beamcam` 48de7ca and 45ecdaa), built with page
lists from a profile run of its own ROM (private, not in the repository). "Test 6's code" is a full `build_b3.py` of 0799762
(#73) with this round's private inputs: not byte for byte test disc 6 (the recovered inputs lay the disc out differently),
but built and measured the same way as test 7. Pictures per second in emulated time at stock settings, at each core's own
frame rate, emulator only (no phone or hardware run).

| | SwanStation, test 6's code | SwanStation, test 7 | Beetle, test 6's code | Beetle, test 7 |
| --- | --- | --- | --- | --- |
| Standing (six places, 10 s each) | 17.36 | 18.31 | 12.74 | 12.45 |
| Walking (six places, 10 s each) | 16.48 | 16.37 | 12.20 | 11.70 |
| Six fixed lines over the city (y 6,000, 10 s each) | 14.84 | 16.40 | 11.39 | 11.17 |
| (sectors read, longest hold) | 260, 1,688 ms | 200, 1,053 ms | 230, 968 ms | 218, 801 ms |
| Flying low straight on from the boarding place, 20 s | 16.50 | 16.05 | 11.44 | 10.09 |
| (sectors read, longest hold) | 30, 485 ms | 48, 886 ms | 26, 767 ms | 36, 1,235 ms |
| Space, 30 s | 16.62 | 21.47 | 12.69 | 16.32 |
| Beside Fox Station, 40 s | 17.62 | 20.94 | 13.14 | 15.38 |
| Hangar (station plan, 10 s) | 15.35 | 15.35 | 11.99 | 11.79 |
| Hub (station plan, 15 s) | 13.03 | 12.63 | 9.99 | 9.32 |
| Boarding: longest hold (sectors read) | 3.26 s (191) | 2.83 s (174) | 2.75 s (201) | 2.49 s (176) |

The six-spot flying and driving scenes are not compared: each build flies or drives its own pad plan from its own boarding
place or car, and they end in other places (on test 6's code the drive ended against a wall, a car standing still).

What changed:

- The picture (`stage19/ps1rt/ppu12.h`, `rt.c`; `stuntfox/src/render.c`, `render.h` and `draw2d.c` under `PS1 && MERGE`).
  On the Star-FlyBack disc the picture is 256 pixels wide by default, one PS1 column for each GBA column with black edges,
  and no backdrop rectangle. L2+R2 (neither is a GBA key) switches to the 320-pixel picture; the video mode changes with the
  flip of the first picture drawn for the new width, never before. The sky: `r_sky` hands its bands to the runtime
  (`sf_sky_page`, `sf_sky_open`, `sf_sky_band`, in `natbuild.py`'s `RUNTIME`), the page carries palette index
  `SF_SKY_MARK` (224) where the sky shows, and the PS1 draws the sky as its own smooth strips under the page; any other colour
  that would come out as 224 is drawn as its twin 168 (`SF_SKY_KEEP`). The runtime code behind the native code grew to 8,232
  bytes: `RT_SPILL` 0x2400 (`place.py`). Host test `tests/test_b3_ppusky.py` with `tests/ppu_sky_native.c`.
- Payback's traffic held in space: `rt.c`'s `hk_traffic`, the MIPS twin of the GBA's `sf_hook_traffic` (round 3), honours
  the hold byte. Host test `tests/test_hk_traffic.py`.
- `planet.c`'s `hq_clip` (main's 95b69bb, after test disc 6) is native in set 1. A static helper with a unique name stays
  interpreted behind a guest stub unless `natbuild.py` names it, and interpreted it took 64 % of every frame in space over
  the city. With the traffic hold: space 16.6 to 21.5 on SwanStation and 12.7 to 16.3 on Beetle.
- Page lists. Test 6's lists, recovered from its disc, no longer fitted the grown ROM: with them, flying low read 48 and 58
  sectors (SwanStation, Beetle) where test 6's code read 30 and 26, and boarding held 4.21 and 3.34 s. The new lists come from
  a profile of the final ROM on SwanStation (57,010 frames: walks and drives from the start and elsewhere, flights from the
  boarding place and far from it, space and Fox Station, including the play the table measures; the six fixed lines are in
  no profile): LEVEL 300 and SPACE 189 pages coldest first, LOAD 250 in first-read order, and FLIGHT the 238 pages read in 8
  or more of the 12 profiled flight stretches (not the 300 hottest). Picked by a rule written down before the last two
  candidates were measured: a SwanStation boarding hold no longer than test 6's code's, the six lines at least as fast, then
  the best low flight. Sets 1/2/3 are 79,683 / 52,791 / 45,215 bytes in a 79,872-byte slot; R1 is 281,786 bytes, with cold
  groups from 35 interpreted as before.

Checked on test disc 7: the station plan (`s_soak.py PLAN=station`: docking by the beam from the GBA fixture's pose, the
hangar, the hub, rooms 2 to 9 and back, the hangar again) with every per-frame check, 11 of 11 on both cores. Random play, 3
minutes each, seeds 1 and 2 on both cores and seed 3 on SwanStation: 10 of 10 checks, except check 10 (sky colour) on one
frame each of SwanStation seed 3 and Beetle seed 2, where Payback's phone icon (an OBJ sprite) stands over the sky and the
check's OAM mask did not yet hold it (the artefact seen before on round 3 builds). Check 7 (flicker runs) is 0 in every run:
neither the chase camera under the ship nor the Arwing's fins across the picture, both seen on earlier round 3 builds, shows.
The width switch on both cores (no odd frames). `tools/check.py` (all gates) and `tools/check.py --suite ps1` at 5e709b5.
The four audio tracks are byte for byte test disc 6's; Payback's song 3 is not on the disc. The CHD unpacks to the tested
image byte for byte. Delivered as `builds/ps1/Star-FlyBack-PS1-stock-test7-US.chd` in the project files (not in the
repository).

Traps found on the way:

- Page lists go stale when the ROM grows, even where most pages keep their bytes (236 of the old FLIGHT list's 290 pages):
  make them again from a profile of the ROM that ships.
- The flight block should hold only what most flights read. It is read when flight starts, through the RAM frames into the
  L2 store (316 pages together); each page it names that the boarding place does not already hold costs boarding time and
  pushes out the oldest page, which is the boarding place's own city: flying low there reads it again. The 300 hottest
  flight pages gave a 4.36 s boarding hold and 90 sectors of low flight on SwanStation.
- The six-spot scenes do not compare across builds (a faster or slower build turns at other moments; one spot ended at x
  118,705 on one build and 8,480 on another). Six fixed straight lines do: their end points agree within about 3,000 units.
- Turning the city's `LOOK_*` switches on for the PS1 adds 6,096 bytes of resident native code, past R1's room: cold group
  34 runs interpreted and a soak's longest hold grew from 4.48 to 5.37 s. They stay off on the PS1.

Still open: below 24 pictures a second in the city, in flight, in space, in the hangar and in the hub. Flying low still stops
for the disc (the table): on Beetle, 18 pages in 20 s, none in the FLIGHT list, each read in 2 to 7 of the 12 profiled
flight stretches; a FLIGHT list of the pages read in 7 or more (275) would hold 10 of them, at the cost of boarding time and
the boarding place's own pages. On Beetle the work per picture is a little higher than on test 6's code: standing -2 % and
walking -4 % at 0 to 4 sectors; over the city, with an earlier set of lists at close sector counts, -2 % on a line ending at
y 7,355 and -10 % on one ending at y 12,647. Not pinned down.

## What the existing stages actually contain

| Area | Current source state | Remaining acceptance |
| --- | --- | --- |
| Guest execution | Stage8 interpreter fallback and stage10 packaging support are included with the stage16 runtime. | Rebuild matching private translation metadata and verify coverage in the final game. |
| Menus and HUD | Stage12 PPU-lite plus later stage16 composition are present. Older claims that no PPU exists are obsolete. | Finish the explicitly deferred glow/logo, menu 3D models and BLDY behavior; compare actual menu transitions. |
| Controls and saving | Later pad packet handling, latched input, memory-card save paths and saved-card-aware menu assistance are present. | Re-run blank and initialized cards, digital/analog pads, pause/resume and quit/restart on the combined build. |
| Cities | The runtime follows the guest map and uses an interpreter fallback for cold code that conflicts with world data. | Exercise all maps and real level changes on the combined image. |
| Vehicles, people and trees | Stage17 geometry/tree changes and stage18 wheel, shading and LOD refinements now assemble together. | Measure frame cost and visual behavior after the `-Os` and cache-allocation changes. Cached per-class display lists remain unfinished. |
| Full merged Stunt Fox game | [The merged-ROM scout](stage8/merged_plan.md) is an architectural plan, not a completed port. The current runtime still has a 2048-page/8-MiB ROM window. | Address-space expansion, merged-code discovery/overlay coverage, the GPU backend for the merged renderer, and the space/station/mission/settings paths still need implementation and gameplay proof. |

References: [stage10](stage10/README.md), [stage12](stage12/README.md),
[controls and saves](stage13/ctl_saves_gameplay/README.md),
[city following](stage13/cities/README.md), [stage17 models](stage17/models/README.md),
[stage17 trees](stage17/trees/README.md), and [stage18 refinements](stage18/models/README.md).
In particular, stage18 explicitly lists unfinished menu effects and model work;
the earlier [PS1 plan](PS1_PLAN.md) must be read alongside these later sources.

## Validation and its limits

The current ROM-free unit suite passes **38 tests**. The native module check
(stage19 sources, Clang/LLD 18.1.3) uses the real production linker script and
the interpreter-enabled title-boot configuration of the release profile, then
links the test profile (KPLAN and PADDBG) as well; every linked function must pass
`tools/mips1_lint.py`:

| Native allocation | Used | Reserved before the next owner |
| --- | ---: | ---: |
| C runtime and interpreter, with minimal generated-table fixtures (release / KPLAN test) | 91,332 / 94,612 bytes | 98,304 bytes |
| Ragdoll code and data | 79,492 bytes | 94,208 bytes |
| Combined renderer code and data | 90,684 bytes | 94,208 bytes |
| PPU scratch | 4,096 bytes | 4,096 bytes |
| Cold-veneer scratch | 4,096 bytes | 4,096 bytes |

The same check deliberately rejects an invalid three-page cache, the old
64-page cache overlapping ragdoll code, and a ragdoll allocation growing into
PPU scratch. It also links the full-cold simulator with a 512-page virtual
cache, rejects that cache under both physical linker scripts, and rejects a
cache that exceeds the simulator's upper bound. The host tests verify the
real simulator copy predicate at both scratch boundaries, the shared entity ABI and nonoverlapping
VRAM layout. These checks exercise real compilers and linker assertions; the
build-publication tests separately use mocked tools to reproduce failure paths.

Generated guest tables and game assets are placeholders in the ROM-free native
check. A separate private build below uses real inputs and passes the physical
linker assertions. The runtime, renderer and world allocations have limited
free space, so subsequent changes must pass those same assertions. Historical
stage17/18 results used PCSXR HLE; they do not replace the current evidence.

### Private baseline boot checkpoint

The supplied original 8 MiB guest was rediscovered and paired with all eleven
converted worlds. Three ARM-versus-MIPS boot snapshots matched without I/O or
memory differences. The discovery simulator first exposed a real scratch
collision: a cold function at `0x8017a25c` occupied the PPU reservation. Moving
the translation gap to the actual scratch boundary fixed that exception.

| Private check | Observed result |
| --- | --- |
| Guest discovery | 220,981 instructions |
| World pack | Eleven worlds, 5,847,040 bytes |
| Boot lockstep | Three matching snapshots, 3,196 I/O events each |
| Extended-memory discovery | Level starts at frame 1103; gameplay snapshot at 1165.7; run completes at frame 1501.7 with level clock 201 and ten entities |
| Cold-code exclusion | All 3,299 generated spans avoid `0x8017a000..0x80200000` |
| Physical EXE and ISO | Strict `ps1.ld` link passes; translated prefixes match; both disc passes agree on sector locations |
| PCSX-ReARMed HLE | Real language-selection screen rendered during a bounded 3,600-frame run |

The physical image uses 96,320 of the runtime region's 98,304 bytes, leaving
1,984 bytes. Its largest world fills the 239,616-byte world window. The actual
private EXE SHA-256 is
`9bd2ac66025e5e29d6e314b3533665a56cdb77708576c92a9c2a00a68f0ee075`;
the ISO SHA-256 is
`bdc0bd648d7fadea4c4390c7a85f6a033eff3206d6f04e3354f665fb40daedbc`.
Game-containing artifacts are not stored in this repository.

The HLE run ended at language selection with the guest level clock still zero.
It establishes boot and title-screen rendering, not physical-layout gameplay,
menu/controller acceptance, memory-card persistence, audio, performance, a
real BIOS or hardware behavior. Discovery's gameplay clock belongs to its
extended-memory simulator and is not substituted for that missing evidence.

## Next port milestone

1. Continue from the matching private 8 MiB translation/map set and the verified
   physical-layout boot image. Preserve its manifest and two-pass disc checks.
2. Advance beyond language selection, then run saved-card menu paths, every city,
   pause/resume, restart, vehicles/people, HUD, audio and map transitions; record
   screenshots and frame timing. Check texture persistence after both 4-bit and
   8-bit OBJ uploads.
3. Finish the documented menu/fade and performance gaps, then establish a
   real-BIOS emulator baseline before treating the image as a release candidate.
4. Continue the full merged Stunt Fox port with an explicit address-space and
   renderer-backend milestone. The larger GBA milestone cannot be substituted
   into this baseline by changing only the input filename.
