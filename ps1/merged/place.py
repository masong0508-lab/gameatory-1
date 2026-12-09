#!/usr/bin/env python3
"""Milestone B stage B2 (PS1): where native Stunt Fox goes in RAM (README.md: "B2 layout").

usage: place.py NATDIR COLD_HOST OUT.ld OUT.h
  NATDIR     natbuild.py's output (sfnat_sections.txt: input sections of sfnat.o and their sizes)
  COLD_HOST  first byte of the cold-group arena (0x80030000 + the translated blob's size)
With sf3 and the PS1 ragdoll solver off (B2: Stunt Fox draws its own picture and runs its own ragdolls), their RAM holds native Stunt Fox:
  R3  the renderer region 0x80199000..0x801b0000 after the PPU code that lives there (-DPP_INSF): code only (no data: a guest read of a
      host address there would be folded into VRAM by rt.c vram_over)
  R2  the ragdoll region R2_LO..0x8017a000 (after the page cache), before the runtime's page-frame table (.dl.bss.pg_fr): code only
  R1  from SF_NAT_LO up to 0x80119000: the rest of the code, all read-only data, the entry table, the initial image of .data; it covers
      the renderer's world window and buffers (unused without sf3) and the top cold groups: SF_NAT_LO is a cold-group boundary and
      rt.c cold_find interprets every group that reaches it (never loads it over native code)
  stack 0x80119000..0x8011c000 (12 KiB): the native stack (sfglue.h; the GBA ran Stunt Fox on Payback's IWRAM stack)
  data  Stunt Fox's variables on the host images of merge.ld's regions: keep 0x0203d000 (canary, .data, .bss), radio 0x0203ffec, scr
        0x02017fc4 (.scratch), scr2 0x020075a8 (.scratch2): the guest memory picture stays the one stuntfox/memmap.txt proved safe.
Writes the linker script (ps1rt/ps1.ld with those regions) and sfnat_place.h (SF_NAT_LO, the native stack)."""
import re
import sys
import json
import os
from b3_profile import align_up, pack_text, layout_bound
from b3_ext import plan as ext_plan, generate as ext_generate, stock_pages

EW = 0x801b0000
def host(g): return EW + g - 0x02000000


