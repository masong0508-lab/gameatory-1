#!/bin/bash
# Milestone B stage B1: the merged Star-FlyBack GBA ROM (stuntfox/build.py ROM --merge --no-remixes --amiga DIR, 16 MiB) on the PS1.
#   usage: ROM=/abs/merged.gba bash tools12/build_msb.sh NAME ["extra cflags"]      (run in a prepared tree whose out/ holds the merged
#          translation: ps1/msb/translate_msb.sh, then the boot image, SF3M.BIN and pr_lb / pr_l of that run)
# The original game's entry point tools12/build.sh is unchanged and still builds rc10 byte for byte; this one adds, on top of the same
# release flags (rc10, tools12/build.sh):
#   -DMERGED     16 MiB ROM window (4096 pages, rt.c ROM_NPG, the page table to 0x8002e000, 8 interpreter stacks), an error screen for a page past
#                the image, the intro translated (prune.py without id 3, interp_glue.h), pg_fr in the ragdoll region
#   MERGED=1     ps1rt/build.sh accepts the 16 MiB ROM and checks the intro site the merged way; ROM.BIN on the disc is the merged ROM (song 3 zeroed by
#                stuntfox's mkmusic.drop_song)
#   61 resident ROM pages (t/resident_msb.txt), the pause block t/pause_pages_msb.txt (both: the original lists with the pages of the map column
#                table, 0x081aa8e0.. moved by 0x655720 to 0x08800000, remapped by ps1/msb/mkpagelists_msb.py)
# TEST discs only until Milestone B's B7 (PLAN.md).
set -euo pipefail
: "${ROM:?set ROM to the merged Star-FlyBack ROM (16 MiB)}"
case "$ROM" in /*) ;; *) ROM="$PWD/$ROM" ;; esac
[ "$(stat -c %s "$ROM")" = 16777216 ] || { echo "build_msb.sh: the merged ROM must be 16 MiB (--no-remixes)" >&2; exit 2; }
cd "$(dirname "$0")/.."
export ROM MERGED=1 ROMPAGES=4096 PZLIST=t/pause_pages_msb.txt PRUNE_DROP=3      # PRUNE_DROP: mkps1.py writes STUBTAB without id 3, as the translation was made
flags=" -DMERGED ${2:-} "
# The native CPU renderer leaves its texture atlas available for ROM backing.
# Keep historical hardware experiments selectable for exact A/B comparisons.
if [ "${B3_STOCK:-1}" = 1 ] && [[ $flags == *" -DMERGED_NATIVE "* && $flags == *" -DB3_SPU_CDDA_ONLY "* && $flags == *" -DB3_SPU_CACHE "* && $flags != *" -DB3_GPU_FRAME "* ]]; then
    flags+=" -DB3_VRAM_CACHE -DB3_VRAM_FIRST -DB3_NATIVE_VBLANK -DB3_IP_CACHE -DB3_IP_LOOP -DB3_IW_BLOCK -DB3_HOOK_FAST -DCD_LAZY_PAUSE=1 -DB3_PAD_EVERY=2 -DPAD_SEL_DELAY=150 -DPAD_END_DELAY=50 -DPP_OBJ2"
    # disc 15: the pause block read at Start (rt.c pz_start), before the pause menu's own reads; the store stays on through the pause
    flags+=" -DPZ_START"
    if [ -n "${SFNAT:-}" ] && grep -Eq '^#define SF_NAT_SCALAR_SETS [1-9][0-9]*u$' "$SFNAT/sfnat_place.h"; then
        flags+=" -DB3_SCALAR_LINES"
    fi
    # the runtime with its branch delay slots filled and checked (ps1rt/build.sh, merged/delayslot.py): about 5% more pictures standing
    export RT_DSLOT="${RT_DSLOT:-1}"
fi
# Stock speed: the cold table holds the functions the runtime can load, and the cell fix is found in this disc's cold image (merged/coldfit.py).
if [[ $flags == *" -DMERGED_NATIVE "* ]] && [ -n "${SFNAT:-}" ]; then
    flags+=" $(python3 merged/coldfit.py out/pr_lb "$SFNAT/sfnat_place.h") "
fi
NPAGES=61 RPG=${RPG:-t/resident_msb.txt} bash tools12/build.sh "${1:?give an output name}" "$flags"
