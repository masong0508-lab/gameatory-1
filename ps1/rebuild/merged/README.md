# Build Star-FlyBack for PlayStation

From a full checkout, run the commands below on Linux with Python 3.12, LLVM 19 (including clang, lld, llvm-extract and the other LLVM tools), genisoimage, ffmpeg, patch, NumPy, Pillow and Unicorn 2.1.4. The build uses your original European Payback GBA cartridge dump and writes generated game data and a CUE/BIN disc to a new directory outside the checkout.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
python3 ps1/rebuild/merged/build_b3.py --check
python3 ps1/rebuild/merged/build_b3.py --rom "/path/to/Payback Europe.gba" \
    --amiga "/path/to/Amiga Payback" --out "/path/to/new-output"
```

The Amiga folder contains `maps/` and supplies bridge and water annotations. Omit `--amiga` for a cartridge-only build. Open `disc/Star-FlyBack-Coast.cue` alongside its BIN. If you use CHD, convert that CUE with `chdman createcd` to preserve all four audio tracks.

### Stock-speed inputs (December 7)

The stock-speed test discs add three optional inputs, each recorded from your own cartridge in the emulator rig. They are private, like the disc, and none of them is in the repository.

- `--play-weights FILE`: a play profile of the merged game. Translated code that a level really runs is laid out first, so less of it is left to the interpreter.
- `--level-pages FILE`: the cartridge pages a level reads in play, coldest first. They become `LEVEL.BIN`, read in one go when the level clock starts instead of one disc seek per page during play.
- `--load-pages FILE`: the pages the level loader reads, in the order of its first reads. They become `LOAD.BIN`, read when loading begins.
- `--space-pages FILE` (round 3): the pages flying in space reads, coldest first. They become `SPACE.BIN`, read in one go when the ship reaches space.
- `--flight-pages FILE` (round 3): the pages flying over a city reads, coldest first. They become `FLIGHT.BIN`, read in one go when a flight starts (boarding the Arwing in a city) and when the ship comes back down from space. Boarding then pauses for about 2 seconds while the missing pages load, instead of the flight stopping for a disc read two or three times a second for its first twenty seconds.

A page list holds hexadecimal 4 KiB page numbers separated by spaces or new lines; `#` starts a comment, a repeated number is ignored, and 1 to 1000 pages are allowed. Without the page lists the disc still works, but at stock settings the wait before a level grows from about 6 to about 21 seconds, walking loses about a third of its pictures, and flying and space stop for the disc one to three times a second (SwanStation, emulator only). The runtime only reads the pages of a block that are not already in memory, and a block's read stops the game's clock, so nothing in the game moves on while it loads. To confirm that the blocks reached a disc, look at the "disc LBAs" line in the build's `logs/03-physical-iso.log`: it ends with the first sectors of `LEVEL.BIN`, `LOAD.BIN`, `SPACE.BIN`, `FLIGHT.BIN` and `OVL.BIN`, in that order, one number for each block the build was given (the build stops with "missing ISO directory entry" if a given block did not reach the disc).

The build turns on the native code sets (`SFNAT_OV=1`, see the merged README's "B3 phase 4"): flying, space and Fox Station run as native code that loads from `OVL.BIN`. Discs built before round 3 by this script lacked them, so flying ran interpreted at about 1 picture a second; test discs 3 and 4 were built with them. It also defaults to `--ext-pages 8` (the test discs' setting, which leaves every cold group of translated code loadable); `auto` was the default before.

### Stock-speed preview

Add `--scratchpad-registers` to the build command above to try the December 3 performance preview. Keep the emulator at 100% speed with normal CD read and seek speeds. The interpreter keeps its guest registers in the PS1 CPU's 1 KiB scratchpad. The change applies to the merged PS1 game. The measured driving results vary by city, so the standard build remains available through the command above.

The table counts completed game pictures per second over 1,200 emulated refreshes, following a 300-refresh warmup. Both builds started the warmup at the same coordinates and heading with textures enabled. The walk used directional input. The driving test boarded a saloon and held the accelerator. Traffic and distance traveled could differ during the test.

| Stock core and route | Release walk | Preview walk | Release drive | Preview drive |
| --- | ---: | ---: | ---: | ---: |
| SwanStation · Freedom City | 2.44 | 2.69 | 1.05 | 0.95 |
| SwanStation · Los Francos | 3.94 | 3.49 | 1.60 | 2.29 |
| SwanStation · Desert Deathmatch | 3.24 | 3.69 | 2.54 | 3.09 |
| Beetle PSX · Freedom City | 1.90 | 2.15 | 0.70 | 0.80 |
| Beetle PSX · Desert Deathmatch | 2.80 | 2.95 | 0.90 | 1.45 |

The SwanStation Fox Station hub walk rose from 2.29 to 2.89 pictures/s. In a longer, 3,600-refresh Freedom City drive, SwanStation averaged 4.37 pictures/s on the release and 4.75 on the preview. The short drive still held one completed picture for 98 refreshes, about 1.64 seconds. These runs fall well short of 24 FPS. They used desktop cores with assisted setup. Android DuckStation and physical hardware remain untested.

The short SwanStation drives in Los Francos and Desert Deathmatch each recorded one large brightness reversal as nearby scenery crossed the camera. The city tests recorded zero rapid palette reversals or saturated-red flash pairs on the preview.

Replaying the longest Freedom City hold from one saved instant with the accelerator held reproduced all 98 refreshes at stock settings. Seven physical cartridge-page reads occurred before the next native picture. Preloading just those seven pages into the existing backing cache in the saved state reduced the same hold to 45 refreshes (0.75 seconds) at stock CPU and CD speed. Both replays produced the same 240 × 160 guest framebuffer and palette and interpreted 27,862 guest instructions. Even the preloaded run restored 114 pages from video or sound memory. The preload isolates the cost of those reads for this picture and requires advance knowledge of the route.

Two subsequent builds tested different ways to reduce that cost. Favoring repeatedly used pages raised the short Freedom City drive from 0.95 to 1.40 FPS but lowered the Los Francos drive from 2.29 to 1.40. Precomputing cartridge-page checksums reached 1.25 and 1.69 FPS on the same two drives. Both experiments stayed private. The rig's speed session now records completed native pictures per second and the longest observed hold in milliseconds for windows spent entirely in a native level. When symbols are available, the report includes the physical reads, backing-cache restores and interpreted instructions during that hold.

On the reference Freedom City drive, the release made 45 physical cartridge-page reads from CD and interpreted 576,160 ARM or Thumb instructions in 1,200 refreshes. An adjacent-page read-ahead build reduced requests in Desert Deathmatch, but raised Freedom City's drive from 45 to 54 requests and lowered it to 0.75 FPS. Both city routes are needed to assess changes to the disc cache.

The build compiles the GBA guest, translates Payback, compiles the native renderer against the guest ELF, packs all eleven worlds, renders the CD audio from the cartridge, and checks the final disc. The geometry and disc reports include the cartridge and disc hashes.

Original-game coverage and function rankings are rebuilt using a simulator pinned in the checkout's Git history. If you already have these four files from your original-game rebuild, `--seeds /path/to/seed-directory` reuses them. They are trusted local Python pickles named `cov_L3.pkl`, `rank_S0.pkl`, `rank_B.pkl` and `rank_S.pkl`.
