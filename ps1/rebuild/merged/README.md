# Build Star-FlyBack for PlayStation

From a full checkout, run the commands below on Linux with Python 3.12, LLVM 19 (including clang, lld, llvm-extract and the other LLVM tools), genisoimage, ffmpeg, patch, NumPy, Pillow and Unicorn 2.1.4. The build uses your original European Payback GBA cartridge dump and writes generated game data and a CUE/BIN disc to a new directory outside the checkout.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
python3 ps1/rebuild/merged/build_b3.py --check
python3 ps1/rebuild/merged/build_b3.py --rom "/path/to/Payback Europe.gba" \
    --amiga "/path/to/Amiga Payback" --out "/path/to/new-output"
```

The Amiga folder contains `maps/` and supplies bridge and water annotations. Omit `--amiga` for a cartridge-only build. Open `disc/Star-FlyBack-Coast.cue` alongside its BIN. If you use CHD, convert that CUE with `chdman createcd` to preserve all four audio tracks.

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

On the reference Freedom City drive, the release made 45 physical cartridge-page reads from CD and interpreted 576,160 ARM or Thumb instructions in 1,200 refreshes. An adjacent-page read-ahead build reduced requests in Desert Deathmatch, but raised Freedom City's drive from 45 to 54 requests and lowered it to 0.75 FPS. Both city routes are needed to assess changes to the disc cache.

The build compiles the GBA guest, translates Payback, compiles the native renderer against the guest ELF, packs all eleven worlds, renders the CD audio from the cartridge, and checks the final disc. The geometry and disc reports include the cartridge and disc hashes.

Original-game coverage and function rankings are rebuilt using a simulator pinned in the checkout's Git history. If you already have these four files from your original-game rebuild, `--seeds /path/to/seed-directory` reuses them. They are trusted local Python pickles named `cov_L3.pkl`, `rank_S0.pkl`, `rank_B.pkl` and `rank_S.pkl`.
