"""The sky by the GPU of the Star-FlyBack disc (stage19/ps1rt/ppu12.h, MERGED_NATIVE): the strips pp_sky_draw sends for random cameras,
drawn on the host, cover the picture area exactly once, stay inside what the PS1's GPU draws, and have the colours the bands ask for.
Both picture widths.  Synthetic data only (tests/ppu_sky_native.c)."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PS1 = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('cc'), 'requires a host C compiler')
class PpuSkyTest(unittest.TestCase):
    def test_strips_cover_the_picture(self):
        with tempfile.TemporaryDirectory(prefix='ps1-ppu-sky-') as d:
            d = Path(d)
            (d / 'ps1rt').mkdir(); (d / 'include').mkdir()
            shutil.copy(PS1 / 'stage19/ps1rt/ppu12.h', d / 'ps1rt')
            shutil.copy(PS1 / 'include/ps1_vram.h', d / 'include')
            for flags, runs in ((['-O2'], 2000), (['-O0'], 500), (['-O2', '-DPP_TEST_WIDE'], 2000)):
                cc = ['cc', '-std=c11', '-w', '-I', str(d / 'ps1rt')] + flags
                subprocess.run(cc + [str(PS1 / 'tests/ppu_sky_native.c'), '-lm', '-o', str(d / 't')], check=True)
                r = subprocess.run([str(d / 't'), str(runs)], capture_output=True, text=True, timeout=300)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn('sky strips agree', r.stdout)


if __name__ == '__main__':
    unittest.main()
