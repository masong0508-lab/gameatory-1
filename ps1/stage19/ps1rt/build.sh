#!/bin/sh
# Build an assembled stage-16+ tree, not this historical overlay in isolation.
# ROM=/path/Payback.gba [NAME=s3] [BLD=bld] [CFL=...] sh ps1rt/build.sh [--check]
# Generated translation/maps belong under ../out; private ROM bytes stay there.
set -eu
set -f
CALLER_DIR=$(pwd)
: "${ROM:?set ROM to your Payback Europe ROM}"
case "$ROM" in /*) ;; *) ROM="$CALLER_DIR/$ROM" ;; esac
export ROM
cd "$(dirname "$0")"

PRD=${PRD:-pr}; NAME=${NAME:-s3}; BLD=${BLD:-bld}; BOOT=${BOOT:-boot.bin}
AUTO=${AUTO:-0}; DEMO=${DEMO:-0}; SNAP=${SNAP:-0}; CFL=${CFL:-}
NO_INTERP=${NO_INTERP:-}; IPEXT=${IPEXT:-}; DOLLDEF=${DOLLDEF:-}
SNAPFILE=${SNAPFILE:-}; SF3SRC=${SF3SRC:-../sf/sf3.c}; LINK_SCRIPT=${LD:-ps1.ld}
PROGPKL=${PROGPKL:-../out/s2/prog_pr.pkl}; export PROGPKL
PS1_CC=${PS1_CC:-clang}; PS1_LD=${PS1_LD:-ld.lld}; PS1_OBJCOPY=${PS1_OBJCOPY:-llvm-objcopy}
PS1_GENISOIMAGE=${PS1_GENISOIMAGE:-genisoimage}; PS1_ISOINFO=${PS1_ISOINFO:-isoinfo}

fail() { echo "PS1 build: $*" >&2; exit 1; }
for label in "$NAME" "$BLD" "$PRD"; do
    case "$label" in ''|.|..|*[!A-Za-z0-9_.-]*) fail "NAME, BLD and PRD must be simple output names" ;; esac
done
case "$BLD" in "$PRD"|s2|"$BOOT"|SF3M.BIN|"$NAME.exe"|"$NAME.iso") fail "BLD aliases a generated input or published output" ;; esac
case "${1:-}" in ''|--check) ;; *) fail "only --check is accepted; configure the build with environment variables" ;; esac

missing=0
for tool in python3 "$PS1_CC" "$PS1_LD" "$PS1_OBJCOPY" "$PS1_GENISOIMAGE" "$PS1_ISOINFO"; do
    if ! command -v "$tool" >/dev/null 2>&1; then echo "Missing tool: $tool" >&2; missing=1; fi
done
for file in "$ROM" ../mkps1.py rt.c crt0.s font.h hw_pad.h hw_card.h hw_cdda.h hw_radio.h hw_stub.h \
    ppu12.h "$LINK_SCRIPT" "$SF3SRC" ../sf/ps1.h ../sf/sfmem.h ../sf/sfdata.s ../tools/mips1_lint.py ../tools/disp_patch_check.py \
    ../rd/doll.c ../rd/ragdoll_ps1.c ../rd/ragdoll_ps1.h ../rd/gte_rp.h ../rd/ps1.h \
    "../out/$BOOT" ../out/SF3M.BIN "../out/$PRD/payback_P.map" "../out/$PRD/payback_P.bin" \
    "../out/$PRD/meta_P.pkl" "../out/$PRD/coldtab_P.bin" "../out/$PRD/rompages_P.pkl" "$PROGPKL"; do
    if [ ! -f "$file" ]; then echo "Missing input: $file" >&2; missing=1; fi
done
# mkps1.py imports prune.py, which reads this assembled ARM stub while packaging.
if [ ! -f ../t/swi5.bin ]; then
    echo 'Missing input: ../t/swi5.bin (assemble it from t/swi5.s; see README.md)' >&2
    missing=1
fi
if [ -z "$NO_INTERP" ]; then
    for file in ../interp/interp.c ../interp/interp.h ../interp/interp_asm.s interp_glue.h ../tools/check_intro_site.py; do
        if [ ! -f "$file" ]; then echo "Missing input: $file" >&2; missing=1; fi
    done
fi
if [ "$SNAP" = 1 ] && [ ! -f ../out/SNAP.BIN ]; then echo 'Missing input: ../out/SNAP.BIN' >&2; missing=1; fi
if [ -n "$SNAPFILE" ] && [ ! -f "../out/$SNAPFILE" ]; then echo "Missing input: ../out/$SNAPFILE" >&2; missing=1; fi
IW_BLOCK=0
case " $CFL " in
    *" -DB3_IW_BLOCK "*)
        IW_BLOCK=1
        [ -n "${SFNAT:-}" ] && [ -z "$NO_INTERP" ] && [ "${MERGED:-}" = 1 ] || fail 'the IWRAM block needs the merged native interpreter'
        for file in ../out/iw.bin ../merged/iwblock.py; do
            if [ ! -f "$file" ]; then echo "Missing input: $file" >&2; missing=1; fi
        done
        ;;
esac
# speed item M11 (-DEXEPACK in CFL): a packed PSX.EXE, rebuilt by crt0 before main (exepack.py)
EXEPACK=0; case " $CFL " in *" -DEXEPACK "*) EXEPACK=1 ;; esac
if [ "$EXEPACK" = 1 ] && [ ! -f exepack.py ]; then echo 'Missing input: exepack.py' >&2; missing=1; fi
# rc9 (-DPZBLOCK in CFL): the pause block PAUSE.BIN, the ROM pages of t/pause_pages.txt in consecutive sectors (rt.c pz_load)
PZ=0; case " $CFL " in *" -DPZBLOCK "*) PZ=1 ;; esac
if [ "$PZ" = 1 ] && [ ! -f ../${PZLIST:-t/pause_pages.txt} ]; then echo "Missing input: ../${PZLIST:-t/pause_pages.txt}" >&2; missing=1; fi
if [ -n "${LVLIST:-}" ] && [ ! -f "$LVLIST" ]; then echo "Missing input: $LVLIST" >&2; missing=1; fi
if [ -n "${LDLIST:-}" ] && [ ! -f "$LDLIST" ]; then echo "Missing input: $LDLIST" >&2; missing=1; fi
if [ -n "${SPLIST:-}" ] && [ ! -f "$SPLIST" ]; then echo "Missing input: $SPLIST" >&2; missing=1; fi
if [ -n "${FLLIST:-}" ] && [ ! -f "$FLLIST" ]; then echo "Missing input: $FLLIST" >&2; missing=1; fi
# Stock speed, B3 phase 4: native Stunt Fox with sets of code that take turns in one slot (ps1/merged/place.py wrote SF_OV_LO): the sets
# leave the EXE and go to the disc as OVL.BIN, which the runtime reads into the slot when the game's mode changes (merged/sfglue.h)
OVL=0
if [ -n "${SFNAT:-}" ] && grep -q '^#define SF_OV_LO ' "$SFNAT/sfnat_place.h" 2>/dev/null; then OVL=1; fi
[ "$missing" = 0 ] || fail 'assemble the source tree and generate its private translation/map inputs first; see ps1/STATUS.md'
# B3's GPU producer is currently a compile/probe target, not a connected
# disc profile. In particular SFNAT substitutes sf3stub.c and uses the
# renderer's RAM. Refuse a misleading or overlapping "GPU build".
case " $CFL " in
    *" -DSF3_B3_BRIDGE "*|*" -DSF3_B3_BRIDGE="*|*" -DB3_SCENE_LO "*|*" -DB3_SCENE_LO="*) fail 'B3 GPU/scene slot needs the future scene-aware link/runtime integration; use its compile/probe gate' ;;
esac
# SPU backing store is an explicit resource-ownership opt-in, not an
# automatic speed flag. Do not use this for a sample/voice/reverb profile.
case " $CFL " in
  *" -DB3_SPU_CACHE "*)
    [ "${MERGED:-}" = 1 ] && [ -n "${SFNAT:-}" ] || fail 'B3 SPU cache requires merged native build'
    case " $CFL " in *" -DB3_SPU_CDDA_ONLY "*) ;; *) fail 'reserve SPU RAM explicitly with -DB3_SPU_CDDA_ONLY' ;; esac
    case " $CFL " in *" -DCDSIM "*) fail 'B3 SPU cache is hardware-only' ;; esac
    ;;
esac
# Optional private B3 cache. Both the generator and the placer must have
# used the same bundle; mismatched ROM/placement must never reach the link.
if [ -n "${B3CACHE_DIR:-}" ]; then
    case "$B3CACHE_DIR" in /*) ;; *) fail 'B3CACHE_DIR must be an absolute private directory' ;; esac
    [ -n "${SFNAT:-}" ] || fail 'B3CACHE_DIR requires SFNAT native placement'
    case " $CFL " in *" -DMERGED_NATIVE "*) ;; *) fail 'B3 cache requires MERGED_NATIVE' ;; esac
    case " $CFL " in *" -DPCACHE1 "*) ;; *) fail 'B3 cache requires PCACHE1' ;; esac
    [ "${MERGED:-}" = 1 ] || fail 'B3 cache is merged-only'
    python3 ../merged/b3_cache_pack.py --rom "$ROM" --verify "$B3CACHE_DIR" --placement "$SFNAT/sfnat_place.h" || fail 'invalid private B3 cache bundle'
else
    case " $CFL " in *" -DB3_CACHE "*) fail 'B3_CACHE requires B3CACHE_DIR' ;; esac
fi
# GPU frame ownership is a matched opt-in in native object and runtime.
# Do not link a GPU producer with the old PPU presenter (or vice versa).
GPU_FRAME=0
case " $CFL " in
  *" -DB3_GPU_FRAME "*) GPU_FRAME=1 ;;
  *" -DB3_GPU_FRAME="*) fail 'use -DB3_GPU_FRAME without a value' ;;
esac
if [ "$GPU_FRAME" = 1 ]; then
    [ -n "${SFNAT:-}" ] || fail 'GPU frame requires native build'
    [ "${MERGED:-}" = 1 ] || fail 'GPU frame requires merged build'
    case " $CFL " in *" -DNOSF3 "*) ;; *) fail 'GPU frame owns city VRAM; requires -DNOSF3' ;; esac
    case " $CFL " in *" -DCDSIM "*) fail 'GPU frame requires hardware GPU' ;; esac
fi
if [ -n "${SFNAT:-}" ]; then
    python3 - "$SFNAT" "$GPU_FRAME" <<'PY2'
import json,sys
from pathlib import Path
p=Path(sys.argv[1])/"b3_native_census.json"
actual=bool(json.loads(p.read_text()).get("gpuframe",False)) if p.exists() else False
if actual != bool(int(sys.argv[2])):
    raise SystemExit("native GPU frame producer and PS1 runtime flags do not match")
PY2
fi
if [ -n "${SFNAT:-}" ]; then
    python3 ../merged/b3_ext.py "$SFNAT" "$ROM" || fail 'invalid expanded cache placement or seed'
fi
python3 - "$ROM" "${MERGED:-}" <<'PY'
from pathlib import Path
import sys
size = Path(sys.argv[1]).stat().st_size
if sys.argv[2] == '1':      # Milestone B (tools12/build_msb.sh): the merged Star-FlyBack ROM, 16 MiB, with -DMERGED in CFL
    if size != 16 * 1024 * 1024 or ' -DMERGED ' not in ' %s ' % __import__('os').environ.get('CFL', ''):
        raise SystemExit(f'PS1 build: MERGED=1 needs the 16 MiB merged ROM and -DMERGED, got {size} bytes')
elif size != 8 * 1024 * 1024:
    raise SystemExit(f'PS1 build: expected the 8 MiB Payback Europe ROM, got {size} bytes; '
                     'the current runtime has an 8 MiB page window and cannot build a merged Stunt Fox ROM')
PY
if [ "${1:-}" = --check ]; then echo 'PS1 build inputs and commands are present'; exit 0; fi

# A failed compile must never reach the linker with an old object, or replace
# an earlier successful EXE/ISO. Each invocation starts with an empty workspace.
mkdir -p ../out
WORK=$(mktemp -d "../out/.${NAME}.build.XXXXXX")
mkdir "$WORK/logs"
trap 'status=$?; if [ "$status" != 0 ]; then echo "PS1 build failed; previous outputs kept. Diagnostics: $WORK/logs" >&2; fi' EXIT
run() {
    label=$1; shift
    if "$@" > "$WORK/logs/$label.log" 2>&1; then
        return 0
    else
        status=$?
        cat "$WORK/logs/$label.log" >&2
        echo "PS1 build step failed: $label (exit $status)" >&2
        return "$status"
    fi
}

# -mno-check-zero-division: clang otherwise puts `teq divisor,$zero,7` behind every division; teq is MIPS II and raises a Reserved Instruction
# exception on the R3000A.  The divisors of the runtime and the interpreter cannot be zero (constants, a timer period >= 1, tested determinants).
F="--target=mipsel-none-elf -march=mips1 -mno-abicalls -mfp32 -msoft-float -fno-pic -O2 -Wno-unused-command-line-argument -ffreestanding -G0 -mno-gpopt -mno-check-zero-division -mllvm -disable-mips-delay-filler"
[ "$AUTO" != 1 ] || F="-DAUTOKEYS $F"
[ "$DEMO" != 1 ] || F="-DSF3_DEMO $F"
if [ "$SNAP" = 1 ]; then F="-DSF3_SNAP $F"; export NSNAP=${NSNAP:-14}; fi
# The combined stage17 trees + stage18 models exceed the 92 KiB renderer
# region at -O2 with LLVM 19. Keep the linker's unchanged RAM boundary and
# compile for size. SFOPT is explicit so performance experiments are visible.
SFF="-DSF_NOLIBC --target=mipsel-none-elf -march=mips1 -mno-abicalls -mfp32 -msoft-float -fno-pic ${SFOPT:--Os} -ffreestanding -G0 -mno-gpopt -fomit-frame-pointer -mno-check-zero-division -Wno-unused-command-line-argument -Wno-unused-function -I../sf -mllvm -disable-mips-delay-filler $CFL"
RDF="--target=mipsel-none-elf -march=mips1 -mno-abicalls -mfp32 -msoft-float -fno-pic -O3 -mllvm -inline-threshold=500 -ffreestanding -G0 -mno-gpopt -fomit-frame-pointer -mno-check-zero-division -Wno-unused-command-line-argument -Wno-unused-function -mllvm -disable-mips-delay-filler -DRP_LEVEL=2 -DRP_NS_BASE=3 -DRP_NS_DIV=10 -DRP_NSMAX=6 -DRP_HINGE_LAST=1 -DRP_FAST=1"

mkexe() {
    run "package-$PASS" python3 ../mkps1.py "$ROM" "../out/$PRD" P "../out/$BOOT" "../out/$PRD/rompages_P.pkl" "$WORK"
    # PS1 speed plan (ps1rt/clk.h): the host return addresses of the level loop's get_time calls, for builds that use them
    case " $CFL " in *" -DRTC_PRESENT "*|*" -DSPEEDPROF "*)
        run "limsyms-$PASS" python3 - "../out/$PRD/payback_P.map" "$WORK/syms.c" <<'PY' ;;
import sys
m = {}
for line in open(sys.argv[1]):
    f = line.split()
    if len(f) == 2:
        m[int(f[0], 16)] = int(f[1], 16)
# get_time (0x08077c84) is called from 0x08023d54 (loop entry) and from the limiter at 0x0802471c (elapsed), 0x08024728 (wait), 0x08024758 (t_last)
ra = [m[0x08023d58], m[0x08024720], m[0x0802472c], m[0x0802475c]]
with open(sys.argv[2], 'a') as f:
    f.write('const unsigned LIM_RA_ENTRY=0x%08x, LIM_RA_ELAPSED=0x%08x, LIM_RA_WAIT=0x%08x, LIM_RA_TLAST=0x%08x;\n' % tuple(ra))
print('limiter return addresses', ' '.join('%08x' % a for a in ra))
PY
    esac
    PZI=
    if [ "$PZ" = 1 ]; then
        # page list -> pz_pages.h (sorted, at most 60 pages: rt.c keeps a frame of the pool for anything else) and the block's disc
        # sector -> syms.c (8th field of LBAS; 0 in the first pass, when the ISO does not exist yet)
        run "pzpages-$PASS" python3 - ../${PZLIST:-t/pause_pages.txt} "$WORK/pz_pages.h" "$WORK/syms.c" "${LBAS:-}" <<'PY'
import sys
pages = sorted({int(t, 16) for line in open(sys.argv[1]) for t in line.split('#')[0].split()})
lim = 4096 if __import__('os').environ.get('MERGED') == '1' else 2048     # Milestone B: the 16 MiB merged ROM
if not 0 < len(pages) <= 60 or pages[-1] >= lim:
    raise SystemExit('pause_pages.txt: 1..60 page numbers below 0x%x expected, got %d' % (lim, len(pages)))
with open(sys.argv[2], 'w') as f:
    f.write('#define PZ_N %du\nstatic const u16 pz_pg[PZ_N]={%s};\n' % (len(pages), ','.join('0x%03x' % p for p in pages)))
lb = sys.argv[4].split(',') if sys.argv[4] else []
with open(sys.argv[3], 'a') as f:
    f.write('const unsigned CD_PZ_LBA=%d;\n' % (int(lb[7]) if len(lb) > 7 else 0))
print('pause block: %d pages' % len(pages))
PY
        PZI="-I$WORK"
    fi
    # Stock speed: the level block LEVEL.BIN (LVLIST: a list of the ROM pages a level reads in play, coldest first) and the load block
    # LOAD.BIN (LDLIST: the pages the level loader reads before the level runs, in the order of its first reads); rt.c lv_block.
    # Their sectors are the last fields of LBAS, LOAD.BIN's after LEVEL.BIN's; 0 in the first pass and without a list, and the runtime
    # then reads no block.  Round 3: the space block SPACE.BIN and the flight block FLIGHT.BIN (SPLIST, FLLIST: the pages space and
    # flying read, coldest first; sfglue.h sf_mode_blocks) have the same form; their sectors follow LOAD.BIN's.
    run "lvsyms-$PASS" python3 - "$WORK/syms.c" "${LBAS:-}" "${LVLIST:-}" "${LDLIST:-}" "$OVL" "${SPLIST:-}" "${FLLIST:-}" <<'PY'
import sys
lb = sys.argv[2].split(',') if sys.argv[2] else []
ov = int(lb.pop()) if lb and sys.argv[5] == '1' else 0
fl = int(lb.pop()) if lb and sys.argv[7] else 0
sp = int(lb.pop()) if lb and sys.argv[6] else 0
ld = int(lb.pop()) if lb and sys.argv[4] else 0
lv = int(lb.pop()) if lb and sys.argv[3] else 0
with open(sys.argv[1], 'a') as f:
    f.write('const unsigned CD_LV_LBA=%d, CD_LD_LBA=%d, CD_OV_LBA=%d, CD_SP_LBA=%d, CD_FL_LBA=%d;\n' % (lv, ld, ov, sp, fl))
PY
    if [ -z "$NO_INTERP" ]; then
        case " $CFL " in *" -DB3_IP_CACHE "*) ip_cache=-DB3_IP_CACHE ;; *) ip_cache= ;; esac
        case " $CFL " in *" -DB3_IP_LOOP "*) ip_cache="$ip_cache -DB3_IP_LOOP" ;; esac
        if [ "$IW_BLOCK" = 1 ]; then
            if [ "$PASS" = 1 ]; then
                run iw-block python3 ../merged/iwblock.py ../out/iw.bin "$WORK/guestblock.h"
            fi
            ip_cache="$ip_cache -DB3_IW_BLOCK"
        fi
        run "interp-$PASS" "$PS1_CC" $F $ip_cache -Os -I"$WORK" -I../interp -c ../interp/interp.c -o "$WORK/interp.o"
        run "interp-asm-$PASS" "$PS1_CC" $F -c ../interp/interp_asm.s -o "$WORK/interp_asm.o"
        IPO="$WORK/interp.o $WORK/interp_asm.o"; CFL_IP=-I../interp
    else IPO=; CFL_IP=-DNO_INTERP; fi
    set --
    if [ -n "${B3CACHE_DIR:-}" ]; then set -- -DB3_CACHE "-I$B3CACHE_DIR"; fi
    if [ "${RT_DSLOT:-0}" = 1 ]; then
        # Stock speed (Milestone B): the runtime with clang's branch delay slots filled (backward search only), repaired for the R3000's load
        # delay by ps1/merged/delayslot.py as natbuild.py does for native Stunt Fox, and checked: no load in a delay slot and no instruction
        # reading the register the instruction before it loads, or the build fails.  RT_DSLOT=0: a nop in every slot, as before.
        FD=$(printf '%s\n' "$F" | sed 's/-mllvm -disable-mips-delay-filler/-mllvm -disable-mips-df-forward-search=true -mllvm -disable-mips-df-succbb-search=true/')
        run "runtime-s-$PASS" "$PS1_CC" $FD $CFL $CFL_IP $PZI ${SFNAT:+-I$SFNAT} ${SFNAT:+-DSF3_STUB_LINKED} ${RTOPT:--Os} "$@" -S rt.c -o "$WORK/rt.filled.s"
        run "runtime-dslot-$PASS" python3 ../merged/delayslot.py fix "$WORK/rt.filled.s" "$WORK/rt.s"
        run "runtime-$PASS" "$PS1_CC" $F -c "$WORK/rt.s" -o "$WORK/rt.o"
        run "runtime-dcheck-$PASS" python3 ../merged/delayslot.py check "$WORK/rt.o"
    else
        run "runtime-$PASS" "$PS1_CC" $F $CFL $CFL_IP $PZI ${SFNAT:+-I$SFNAT} ${SFNAT:+-DSF3_STUB_LINKED} ${RTOPT:--Os} "$@" -c rt.c -o "$WORK/rt.o"
    fi
    if [ "$EXEPACK" = 1 ]; then ASF=-Wa,-defsym,EXEPACK=1; else ASF=; fi
    run "startup-$PASS" "$PS1_CC" $F $ASF -c crt0.s -o "$WORK/crt0.o"
    run "symbols-$PASS" "$PS1_CC" $F -c "$WORK/syms.c" -o "$WORK/syms.o"
    run "blobs-$PASS" "$PS1_CC" $F -c "$WORK/blobs.s" -o "$WORK/blobs.o"
    run "renderer-data-$PASS" "$PS1_CC" $F -I../out -c ../sf/sfdata.s -o "$WORK/sfdata.o"
    if [ -n "${SFNAT:-}" ]; then
        # Milestone B stage B2 (-DMERGED_NATIVE): native Stunt Fox (ps1/merged/natbuild.py -> $SFNAT) in place of sf3 and doll.c, linked by the
        # script ps1/merged/place.py wrote; sf3stub.c answers the runtime's references to the two
        run "sfnat-gen-$PASS" "$PS1_CC" $F -c "$SFNAT/sfnat_gen.c" -o "$WORK/sfnat_gen.o"
        run "sf3stub-$PASS" "$PS1_CC" $F -c ../merged/sf3stub.c -o "$WORK/sf3stub.o"
        DRAWO="$SFNAT/sfnat.o $WORK/sfnat_gen.o $WORK/sf3stub.o $WORK/sfdata.o"; LINK_SCRIPT=$SFNAT/ps1_native.ld; SYMLD="-T $SFNAT/sfnat_syms.ld"
    else
        run "renderer-$PASS" "$PS1_CC" $SFF -c "$SF3SRC" -o "$WORK/sf3.o"
        run "renderer-sections-$PASS" "$PS1_OBJCOPY" --prefix-alloc-sections=.sf "$WORK/sf3.o"
        run "ragdoll-$PASS" "$PS1_CC" $RDF -I../rd -c ../rd/doll.c -o "$WORK/doll.o"
        run "ragdoll-sections-$PASS" "$PS1_OBJCOPY" --prefix-alloc-sections=.dl "$WORK/doll.o"
        DRAWO="$WORK/sf3.o $WORK/doll.o $WORK/sfdata.o"; SYMLD=
    fi
    run "link-$PASS" "$PS1_LD" --defsym=ip_stacks=${IPSTK:-0x8002c000} $IPEXT $SYMLD -T "$LINK_SCRIPT" \
        "$WORK/crt0.o" "$WORK/rt.o" $IPO "$WORK/syms.o" "$WORK/blobs.o" $DRAWO \
        ${DOLLDEF:+--defsym=__doll_addr=$DOLLDEF} -o "$WORK/payback.elf"
    # every compiled function must consist of R3000A (MIPS I + COP0 + GTE) instructions only: the build fails otherwise
    run "mips1-lint-$PASS" python3 ../tools/mips1_lint.py "$WORK/payback.elf"
    # rc7: the intro fix patches the ZOO-logo stub site and the overlay hash slots at boot (interp_glue.h): the same words are checked here, so a
    # translation of another shape fails the build instead of booting into the old loop
    if [ -z "$NO_INTERP" ]; then run "intro-site-$PASS" python3 ../tools/check_intro_site.py ${MERGED:+--merged} "$WORK/payback.elf"; fi
    # the dispatch boot patch words (rt.c dsp_new, PLAN.md Stage 2) decode to the blob stubs they assume; without dispatch code nothing is checked
    run "disp-patch-check-$PASS" python3 ../tools/disp_patch_check.py "$WORK/payback.elf"
    if [ "$OVL" = 1 ]; then
        # the sets (sections .ov1, .ov2, ...: one address, load addresses outside RAM) go to OVL.BIN, the rest to the EXE as before
        run "sets-$PASS" python3 - "$WORK/payback.elf" "$WORK" "$PS1_OBJCOPY" <<'PY'
import os, re, struct, subprocess, sys
elf, work, objcopy = sys.argv[1:4]
hdr = subprocess.run([objcopy.replace('objcopy', 'readelf'), '-S', '-W', elf], capture_output=True, text=True, check=True).stdout
sets = sorted(int(m) for m in re.findall(r'\]\s+\.ov(\d+)\s+PROGBITS', hdr))
if not sets or sets != list(range(1, len(sets) + 1)):
    raise SystemExit('sets: .ov1 .. .ovN expected in the ELF, found %s' % sets)
subprocess.run([objcopy, '-O', 'binary'] + [a for k in sets for a in ('-R', '.ov%d' % k)] + [elf, os.path.join(work, 'payback.bin')], check=True)
imgs = []
for k in sets:
    p = os.path.join(work, 'ov%d.bin' % k)
    subprocess.run([objcopy, '-O', 'binary', '--only-section=.ov%d' % k, elf, p], check=True)
    d = open(p, 'rb').read()
    d += b'\0' * (-len(d) % 4)
    if not d:
        raise SystemExit('sets: .ov%d is empty' % k)
    imgs.append(d)
dirs, first = [], 1
for d in imgs:
    n = (len(d) + 2047) // 2048
    dirs.append((first, n, len(d), sum(struct.unpack('<%dI' % (len(d) // 4), d)) & 0xffffffff))
    first += n
head = struct.pack('<4sI', b'OVL1', len(imgs)) + b''.join(struct.pack('<4I', *r) for r in dirs)
out = head.ljust(2048, b'\0') + b''.join(d.ljust((len(d) + 2047) // 2048 * 2048, b'\0') for d in imgs)
open(os.path.join(work, 'OVL.BIN'), 'wb').write(out)
print('OVL.BIN: ' + ', '.join('set %d %d B (%d sectors)' % (k, r[2], r[1]) for k, r in zip(sets, dirs)))
PY
    else
        run "binary-$PASS" "$PS1_OBJCOPY" -O binary "$WORK/payback.elf" "$WORK/payback.bin"
    fi
    # B2: the .data image merge.c start() copies at every level start holds every Stunt Fox file's GBA initial values (native and interpreted)
    if [ -n "${SFNAT:-}" ]; then run "sfdata-check-$PASS" python3 ../merged/datacheck.py "$WORK/payback.elf" "$WORK/payback.bin" "$SFNAT" "../out/$PRD/payback_P.map"; fi
    if [ "$EXEPACK" = 1 ]; then
        # the packer checks its own result (an unpack model from garbage RAM must give the image back) and fails the build otherwise
        run "exe-$PASS" python3 exepack.py "$WORK/payback.bin" "$WORK/payback.elf" "$WORK/$NAME.exe"
        return
    fi
    run "exe-$PASS" python3 - "$WORK/payback.bin" "$WORK/$NAME.exe" <<'PY'
import struct, sys
from pathlib import Path
data = Path(sys.argv[1]).read_bytes()
if not data:
    raise SystemExit('linked PS1 binary is empty')
data += b'\0' * (-len(data) % 2048)
header = bytearray(2048)
header[:8] = b'PS-X EXE'
struct.pack_into('<IIIIIIIIIIII', header, 0x10, 0x80010000, 0, 0x80010000, len(data),
                 0, 0, 0, 0, 0x801fd000, 0, 0, 0)
Path(sys.argv[2]).write_bytes(header + data)
PY
}

mkiso() {
    ISO_DIR="$WORK/iso"
    mkdir -p "$ISO_DIR"
    cp "$WORK/$NAME.exe" "$ISO_DIR/PSX.EXE"
    cp "$ROM" "$ISO_DIR/ROM.BIN"
    if [ -f "../out/$PRD/cold_P.bin" ]; then cp "../out/$PRD/cold_P.bin" "$ISO_DIR/COLD.BIN"; fi
    if [ "$OVL" = 1 ]; then cp "$WORK/OVL.BIN" "$ISO_DIR/OVL.BIN"; fi
    cp ../out/SF3M.BIN "$ISO_DIR/SF3M.BIN"
    if [ -n "$SNAPFILE" ]; then cp "../out/$SNAPFILE" "$ISO_DIR/SNAPST.BIN"; fi
    if [ "$SNAP" = 1 ]; then cp ../out/SNAP.BIN "$ISO_DIR/SNAP.BIN"; fi
    if [ "$PZ" = 1 ]; then
        run "pzfile-$PASS" python3 - "$ROM" ../${PZLIST:-t/pause_pages.txt} "$ISO_DIR/PAUSE.BIN" <<'PY'
import sys
rom = open(sys.argv[1], 'rb').read()
pages = sorted({int(t, 16) for line in open(sys.argv[2]) for t in line.split('#')[0].split()})
open(sys.argv[3], 'wb').write(b''.join(rom[p * 4096:(p + 1) * 4096] for p in pages))
PY
    fi
    # the level, load, space and flight blocks: a sector with "LVP1", n and n page numbers, then those pages of the ROM.  Disc 17: a
    # list may go on with "@map N" lines, each starting the list of map N's own block.  Those blocks go to the file's Z twin
    # (ZFLIGHT.BIN ...), which sorts after every other file, so the first city's files stay where they were on disc 16 (with the maps'
    # blocks inside FLIGHT.BIN, ROM.BIN sat 10,000 sectors further on and boarding in the first city stood 0.8 s longer on Beetle).
    # The first block's sector then has "LVM1", the count of maps and each map's block sector counted from the start of the first
    # block's file (0: the first block) at byte 1024 (rt.c); pass 2 takes the twin's sector from pass 1's disc (same sizes, same sectors).
    for blk in "LEVEL.BIN:${LVLIST:-}" "LOAD.BIN:${LDLIST:-}" "SPACE.BIN:${SPLIST:-}" "FLIGHT.BIN:${FLLIST:-}"; do
        [ -n "${blk#*:}" ] || continue
        PREV=; [ "$PASS" = 1 ] || PREV="$WORK/logs/isoinfo-1.log"
        run "lvfile-${blk%%.*}-$PASS" python3 - "$ROM" "${blk#*:}" "$ISO_DIR/${blk%%:*}" "$ISO_DIR/Z${blk%%:*}" "$PREV" <<'PY'
import re, struct, sys
rom = open(sys.argv[1], 'rb').read()
lists, cur = {None: []}, None
for line in open(sys.argv[2]):
    words = line.split('#')[0].split()
    if words[:1] == ['@map']:
        cur = int(words[1])
        if not 0 <= cur < 16 or cur in lists:
            raise SystemExit('page list: "@map N" with N in 0..15, once each expected, got %r' % line)
        lists[cur] = []
        continue
    for t in words:
        if int(t, 16) not in lists[cur]:
            lists[cur].append(int(t, 16))
for k, pages in lists.items():
    if not 0 < len(pages) <= (320 if k is not None else 1000) or max(pages) * 4096 >= len(rom):
        raise SystemExit('page list %s: 1..1000 page numbers inside the ROM expected (320 for a map), got %d' % (k, len(pages)))
def block(pages, tail=b''):
    head = struct.pack('<4sI%dH' % len(pages), b'LVP1', len(pages), *pages)
    if tail:
        if len(head) > 1024:
            raise SystemExit('page list: a first block of %d pages leaves no room for the maps at byte 1024' % len(pages))
        head = head.ljust(1024, b'\0') + tail
    return head.ljust(2048, b'\0') + b''.join(rom[p * 4096:(p + 1) * 4096] for p in pages)
maps = sorted(k for k in lists if k is not None)
at = 0
if maps and sys.argv[5]:
    sectors = {}
    for line in open(sys.argv[5]):
        found = re.search(r'\[\s*(\d+)\s+\d+\]\s+(\S+)', line)
        if found:
            sectors[found[2].split(';')[0]] = int(found[1])
    first, twin = sys.argv[3].rsplit('/', 1)[-1], sys.argv[4].rsplit('/', 1)[-1]
    at = sectors[twin] - sectors[first]
    if at < 1 + 2 * len(lists[None]):
        raise SystemExit('%s: its maps\' blocks (%s) must come after it on the disc' % (first, twin))
offs, rest = [0] * (maps[-1] + 1 if maps else 0), b''
for k in maps:
    offs[k] = at          # (pass 1: counted from the twin's start; that disc only gives the sectors)
    b = block(lists[k])
    rest += b
    at += len(b) // 2048
tail = struct.pack('<4sI%dI' % len(offs), b'LVM1', len(offs), *offs) if maps else b''
open(sys.argv[3], 'wb').write(block(lists[None], tail))
if maps:
    open(sys.argv[4], 'wb').write(rest)
print('%s: %d pages%s' % (sys.argv[3].rsplit('/', 1)[-1], len(lists[None]),
      ''.join(', map %d: %d' % (k, len(lists[k])) for k in maps)))
PY
    done
    printf 'BOOT = cdrom:\\PSX.EXE;1\r\nTCB = 4\r\nEVENT = 10\r\nSTACK = 801FFF00\r\n' > "$ISO_DIR/SYSTEM.CNF"
    run "iso-$PASS" "$PS1_GENISOIMAGE" -quiet -V "${VOL:-PAYBACKSF3}" -sysid PLAYSTATION -o "$WORK/$NAME.iso" "$ISO_DIR"
}

lbas() {
    run "isoinfo-$PASS" "$PS1_ISOINFO" -l -i "$WORK/$NAME.iso" || return $?
    python3 - "$WORK/logs/isoinfo-$PASS.log" "../out/$PRD/cold_P.bin" "$SNAP" "$SNAPFILE" "$PZ" "${LVLIST:-}" "${LDLIST:-}" "$OVL" "${SPLIST:-}" "${FLLIST:-}" <<'PY'
import re, sys
from pathlib import Path
entries = {}
for line in Path(sys.argv[1]).read_text().splitlines():
    match = re.search(r'\[\s*(\d+)\s+\d+\]\s+(\S+)', line)
    if match:
        entries[match[2].split(';')[0]] = int(match[1])
cold = Path(sys.argv[2])
required = ['ROM.BIN', 'SF3M.BIN', 'PSX.EXE']
if cold.exists(): required.append('COLD.BIN')
if sys.argv[3] == '1': required.append('SNAP.BIN')
if sys.argv[4]: required.append('SNAPST.BIN')
if sys.argv[5] == '1': required.append('PAUSE.BIN')
if sys.argv[6]: required.append('LEVEL.BIN')
if sys.argv[7]: required.append('LOAD.BIN')
if sys.argv[8] == '1': required.append('OVL.BIN')
if sys.argv[9]: required.append('SPACE.BIN')
if sys.argv[10]: required.append('FLIGHT.BIN')
for name in required:
    if name not in entries:
        raise SystemExit('missing ISO directory entry: ' + name)
pages = (cold.stat().st_size + 4095) // 4096 if cold.exists() else 0
print(','.join(map(str, (entries['ROM.BIN'], entries.get('COLD.BIN', 0), pages,
                       entries['SF3M.BIN'], entries['SF3M.BIN'],
                       entries.get('SNAP.BIN', 0), entries.get('SNAPST.BIN', 0))
               + ((entries['PAUSE.BIN'],) if sys.argv[5] == '1' else ())
               + ((entries['LEVEL.BIN'],) if sys.argv[6] else ())
               + ((entries['LOAD.BIN'],) if sys.argv[7] else ())
               + ((entries['SPACE.BIN'],) if sys.argv[9] else ())
               + ((entries['FLIGHT.BIN'],) if sys.argv[10] else ())
               + ((entries['OVL.BIN'],) if sys.argv[8] == '1' else ()))))
PY
}

unset LBAS
PASS=1; mkexe; mkiso; L=$(lbas)
export LBAS=$L
PASS=2; mkexe; mkiso; L2=$(lbas)
[ "$L" = "$L2" ] || fail "disc sector locations moved between passes: $L -> $L2"
python3 - "$WORK/logs/isoinfo-1.log" "$WORK/logs/isoinfo-2.log" <<'PY' || fail "disc files moved between passes (the maps' blocks count on pass 1's sectors)"
import re, sys
files = [sorted(re.findall(r'(\d+)\s+\S+\s+\d+\s+\d+\s+\[\s*(\d+)\s+\d+\]\s+(\S+)', open(p).read())) for p in sys.argv[1:3]]
sys.exit(0 if files[0] == files[1] and files[0] else 1)
PY

# Publish only after every command and the two-pass sector check succeeded.
# Retain the earlier build directory under a unique backup for diagnostics.
if [ -e "../out/$BLD" ]; then
    BACKUP=$(mktemp -d "../out/.${BLD}.previous.XXXXXX")
    rmdir "$BACKUP"
    mv "../out/$BLD" "$BACKUP"
fi
mv "$WORK" "../out/$BLD"
WORK="../out/$BLD"
mv "$WORK/$NAME.exe" "../out/$NAME.exe"
mv "$WORK/$NAME.iso" "../out/$NAME.iso"
echo "Built ../out/$NAME.exe and ../out/$NAME.iso; disc LBAs: $L"
