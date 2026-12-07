"""ps1/merged/pin.py: a variable pinned at its GBA address is never more aligned than that address, and neither is any access to it
(ROM-free).

The per-file optimiser raises the alignment of a definition it may place itself (s16 sf_knock[2] became align 4) and marks the
accesses through it the same; pinning lowers the definition again, so the accesses must follow, or codegen merges the halfword stores
of "sf_knock[0] = sf_knock[1] = 0" into one sw at a halfword address (an address error on the console and on Beetle).

The text checks run anywhere; the codegen check needs clang with the MIPS target (the build's own toolchain) and is skipped without it."""
import importlib.util
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

MERGED = Path(__file__).resolve().parents[1] / 'merged'
spec = importlib.util.spec_from_file_location('ps1_pin', MERGED / 'pin.py')
pin = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pin)

# sf_knock: pinned at a halfword address (the optimiser had raised it to 4); other: pinned at a word address; native_only: no GBA twin
MODULE = '''target datalayout = "e-m:m-p:32:32-i8:8:32-i16:16:32-i64:64-n32-S64"
target triple = "mipsel-unknown-none-elf"

@sf_knock = dso_local local_unnamed_addr global [2 x i16] zeroinitializer, align 4
@other = dso_local local_unnamed_addr global i32 0, align 4
@native_only = dso_local local_unnamed_addr global [2 x i16] zeroinitializer, align 4

define dso_local void @zero_both() {
  store i16 0, ptr getelementptr inbounds (i8, ptr @sf_knock, i32 2), align 2
  store i16 0, ptr @sf_knock, align 4
  ret void
}

define dso_local i32 @walk(i32 %i, i32 %n) {
entry:
  %p = getelementptr inbounds [2 x i16], ptr @sf_knock, i32 0, i32 %i
  br label %loop
loop:
  %q = phi ptr [ %p, %entry ], [ %r, %loop ]
  %k = phi i32 [ 0, %entry ], [ %k1, %loop ]
  %v = load i16, ptr %q, align 4
  %r = getelementptr inbounds i8, ptr %q, i32 4
  %k1 = add i32 %k, 1
  %d = icmp slt i32 %k1, %n
  br i1 %d, label %loop, label %out
out:
  %w = load i32, ptr @other, align 4
  %x = load i16, ptr @native_only, align 4
  call void @llvm.memset.p0.i32(ptr align 4 @sf_knock, i8 0, i32 4, i1 false)
  %s = sext i16 %v to i32
  %t = add i32 %s, %w
  ret i32 %t
}

declare void @llvm.memset.p0.i32(ptr, i8, i32, i1)
'''

SYMS = '- sf_knock 0203d636 4 bss\n- other 0203d640 4 bss\n'


def pin_text(text, syms=SYMS, clamp=True):
    with tempfile.TemporaryDirectory() as d:
        src, dst, tab, rep = (Path(d) / n for n in ('in.ll', 'out.ll', 'syms.txt', 'report.txt'))
        src.write_text(text)
        tab.write_text(syms)
        argv, keep = sys.argv, pin.clamp_accesses
        try:
            sys.argv = ['pin.py', str(src), str(dst), 'merge.c', str(tab), str(rep)]
            if not clamp:
                pin.clamp_accesses = lambda t, lowered: (t, 0)
            pin.main()
        finally:
            sys.argv, pin.clamp_accesses = argv, keep
        return dst.read_text(), rep.read_text()


CF = ['--target=mipsel-none-elf', '-march=mips1', '-mno-abicalls', '-mfp32', '-msoft-float', '-fno-pic', '-ffreestanding', '-fno-builtin',
      '-G0', '-mno-gpopt', '-fomit-frame-pointer', '-Wno-everything']


def has_mips_clang():
    if not shutil.which('clang'):
        return False
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / 't.c'
        src.write_text('int f(int a){return a;}\n')
        return subprocess.run(['clang'] + CF + ['-c', str(src), '-o', str(Path(d) / 't.o')], capture_output=True).returncode == 0


