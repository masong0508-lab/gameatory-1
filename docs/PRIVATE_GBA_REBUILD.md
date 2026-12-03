# Private full-music GBA rebuild

This source-only helper is a recovery path for the owner's verified full-music
cartridges from 3774a1f and 2d5c6d4. It does not contain any ROM, music, map, or generated
game data. It avoids re-encoding music, but still performs the complete current
source build. Use a private Linux workspace with LLVM 19 and the Python
dependencies in stuntfox/requirements.txt. Keep all inputs and outputs outside
the tracked checkout; never upload them to GitHub.

Inputs already preserved in the owner's Library:
- StarFlyBack-Verified-Archive/Private-Inputs: original European GBA ROM and
  Payback_Amiga_EN.zip; LLVM 19 toolkit. The exact saved ZIP can be used directly.
- StarFlyBack-Verified-Archive/3774a1f: GBA package containing the verified
  32 MiB donor cartridge, SHA-256
  66aff403de0d31a8a64294a8146a81b29bf76e480fe5cf7d5870620730e9c4be.

The December 3 Fox Station Complete ZIP or its extracted 32 MiB cartridge can
also supply the 16 music streams. The cartridge SHA-256 is
`a4473b6bb3ed80121322f7824f3f8bf31f4925ddbde6b04bb63d9b9c660e95b3`.
Pass either file as `--donor` in the command below. Renaming the ZIP after a
download is fine.

From the current source checkout:
```sh
export PATH="/usr/lib/llvm-19/bin:$PATH"
python3 -m pip install -r stuntfox/requirements.txt
python3 -u stuntfox/tools/rebuild_full_music.py \
  --rom "/private/Payback (Europe) (En,Fr,De,Es,It).gba" \
  --amiga "/private/Payback_Amiga_EN.zip" \
  --donor "/private/StarFlyBack-FoxStation-GBA-3774a1f.zip" \
  --out "/private/StarFlyBack-Art-Current.gba"
```

The helper accepts the exact saved ZIPs or the previously documented extracted inputs.
It checks the archive digests and donor cartridge digest, extracts only the five
classifier inputs into a new temporary directory, and refuses ambiguous map roots.
No archive paths are used as output paths. It requires exact ROM input hashes,
builds without remixes, checks every
encoded stream's length and bounds, refuses audio/game-data overlaps, restores
the three audio allocations and updates the radio count without copying old
executable bytes. It verifies all 16 streams and the excluded-song regions.
Existing outputs are not overwritten. A failed build leaves no delivered ROM.
The output still requires actual emulator tests of the Fox toggle, save/load,
station interactions and FPS, and flicker checks. No claim of new ROM
acceptance follows from ROM-free CI. This is not a substitute for a verified
full PS1 disc.
