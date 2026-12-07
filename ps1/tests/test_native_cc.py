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


if __name__ == '__main__':
    unittest.main()
