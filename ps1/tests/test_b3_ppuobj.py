"""The stock-speed sprite path of the 2D layer (stage19/ps1rt/ppu12.h, -DPP_OBJ2: one OAM pass, the quads written in line, a run of tiles
side by side as one quad, identical sprites side by side as one strip) against the per-tile loop it replaces: both copies of ppu12.h run
on the same random sprites, OBJ tiles and display registers, present after present.  They must upload the same words and give every pixel
of the picture area the same texels in the same order, sampled at the pixel's centre and at its top left (as the GPU does); in the wide
picture (-DPP_TEST_WIDE) they must send the same words.  Synthetic data only (tests/ppu_obj_native.c)."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PS1 = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('cc'), 'requires a host C compiler')
class PpuObjTest(unittest.TestCase):
    def test_obj2_sends_the_same_words(self):
        with tempfile.TemporaryDirectory(prefix='ps1-ppu-obj-') as d:
            d = Path(d)
            (d / 'ps1rt').mkdir(); (d / 'include').mkdir()
            shutil.copy(PS1 / 'stage19/ps1rt/ppu12.h', d / 'ps1rt')
            shutil.copy(PS1 / 'include/ps1_vram.h', d / 'include')
            for opt, wide in (('-O0', []), ('-O2', []), ('-O2', ['-DPP_TEST_WIDE'])):
                cc = ['cc', '-std=c11', opt, '-w', '-I', str(d / 'ps1rt')] + wide
                subprocess.run(cc + ['-DTU=old', '-c', str(PS1 / 'tests/ppu_obj_tu.c'), '-o', str(d / 'old.o')], check=True)
                subprocess.run(cc + ['-DTU=new', '-DPP_OBJ2', '-c', str(PS1 / 'tests/ppu_obj_tu.c'), '-o', str(d / 'new.o')], check=True)
                subprocess.run(cc + [str(PS1 / 'tests/ppu_obj_native.c'), str(d / 'old.o'), str(d / 'new.o'), '-o', str(d / 't')], check=True)
                r = subprocess.run([str(d / 't')], capture_output=True, text=True, timeout=120)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn('agree', r.stdout)


if __name__ == '__main__':
    unittest.main()
