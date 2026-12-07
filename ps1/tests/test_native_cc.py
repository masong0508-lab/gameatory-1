"""ps1/merged/natbuild.py cross_cc(): the C calling convention wherever a native call crosses to or from guest code or between code
sets (ROM-free).

The text checks run anywhere; the codegen check needs clang 19 with the MIPS target (the build's own toolchain) and is skipped without it."""
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

MERGED = Path(__file__).resolve().parents[1] / 'merged'
sys.path.insert(0, str(MERGED))
spec = importlib.util.spec_from_file_location('ps1_natbuild', MERGED / 'natbuild.py')
nb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nb)

# guest_ring: a guest function (only declared here) with five argument words, as mission.c's crossed() was;
# set2_put: an internal function of set 2 called from resident code; set2_inner: one only set 2 calls;
# helper: internal and resident; entry: not internal (the guest calls it)
MODULE = '''target datalayout = "e-m:m-p:32:32-i8:8:32-i16:16:32-i64:64-n32-S64"
target triple = "mipsel-unknown-none-elf"

declare hidden fastcc i32 @guest_ring(ptr noundef, i32 inreg, i32 inreg, i32 inreg, ptr noundef)

define internal fastcc void @set2_put(ptr noundef %p, i32 inreg %a, i32 inreg %b, i32 %c, i32 inreg %d, i32 inreg %e) section ".ov2.text.set2_put" {
  store i32 %e, ptr %p
  ret void
}

define internal fastcc void @set2_inner(ptr noundef %p, i32 %a, i32 %b, i32 %c, i32 %d) section ".ov2.text.set2_inner" {
  store i32 %d, ptr %p
  ret void
}

define hidden void @set2_main(ptr noundef %p) section ".ov2.text.set2_main" {
  call fastcc void @set2_inner(ptr %p, i32 1, i32 2, i32 3, i32 4)
  ret void
}

define internal fastcc i32 @helper(i32 %a, i32 %b, i32 %c, i32 %d, i32 %e) {
  %s = add i32 %a, %e
  ret i32 %s
}

define hidden fastcc i32 @entry(ptr noundef %p, i32 %a, i32 %b, i32 %c, ptr noundef %side) {
  %r = tail call fastcc range(i32 -1, 2) i32 @guest_ring(ptr %p, i32 inreg %a, i32 inreg %b, i32 inreg %c, ptr %side)
  call fastcc void @set2_put(ptr %p, i32 inreg 1, i32 inreg 2, i32 3, i32 inreg 4, i32 inreg 5)
  %h = call fastcc i32 @helper(i32 %r, i32 1, i32 2, i32 3, i32 4)
  ret i32 %h
}
'''

CF = ['--target=mipsel-none-elf', '-march=mips1', '-mno-abicalls', '-mfp32', '-msoft-float', '-fno-pic', '-ffreestanding', '-fno-builtin',
      '-G0', '-mno-gpopt', '-fomit-frame-pointer', '-Wno-everything']


def has_mips_clang():
    """clang with the MIPS target that reads the module's IR (a call's range() attribute is LLVM 19's: clang 18 refuses it; the
    build puts /usr/lib/llvm-19/bin first in PATH)."""
    if not shutil.which('clang'):
        return False
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / 't.ll'
        src.write_text(MODULE.split('\ndeclare')[0] + '\ndeclare i32 @g()\n'
                       'define i32 @f() {\n  %r = call range(i32 -1, 2) i32 @g()\n  ret i32 %r\n}\n')
        return subprocess.run(['clang'] + CF + ['-c', str(src), '-o', str(Path(d) / 't.o')], capture_output=True).returncode == 0


