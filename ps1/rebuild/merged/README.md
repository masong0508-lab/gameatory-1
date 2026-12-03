# Build Star-FlyBack for PlayStation

From a full checkout, run the commands below on Linux with Python 3.12, LLVM 19 (including clang, lld, llvm-extract and the other LLVM tools), genisoimage, ffmpeg, patch, NumPy, Pillow and Unicorn 2.1.4. The build uses your original European Payback GBA cartridge dump and writes generated game data and a CUE/BIN disc to a new directory outside the checkout.

```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
python3 ps1/rebuild/merged/build_b3.py --check
python3 ps1/rebuild/merged/build_b3.py --rom "/path/to/Payback Europe.gba" \
    --amiga "/path/to/Amiga Payback" --out "/path/to/new-output"
```

The Amiga folder contains `maps/` and supplies bridge and water annotations. Omit `--amiga` for a cartridge-only build. Open `disc/Star-FlyBack-Coast.cue` alongside its BIN. If you use CHD, convert that CUE with `chdman createcd` to preserve all four audio tracks.

The build compiles the GBA guest, translates Payback, compiles the native renderer against the guest ELF, packs all eleven worlds, renders the CD audio from the cartridge, and checks the final disc. Fox Station walking, camera updates, room geometry and labels run as native PlayStation code. The linked cartridge supplies their original state and artwork. The geometry and disc reports include the cartridge and disc hashes.

Original-game coverage and function rankings are rebuilt using a simulator pinned in the checkout's Git history. If you already have these four files from your original-game rebuild, `--seeds /path/to/seed-directory` reuses them. They are trusted local Python pickles named `cov_L3.pkl`, `rank_S0.pkl`, `rank_B.pkl` and `rank_S.pkl`.
