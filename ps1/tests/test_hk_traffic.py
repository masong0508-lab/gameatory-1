"""hk_traffic (stage19/ps1rt/rt.c) is the MIPS twin of Stunt Fox's sf_hook_traffic (stuntfox/src/keyhook.s): Payback's cap on the
people and traffic it adds, moved by Game Settings' traffic (traffic_add[0]) and 0 while traffic_add[1] is set (merge.c: the player is
in space).  The twin works on the live guest registers (r0..r3 = $16..$19) and must leave the guest exactly as the Thumb code does.

The asm is cut out of rt.c by text, built as the PS1 build builds it (clang for MIPS I, linked at 0x80010000) for host addresses of
traffic_add whose low half makes natbuild.py's signed 16-bit offset 32767, -32768 and others (the byte after it must still be read
right), and run under Unicorn against a model of keyhook.s for random registers and memory.  Synthetic data only."""
import random
import re
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

PS1 = Path(__file__).resolve().parents[1]
RT = PS1 / 'stage19' / 'ps1rt' / 'rt.c'
KEYHOOK = PS1.parent / 'stuntfox' / 'src' / 'keyhook.s'
M = 0xffffffff
EW = 0x801b0000                      # rt.c's EW: guest EWRAM in PS1 RAM


def cut():
    s = RT.read_text()
    m = re.search(r'__asm__\(\s*(".pushsection[^;]*?hk_traffic:.*?\.popsection\\n")\);', s, re.S)
    assert m, 'rt.c: the hk_traffic asm block was not found'
    return m.group(1)


def natbuild_hilo(h):
    """as ps1/merged/natbuild.py writes sfnat_hooks.h"""
    hi = (h + 0x8000) >> 16
    return hi, h - (hi << 16)


def tools():
    try:
        import unicorn  # noqa: F401
    except ImportError:
        return None
    need = ('clang', 'ld.lld', 'llvm-objcopy')
    return None if any(shutil.which(t) is None for t in need) else True


def build(h, d):
    hi, lo = natbuild_hilo(h)
    src = ('#define SF_HK_TRAFFIC_ADD_HI 0x%04x\n#define SF_HK_TRAFFIC_ADD_LO %d\n#define HK_S2(x) #x\n#define HK_X2(x) HK_S2(x)\n'
           '__asm__(%s);\n' % (hi, lo, cut()))
    (d / 'h.c').write_text(src)
    f = '--target=mipsel-none-elf -march=mips1 -mno-abicalls -fno-pic -O2 -ffreestanding -G0 -mno-gpopt'.split()
    subprocess.run(['clang'] + f + ['-c', '-o', str(d / 'h.o'), str(d / 'h.c')], check=True, capture_output=True)
    subprocess.run(['ld.lld', '-Ttext=0x80010000', '-e', 'hk_traffic', '-o', str(d / 'h.elf'), str(d / 'h.o')], check=True)
    subprocess.run(['llvm-objcopy', '-O', 'binary', '--only-section=.text', str(d / 'h.elf'), str(d / 'h.bin')], check=True)
    return (d / 'h.bin').read_bytes(), lo


def model(r, w, t0, t1):
    """keyhook.s sf_hook_traffic on r0..r3: returns r0..r3 after it"""
    r0, r1, r2, r3 = r
    r3 = (w + 8) & M
    if r3 >= 0x80000000 or r3 <= 20:     # ble (signed)
        pass
    else:
        r3 = 20
    r1 = t0
    if r1 > 20:                          # bls (unsigned)
        r1 = 8
    r3 = (r3 + r1 - 8) & M
    r1 = t1
    if r1 != 0:
        r3 = 0
    return r0, r1, r2, r3


@unittest.skipUnless(tools(), 'needs clang, ld.lld, llvm-objcopy and unicorn')
class HkTrafficTest(unittest.TestCase):
    def test_keyhook_has_the_hold(self):
        s = KEYHOOK.read_text()
        body = s[s.index('sf_hook_traffic:'):]
        body = body[:body.index('.pool')]
        self.assertIn('ldrb r1, [r1, #1]', body, 'keyhook.s changed: update hk_traffic and this model')
        self.assertIn('movs r3, #0', body)

    def test_twin_matches_keyhook(self):
        from unicorn import Uc, UC_ARCH_MIPS, UC_MODE_MIPS32, UC_MODE_LITTLE_ENDIAN
        from unicorn import mips_const as C
        regs = [getattr(C, 'UC_MIPS_REG_%d' % k) for k in range(32)]
        rnd = random.Random(1234)
        # traffic_add's host address: low halves at the edges of the signed offset, and ordinary ones
        for h in (EW + 0x7fff, EW + 0x8000, EW + 0xffff, EW + 0x10000, EW + 0x1e0c3, EW + 0x2fff7):
            with tempfile.TemporaryDirectory(prefix='hk_traffic') as d:
                code, lo = build(h, Path(d))
            u = Uc(UC_ARCH_MIPS, UC_MODE_MIPS32 | UC_MODE_LITTLE_ENDIAN)
            u.mem_map(0, 0x200000)          # KSEG0 0x80000000.. is physical 0.. under Unicorn, as on the PS1
            u.mem_write(0x10000, code)
            stop = 0x80001000
            for case in range(400):
                w = rnd.choice([rnd.getrandbits(32), rnd.randint(-40, 40) & M, 0x7ffffff8, 0xfffffff0])
                t0 = rnd.choice([rnd.randint(0, 255), 8, 20, 21, 0])
                t1 = rnd.choice([0, 0, 1, rnd.randint(0, 255)])
                u.mem_write((EW + 0x1dfc) & 0x1fffffff, struct.pack('<I', w))
                u.mem_write((h - 1) & 0x1fffffff, bytes([0xa5, t0, t1, 0x5a]))
                before = [0] + [rnd.getrandbits(32) for _ in range(31)]
                before[31] = stop
                for k in range(1, 32):
                    u.reg_write(regs[k], before[k])
                u.emu_start(0x80010000, stop, count=200)
                after = [u.reg_read(regs[k]) for k in range(32)]
                want = model(before[16:20], w, t0, t1)
                why = 'h=%#x (LO %d) w=%#x traffic_add=%d,%d' % (h, lo, w, t0, t1)
                self.assertEqual(tuple(after[16:20]), want, why)
                for k in range(3, 32):
                    if not 16 <= k <= 19:
                        self.assertEqual(after[k], before[k], 'register $%d changed: %s' % (k, why))


if __name__ == '__main__':
    unittest.main()