class CrossCCTests(unittest.TestCase):
    def test_crossing_functions_get_the_c_convention(self):
        out, names = nb.cross_cc(MODULE)
        self.assertEqual(names, {'guest_ring', 'set2_put', 'entry'})
        self.assertIn('declare hidden i32 @guest_ring(', out)
        self.assertIn('tail call range(i32 -1, 2) i32 @guest_ring(', out)
        self.assertIn('define internal void @set2_put(', out)
        self.assertIn('  call void @set2_put(', out)
        self.assertIn('define hidden i32 @entry(', out)

    def test_the_rest_keeps_fastcc(self):
        out, _ = nb.cross_cc(MODULE)
        self.assertIn('define internal fastcc void @set2_inner(', out)     # only its own set calls it
        self.assertIn('call fastcc void @set2_inner(', out)
        self.assertIn('define internal fastcc i32 @helper(', out)          # resident, internal
        self.assertIn('call fastcc i32 @helper(', out)

    def test_nothing_to_do(self):
        plain = 'define hidden void @f() {\n  ret void\n}\n'
        self.assertEqual(nb.cross_cc(plain), (plain, set()))

    @unittest.skipUnless(has_mips_clang(), 'needs clang 19 with the MIPS target (PATH=/usr/lib/llvm-19/bin:$PATH)')
    def test_fifth_word_goes_on_the_stack(self):
        """O32: the fifth argument word of a call to a guest function is stored at 16($sp), where sf_gstub reads it (fastcc: in $8)."""
        out, _ = nb.cross_cc(MODULE)
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / 'm.ll'
            asm = Path(d) / 'm.s'
            for text, want_stack in ((MODULE, False), (out, True)):
                src.write_text(text)
                subprocess.run(['clang'] + CF + ['-Os', '-Xclang', '-disable-llvm-optzns', '-S', str(src), '-o', str(asm)], check=True,
                               capture_output=True)
                head, tail = asm.read_text().split('entry:', 1)[1].split('jal', 1)
                body = head + 'jal' + '\n'.join(tail.split('\n')[:2])        # up to the call and its delay slot
                self.assertEqual('16($sp)' in body, want_stack, body)


# Round 4: per-file -Os rewrites a static function that only direct calls in its file reach.  merge.c's entity_put(e, V3 p, heading,
# V3 vel) came out as (e, p.x, p.z, heading, vel.x, vel.z): the y words are dead in its body.  Its __ov stub then handed those six
# words to the interpreted GBA copy, which reads eight (Payback's man followed the Arwing with his z taken from the heading).
PUT_C = '''typedef struct { int x, y, z; } V3;
static __attribute__((noinline)) void put(int *e, V3 p, int heading, V3 vel)
{
    e[0] = p.x, e[1] = p.z, e[2] = heading, e[3] = vel.x, e[4] = vel.z;
}
void tick(int *e, const V3 *at, const V3 *v, int h)
{
    put(e, *at, h, *v);
}
'''

OPTIMISED = '''define internal fastcc void @entity_put(ptr nocapture noundef %arg, i32 inreg %arg1, i32 inreg %arg2, i32 noundef signext %arg3, i32 inreg %arg4, i32 inreg %arg5) unnamed_addr #27 {
  ret void
}
define internal range(i32 0, 2) i32 @shore_find(i32 inreg %arg, i32 inreg %arg1, i32 inreg %arg2) #26 section ".ov2.text.shore_find" {
  ret i32 0
}
define internal fastcc void @pull(ptr noundef %arg) #3 section ".ov2.text.pull" {
  ret void
}
define internal fastcc void @keep(ptr noundef %a, i32 %b, i32 %c, i32 %d, i32 %e) #3 section ".ov2.text.keep" {
  call fastcc void @pull(ptr %a)
  ret void
}
define internal void @dropped_result(i32 %a) #3 {
  ret void
}
define hidden void @sf_draw(ptr %p) #3 {
  %r = call i32 @shore_find(i32 inreg 1, i32 inreg 2, i32 inreg 3)
  call fastcc void @entity_put(ptr %p, i32 inreg 1, i32 inreg 2, i32 signext 3, i32 inreg 4, i32 inreg 5)
  ret void
}
'''

C_PROTOS = {
    'entity_put': {('void', ('ptr', 'i32/inreg', 'i32/inreg', 'i32/inreg', 'i32', 'i32/inreg', 'i32/inreg', 'i32/inreg'))},
    'shore_find': {('i32', ('i32/inreg', 'i32/inreg', 'i32/inreg'))},
    'pull': {('void', ('ptr',))},
    'keep': {('void', ('ptr', 'i32', 'i32', 'i32', 'i32'))},
    'dropped_result': {('i32', ('i32',))},
}