def main():
    natdir, cold_host, out_ld, out_h = sys.argv[1], int(sys.argv[2], 0), sys.argv[3], sys.argv[4]
    cache_sizes = dict(r1=0, r3=0, rt=0)
    if os.environ.get('B3CACHE_DIR'):
        from b3_cache_pack import load_meta
        cache_sizes = load_meta(os.environ['B3CACHE_DIR'])['region_bytes']
    scalar_sets = int(os.environ.get('SFNAT_SCALAR_SETS', '0'))
    if scalar_sets < 0 or scalar_sets > 512 or scalar_sets & (scalar_sets - 1):
        raise ValueError('SFNAT_SCALAR_SETS must be 0 or a power of two through 512')
    secs = []
    for line in open(natdir + '/sfnat_sections.txt'):
        n, t, size, al = line.split()
        secs.append((n, t, int(size), max(1, int(al))))
    ro = [s for s in secs if s[0].startswith(('.rodata', '.lit'))]
    # R2 starts where the ROM page cache ends (the physical-iso step: the cold table and the 61 resident pages from 0x8011c000, then
    # 8 slots of 4 KiB): 0x80165000 when this was written, 0x80164000 on test discs 10 to 13, whose cold tables are smaller.  Counted
    # from 0x80165000, the last 4 KiB of R2 stayed empty while R1 pushed native code a cold group lower (test disc 13: 2,146 bytes too
    # many, one more 16 KiB of Payback's translated code interpreted).  A bigger cold table moves the cache and R2 up again: the
    # linker script below then fails the build (R2 past 0x8017a000, or the cache past R2's start), and R2_LO=0x80165000 builds it.
    r2_lo = int(os.environ.get('R2_LO', '0x80164000'), 0)
    if r2_lo & 0xfff or not 0x80160000 <= r2_lo <= 0x80166000:
        raise ValueError('R2_LO must be a 4 KiB boundary just after the page cache (0x80164000 or 0x80165000)')
    caps = {'R3': 0x801b0000 - 0x80199000 - 0x2400 - 0x1800, 'R2': 0x8017a000 - r2_lo - 0x1000 - 0x40}
    if cache_sizes['r3'] or scalar_sets:
        caps['R3'] -= cache_sizes['r3'] + scalar_sets * 16 + 16
    where, used = pack_text(secs, caps)
    # SFNAT_OV (natbuild.py OVERLAYS): the sets of native code that take turns in one slot at the bottom of R1, as big as the bigger set
    # and whole sectors long (sfglue.h sf_ov_check reads a set from the disc straight into it)
    ovs = {}
    for s in secs:
        m = re.match(r'\.ov(\d+)\.text\.', s[0])
        if m:
            ovs.setdefault(int(m.group(1)), []).append(s)
    slot = (max(layout_bound(v) for v in ovs.values()) + 2047) & ~2047 if ovs else 0
    if ovs and sorted(ovs) != list(range(1, len(ovs) + 1)):
        raise ValueError('the sets must be numbered 1..n: %s' % sorted(ovs))
    r1 = layout_bound([s for s in secs if s[0] in set(where['R1'])]) + layout_bound(ro) + slot
    if cache_sizes['r1'] or scalar_sets:
        r1 += cache_sizes['r1'] + scalar_sets * 4 + 16
    g = open(natdir + '/sfnat_gen.c').read()            # the entry table (8 bytes an entry), the guest stubs (12 bytes each) and sf_gstub
    # Include the IWRAM dispatch table as well as the normal entries, the
    # sentinel, generated stubs and a conservative code/alignment margin.
    nent = int(re.search(r'sfnat_nent = (\d+)', g).group(1))
    niw = int(re.search(r'sfnat_niw = (\d+)', g).group(1))
    r1 += 8 * (nent + niw + 1) + 12 * g.count('  j sf_gstub') + 24 * g.count('__ov:') + 256 + 0x200
    # Stock speed: runtime code that has no room in the runtime's own region (rt.c RTSPILL) lies behind the native code (4,992 bytes in
    # round 4, 8,232 with the sky by the GPU of test disc 7, 8,372 since test disc 10; the linker script below fails the build if it
    # outgrows this).  Test disc 12: 0x2180, not 0x2400: the 844 bytes nothing used were counted against R1, and with the city's two
    # looks they pushed native code a cold group lower (one more 16 KiB of Payback's translated code interpreted) though it fitted.
    # Test disc 17: 0x2600 (8,512 bytes used on test disc 16, 9,648 with the blocks of each map and the loop mode of a missed page's
    # frame): R1 ended 15,639 bytes above the start of its cold group on test disc 16, so native code stays where it was.
    # Test disc 18: 0x2700 (loop mode waits for many misses a second: 9,648 bytes outgrew 0x2600), 14 KiB of that room still free.
    rt_spill = int(os.environ.get('RT_SPILL', '0x2700'), 0)
    if rt_spill < 0 or rt_spill & 15:
        raise ValueError('RT_SPILL must be a multiple of 16')
    r1 += rt_spill
    stack_lo, top = 0x80119000, 0x8011c000
    lo = stack_lo - r1
    k = (lo - cold_host) // 16384          # the cold group that holds lo: native code starts at its start
    nat_lo = cold_host + k * 16384
    assert nat_lo > 0x800a8100, 'native Stunt Fox would reach the boot image (%x)' % nat_lo
    def lst(r):
        return ' '.join('*sfnat.o(%s)' % n for n in where[r]) or ''
    # pinned variables (pin.py): one output section each, at the host image of the GBA address; .data's carry their place in the image
    gsz = {}
    for line in open(natdir + '/gba_ram.txt'):
        f, n, ad, sz, k = line.split()
        gsz[int(ad, 16)] = max(gsz.get(int(ad, 16), 0), int(sz))
    pins, unp = [], []
    for n, t, size, al in secs:
        m = re.match(r'\.(data|bss)\.sfv\.([0-9a-f]{8})$', n)
        if m:
            ad = int(m.group(2), 16)
            assert size <= gsz.get(ad, 0), 'native %s (%d B) is bigger than its GBA twin (%d B)' % (n, size, gsz.get(ad, 0))
            pins.append((ad, m.group(1), n))
        elif n.startswith(('.data', '.bss', '.sdata', '.sbss', '.scratch', '.radio')) and n not in ('.data', '.bss', '.sdata', '.sbss'):
            unp.append(n)
    pins.sort()
    # Do not assume a prior cartridge's .data size after gameplay changes.
    # The private ELF is authoritative, but must stay in merge.ld's keep.
    D0, data_size = (int(x, 16) for x in open(natdir + '/gba_data.txt').read().split())
    D1 = D0 + data_size
    assert D0 == 0x0203d004 and D0 < D1 <= 0x0203ff90 and not (D1 & 3), 'GBA .data outside keep'
    B1 = 0x0203ff90
    pl = []
    for ad, k, n in pins:
        nm = '.sfv_%08x' % ad
        if k == 'data':
            assert D0 <= ad < D1, n
            pl.append(' %s 0x%08x : AT(sfn___data_lma + 0x%x) { *sfnat.o(%s) }' % (nm, host(ad), ad - D0, n))
        else:
            pl.append(' %s 0x%08x (NOLOAD) : { *sfnat.o(%s) }' % (nm, host(ad), n))
    # the bytes of the .data image that no native variable covers belong to the files interpreted from the ROM (settings.c, spacegame.c,
    # campaign.c ...): their GBA initial values, so that merge.c start() (copy32 from __data_lma) gives them the values the GBA gives them
    dv = open(natdir + '/gba_data.txt').read().split()
    assert (int(dv[0], 16), int(dv[1], 16)) == (D0, D1 - D0), 'the GBA build has another .data (%s): place.py D0/D1' % dv
    img = open(natdir + '/gba_data.bin', 'rb').read()
    assert len(img) == D1 - D0
    cov = bytearray(D1 - D0)
    ssz = {n: size for n, t, size, al in secs}
    for ad, k, n in pins:
        if k == 'data':
            for i in range(ad - D0, ad - D0 + ssz[n]):
                cov[i] = 1
    i, ngap, nfill = 0, 0, 0
    while i < D1 - D0:
        if cov[i]:
            i += 1
            continue
        j = i
        while j < D1 - D0 and not cov[j]:
            j += 1
        if any(img[i:j]):
            pl.append(' .sfdg_%08x 0x%08x : AT(sfn___data_lma + 0x%x) { %s }' % (D0 + i, host(D0 + i), i, ' '.join('BYTE(0x%02x)' % c for c in img[i:j])))
            ngap += 1
            nfill += j - i
        i = j
    pinned = '\n'.join(pl)
    gl = []
    for line in open(natdir + '/gba_linker.txt'):
        n, v = line.split()
        v = int(v, 16)
        if n.startswith('__hot') and not n.endswith('_save') or n == '__data_lma':
            continue                    # (IWRAM code regions: empty, below; the .data image: native)
        gl.append('sfn_%s = 0x%08x;' % (n, host(v) if v >> 24 == 2 else v))
    gl = ' '.join(gl)
    unpinned = ' '.join('*sfnat.o(%s)' % n for n in unp)
    r1 += layout_bound([s for s in secs if s[0] in set(unp) or
                      s[0] in ('.data', '.sdata', '.bss', '.sbss')]) + (D1 - D0) + 32
    lo = stack_lo - r1
    k = (lo - cold_host) // 16384
    nat_lo = cold_host + k * 16384
    assert nat_lo > 0x800a8100, 'native Stunt Fox would reach the boot image (%x: %d bytes too many)' % (nat_lo, 0x800ab430 - lo)
    setting = os.environ.get('SFNAT_EXT_PAGES', '0')
    ext_n = stock_pages(nat_lo, cold_host) if setting == 'auto' else int(setting)
    ext_lo = ext_plan(nat_lo, cold_host, ext_n)
    ext_seed_n = ext_generate(natdir, ext_n, os.environ.get('B3EXT_SEEDS'), os.environ.get('B3EXT_ROM'))
    ld = r"""/* generated by ps1/merged/place.py (Milestone B stage B2, -DMERGED_NATIVE): ps1rt/ps1.ld with native Stunt Fox in the RAM of sf3 and doll.c */
ENTRY(_start)
SECTIONS{ . = 0x80010000;
 .text : { *(.text.start) *(EXCLUDE_FILE(*sfnat.o *sfnat_gen.o) .text*) *(.iwblock.text) *(EXCLUDE_FILE(*sfnat.o *sfnat_gen.o) .rodata*) *(EXCLUDE_FILE(*sfnat.o *sfnat_gen.o) .data*) *(EXCLUDE_FILE(*sfnat.o *sfnat_gen.o) .sdata*) *(.sfncache.rt) }
 . = ALIGN(4); __bss_start = .; .bss : { *(EXCLUDE_FILE(*sfnat.o *sfnat_gen.o) .bss*) *(EXCLUDE_FILE(*sfnat.o *sfnat_gen.o) .sbss*) *(EXCLUDE_FILE(*sfnat.o *sfnat_gen.o) COMMON) } __bss_end = .;
 ASSERT(. < 0x80028000, "C runtime overlaps the helper table at 0x80028000")
 . = 0x80028040; __rtcold_start = .; .rtcold : { *(.rtcold.text*) *(.rtcold.rodata*) *(.rtcold.data*) } __rtcold_end = .;
 ASSERT(__rtcold_start >= 0x80028010, "cold runtime code overlaps the helper table")
 ASSERT(__rtcold_end <= 0x8002a000, "cold runtime code overlaps the ROM page-table area at 0x8002a000")
 . = 0x80030000; .blob : { *(.blob) }
 . = ALIGN(16); .bootimg : { *(.bootimg) }
 ASSERT(. <= SF_NAT_LO, "translated blob or boot image overlaps native Stunt Fox")
 . = SF_NAT_LO;%(overlay)s .sfn1 :%(sfn1_at)s { *sfnat_gen.o(.text* .rodata* .data* .sdata*) *sfnat.o(.rodata* .lit*) . = ALIGN(16); *sfnat.o(.data .sdata .bss .sbss) %(unpinned)s . = ALIGN(16); __sfn1_text = .; %(R1)s *(.sfncache.r1) }
 . = ALIGN(16); __rtspill_start = .; .rtspill : { *(.rt.spill*) } __rtspill_end = .;
 ASSERT(__rtspill_end - __rtspill_start <= %(rt_spill)s, "runtime code behind native Stunt Fox outgrew RT_SPILL (merged/place.py)")
 . = ALIGN(16); sfn___data_lma = .;
 . += %(data_size)s;
 ASSERT(. <= 0x80119000, "native Stunt Fox overlaps its stack")
 . = 0x8011c000; .coldtab : { *(.coldtab) }
 . = ALIGN(16); .rompack : { *(.rompack) }
 ASSERT(. <= __ps1_pcache_start, "resident ROM pages overlap the page cache")
 . = DEFINED(__doll_addr) ? __doll_addr : 0x80163000; __doll_start = .; .doll : { %(R2)s }
 . = ALIGN(16); __dlbss_start = .; .dlbss : { *(.dl.bss*) *(.dl.sbss*) } __dlbss_end = .;
 . = ALIGN(16); .got : { *(.got*) } __native_got_end = .;
 ASSERT(__ps1_pcache_end <= __doll_start, "ROM page cache overlaps native Stunt Fox (R2)")
 ASSERT(. <= 0x8017a000, "native Stunt Fox (R2) overlaps PPU scratch (the page cache ends later than merged/place.py R2_LO)")
 . = 0x8017a000; .ppuscratch (NOLOAD) : {
   __ppu_start = .; . += 0x1000;
   __veneer_scratch = .; . += 0x1000;
 }
 ASSERT(. == 0x8017c000, "PPU scratch overlaps the draw ring")
 . = 0x80199000; .sf : { *(.sf.text*) *(.sf.rodata*) *(.sf.data*) *(.sf.sdata*) *(.sfro) %(R3)s *(.sfncache.r3) }
 . = ALIGN(16); __sfbss_start = .; .sfbss (NOLOAD) : { *(.sf.bss*) *(.sf.sbss*) } __sfbss_end = .;
 ASSERT(. < 0x801b0000, "native Stunt Fox (R3) overlaps guest EWRAM")
 /* Stunt Fox's variables at the host images of their GBA addresses (pin.py; NOLOAD but .data: the boot image writes EWRAM, merge.c start()
    copies .data from __data_lma as on the GBA) */
%(pinned)s
 %(gl)s
 /* merge.ld's IWRAM code regions: empty on the PS1 (native code needs no IWRAM), so hot_install / hot_restore copy nothing */
 %(hot)s
 /DISCARD/ : { *(.MIPS.abiflags) *(.reginfo) *(.gnu.attributes) *(.pdr) *(.comment) *(.mdebug*) }
}
""" % {'R1': lst('R1'), 'R2': lst('R2'), 'R3': lst('R3'), 'rt_spill': hex(rt_spill), 'keep': hex(host(0x0203d000)), 'keep4': hex(host(0x0203d004)),
       'keep_end': hex(host(0x0203d000 + 0x2f90)), 'radio': hex(host(0x0203ffec)), 'radio_end': hex(host(0x0203ffec + 0x14)),
       'scr': hex(host(0x02017fc4)), 'scr_end': hex(host(0x02017fc4 + 0x1440)), 'scr2': hex(host(0x020075a8)),
       'scr2_end': hex(host(0x020075a8 + 0x3e4)), 'poola': hex(host(0x02004374)), 'poola_end': hex(host(0x02004374 + 0x28bc)),
       'pinned': pinned, 'gl': gl, 'unpinned': unpinned, 'data_size': hex(D1 - D0), 'data_end': hex(host(D1)), 'bss_end': hex(host(B1)),
       # (the sets: one VMA, the slot; their load addresses lie outside RAM: build.sh writes them to OVL.BIN, not into the EXE.  .sfn1
       # takes its load address back, and every section after it with it)
       'overlay': ('\n OVERLAY SF_NAT_LO : AT(0x9f000000) { %s }\n %s\n . = SF_NAT_LO + 0x%x;' % (
           ' '.join('.ov%d { *sfnat.o(.ov%d.*) }' % (k, k) for k in sorted(ovs)),
           ' '.join('ASSERT(SIZEOF(.ov%d) <= 0x%x, "native set %d outgrew its slot (merged/place.py)")' % (k, slot, k) for k in sorted(ovs)),
           slot)) if ovs else '',
       'sfn1_at': ' AT(ADDR(.sfn1))' if ovs else '',
       'hot': ' '.join('sfn___hot%s_start = 0x801f30b0; sfn___hot%s_end = 0x801f30b0; sfn___hot%s_lma = 0x801f30b0;' % (k, k, k)
                       for k in ('', '2', '3', '4', '5', '6', '6b', '7', '8', '9', '10', '11'))}
    if ext_n:
        ld = ld.replace('ASSERT(. <= SF_NAT_LO, "translated blob or boot image overlaps native Stunt Fox")',
                        'ASSERT(. <= 0x%08x, "boot image overlaps expanded ROM cache")\n' % ext_lo +
                        ' . = 0x%08x; .b3_ext : { KEEP(*(.sfncache.ext)) }\n' % ext_lo +
                        ' ASSERT(SIZEOF(.b3_ext) == 0x%x, "expanded ROM cache size mismatch")' % (ext_n*4096))
    ld = ld.replace('SF_NAT_LO', hex(nat_lo))
    open(out_ld, 'w').write(ld)
    open(out_h, 'w').write('/* generated by ps1/merged/place.py */\n#define SF_NAT_LO 0x%08xu\n#define SF_NAT_STACK_LO 0x%08xu\n#define SF_NAT_STACK_TOP 0x%08xu\n'
                           % (nat_lo, stack_lo, top - 16))
    with open(out_h, 'a') as header:
        header.write('#define SF_NAT_EXT_N %du\n#define SF_NAT_EXT_LO 0x%08xu\n' % (ext_n, ext_lo))
        header.write('#define SF_NAT_SCALAR_SETS %du\n' % scalar_sets)
        if ovs:
            rows = [r.split() for r in open(natdir + '/sfnat_overlays.txt')]
            mv = rows[0]
            assert mv[0] == 'mode' and int(mv[1], 16) >> 24 == 2, 'sfnat_overlays.txt: no mode line'
            header.write('#define SF_OV_LO 0x%08xu\n#define SF_OV_SIZE 0x%xu\n#define SF_OV_N %du\n#define SF_OV_MODE_HOST 0x%08xu\n#define SF_OV_MODE_AIR %du\n'
                         % (nat_lo, slot, len(ovs), host(int(mv[1], 16)), int(mv[2])))
            for r in rows[1:]:                  # (natbuild.py OV_ROOM: in mode FLY, a set of its own while this byte is not 0)
                if r[0] == 'room':
                    assert int(r[1], 16) >> 24 == 2 and int(r[2]) in ovs, 'sfnat_overlays.txt: bad room line'
                    header.write('#define SF_OV_ROOM_HOST 0x%08xu\n#define SF_OV_ROOM_SET %du\n' % (host(int(r[1], 16)), int(r[2])))
                elif r[0] == 'space':           # (natbuild.py OV_SPACE: the byte that is not 0 while the ship is in space)
                    assert int(r[1], 16) >> 24 == 2, 'sfnat_overlays.txt: bad space line'
                    header.write('#define SF_OV_SPACE_HOST 0x%08xu\n' % host(int(r[1], 16)))
        for region in ('r1', 'r3', 'rt'):
            header.write('#define SF_NAT_CACHE_%s %du\n' % (region.upper(), cache_sizes[region]))
    print('place: .data image: %d bytes of interpreted files\' initial values in %d runs (GBA build), the rest from the native variables' % (nfill, ngap))
    print('place: R3 %d B (%d functions), R2 %d B (%d), R1 %d B from 0x%08x (cold groups from %d interpreted), stack 0x%08x..0x%08x'
          % (used['R3'], len(where['R3']), used['R2'], len(where['R2']), r1, nat_lo, k, stack_lo, top))
    if ovs:
        print('place: sets %s take turns in a slot of %d B at 0x%08x' % (', '.join('%d: %d B (%d functions)' % (k, layout_bound(v), len(v))
                                                                            for k, v in sorted(ovs.items())), slot, nat_lo))
    with open(natdir + '/b3_placement_census.json', 'w') as report:
        json.dump(dict(projected_only=True, region_capacity=caps, text_used=used,
                       R1_upper_bound_bytes=r1, R1_start=nat_lo,
                       first_interpreted_cold_group=(ext_lo-cold_host)//16384, stack_reserved_bytes=top-stack_lo,
                       expanded_cache_pages=ext_n, expanded_cache_start=ext_lo, expanded_seed_pages=ext_seed_n,
                       gba_data_bytes=D1-D0, scalar_cache_sets=scalar_sets, private_cache_bytes=cache_sizes), report, sort_keys=True, indent=2)
        report.write('\n')


if __name__ == '__main__':
    main()