class PinAlignTests(unittest.TestCase):
    def test_definition_takes_the_gba_address_alignment(self):
        out, rep = pin_text(MODULE)
        self.assertIn('@sf_knock = dso_local global [2 x i16] zeroinitializer, section ".bss.sfv.0203d636", align 2', out)
        self.assertIn('@other = dso_local global i32 0, section ".bss.sfv.0203d640", align 4', out)
        self.assertIn('merge.c pinned 2 unpinned native_only alignment lowered 1 accesses clamped 3', rep)

    def test_accesses_follow_direct_derived_and_through_a_loop(self):
        out, _ = pin_text(MODULE)
        self.assertIn('store i16 0, ptr @sf_knock, align 2', out)
        self.assertIn('store i16 0, ptr getelementptr inbounds (i8, ptr @sf_knock, i32 2), align 2', out)    # already right
        self.assertIn('%v = load i16, ptr %q, align 2', out)               # %q: a phi of %p (a GEP of sf_knock) and %r (defined below it)
        self.assertIn('call void @llvm.memset.p0.i32(ptr align 2 @sf_knock, i8 0, i32 4, i1 false)', out)

    def test_other_accesses_keep_their_alignment(self):
        out, _ = pin_text(MODULE)
        self.assertIn('%w = load i32, ptr @other, align 4', out)            # pinned, but its address is word aligned
        self.assertIn('%x = load i16, ptr @native_only, align 4', out)      # not pinned: the linker honours its alignment

    def test_nothing_lowered_changes_nothing(self):
        self.assertEqual(pin.clamp_accesses(MODULE, {}), (MODULE, 0))

    def test_whole_module_check_in_natbuild(self):
        """natbuild.pinned_align: the same clamp on the whole-module optimiser's output, from the pinned sections themselves"""
        sys.path.insert(0, str(MERGED))
        nspec = importlib.util.spec_from_file_location('ps1_natbuild_pa', MERGED / 'natbuild.py')
        nb = importlib.util.module_from_spec(nspec)
        nspec.loader.exec_module(nb)
        pinned, _ = pin_text(MODULE, clamp=False)
        out, n = nb.pinned_align(pinned)
        self.assertEqual(n, 3)
        self.assertIn('store i16 0, ptr @sf_knock, align 2', out)
        self.assertIn('%w = load i32, ptr @other, align 4', out)
        self.assertEqual(nb.pinned_align(out), (out, 0))

    @unittest.skipUnless(has_mips_clang(), 'needs clang with the MIPS target')
    def test_no_word_store_at_a_halfword_address(self):
        """What the console saw: clang -Os gives sf_knock align 4 and one sw for both halves; pinned at 0203d636 that sw faults."""
        with tempfile.TemporaryDirectory() as d:
            c, ll, asm = Path(d) / 'k.c', Path(d) / 'k.ll', Path(d) / 'k.s'
            c.write_text('short sf_knock[2];\nvoid zero_both(void){ sf_knock[0] = sf_knock[1] = 0; }\n')
            subprocess.run(['clang'] + CF + ['-Os', '-S', '-emit-llvm', str(c), '-o', str(ll)], check=True, capture_output=True)
            raised = ll.read_text()
            self.assertRegex(raised, r'@sf_knock = .*align 4')               # the per-file optimiser's raise this test is about
            for clamp, want_sw in ((False, True), (True, False)):
                text, _ = pin_text(raised, '- sf_knock 0203d636 4 bss\n', clamp)
                ll.write_text(text)
                subprocess.run(['clang'] + CF + ['-Os', '-Xclang', '-disable-llvm-optzns', '-S', str(ll), '-o', str(asm)], check=True,
                               capture_output=True)
                body = asm.read_text().split('zero_both:', 1)[1].split('.end', 1)[0]
                self.assertEqual(bool(re.search(r'\bsw\b', body)), want_sw, body)
                if clamp:       # two halfword stores, or the unaligned pair swl/swr (MIPS I stores a word at any address with those)
                    self.assertTrue(len(re.findall(r'\bsh\b', body)) == 2 or (re.search(r'\bswl\b', body) and re.search(r'\bswr\b', body)), body)


if __name__ == '__main__':
    unittest.main()