class GuestAbiTests(unittest.TestCase):
    def test_ir_abis_reads_convention_result_and_words(self):
        abis = nb.ir_abis(OPTIMISED)
        self.assertEqual(abis['entity_put'], (True, 'void', ('ptr', 'i32/inreg', 'i32/inreg', 'i32', 'i32/inreg', 'i32/inreg')))
        self.assertEqual(abis['shore_find'], (False, 'i32', ('i32/inreg', 'i32/inreg', 'i32/inreg')))
        self.assertEqual(abis['sf_draw'], (False, 'void', ('ptr',)))

    def test_guest_abi(self):
        final = nb.ir_abis(OPTIMISED)
        self.assertFalse(nb.guest_abi(final, C_PROTOS, 'entity_put', False))      # two words dropped
        self.assertTrue(nb.guest_abi(final, C_PROTOS, 'shore_find', True))         # its C list, the C convention
        self.assertTrue(nb.guest_abi(final, C_PROTOS, 'pull', False))              # fastcc with one word: the O32 registers
        self.assertFalse(nb.guest_abi(final, C_PROTOS, 'pull', True))              # ... but a crossing call needs the C convention
        self.assertFalse(nb.guest_abi(final, C_PROTOS, 'keep', False))             # fastcc's fifth word is in $8, not on the stack
        self.assertFalse(nb.guest_abi(final, C_PROTOS, 'dropped_result', False))   # the guest reads r0
        self.assertTrue(nb.guest_abi(final, C_PROTOS, 'sf_draw', True))            # no C prototype known (generated code)

    def test_set_outside(self):
        sets = {2: ('shore_find', 'pull', 'keep')}
        self.assertEqual(nb.set_outside(OPTIMISED, sets), {'shore_find'})           # pull: only keep (its own set) calls it
        # '*': every function bar the resident ones and those with a section of their own (ov_mark), so entity_put is in the set
        self.assertEqual(nb.set_outside(OPTIMISED, {2: '*'}, resident=('sf_draw',)), {'entity_put'})

    def test_add_used(self):
        once = nb.add_used('define void @f() {\n  ret void\n}\n', {'f'})
        self.assertIn('@llvm.used = appending global [1 x ptr] [ptr @f], section "llvm.metadata"', once)
        twice = nb.add_used(once, {'f', 'g'})
        self.assertIn('@llvm.used = appending global [2 x ptr] [ptr @f, ptr @g], section "llvm.metadata"', twice)
        self.assertEqual(nb.add_used(twice, {'g'}), twice)

    @unittest.skipUnless(has_mips_clang(), 'needs clang 19 with the MIPS target (PATH=/usr/lib/llvm-19/bin:$PATH)')
    def test_two_phase_compile_keeps_the_c_list(self):
        """clang -Os drops put's dead words; the build's two steps (IR before any pass, @llvm.used, opt -Os) keep them, and without
        additions the two steps give clang -Os's code."""
        with tempfile.TemporaryDirectory() as d:
            src, one, raw, two = (Path(d) / n for n in ('t.c', 'one.ll', 'raw.ll', 'two.ll'))
            src.write_text(PUT_C)
            subprocess.run(['clang'] + CF + ['-Os', '-S', '-emit-llvm', str(src), '-o', str(one)], check=True, capture_output=True)
            subprocess.run(['clang'] + CF + ['-Os', '-Xclang', '-disable-llvm-passes', '-S', '-emit-llvm', str(src), '-o', str(raw)],
                           check=True, capture_output=True)
            protos = {n: {(r, s)} for n, (_, r, s) in nb.ir_abis(raw.read_text()).items()}
            self.assertEqual(len(next(iter(protos['put']))[1]), 8)
            self.assertFalse(nb.guest_abi(nb.ir_abis(one.read_text()), protos, 'put', False))
            subprocess.run(['opt', '-Os', '-S', str(raw), '-o', str(two)], check=True, capture_output=True)
            self.assertEqual(nb.ir_abis(two.read_text())['put'], nb.ir_abis(one.read_text())['put'])
            raw.write_text(nb.add_used(raw.read_text(), {'put'}))
            subprocess.run(['opt', '-Os', '-S', str(raw), '-o', str(two)], check=True, capture_output=True)
            self.assertTrue(nb.guest_abi(nb.ir_abis(two.read_text()), protos, 'put', True))


if __name__ == '__main__':
    unittest.main()
