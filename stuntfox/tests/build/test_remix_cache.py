"""A failed render should leave earlier remixes ready for the next build."""
from importlib.util import find_spec
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
import mkradio


RENDERER = """import os, struct, sys, wave
from pathlib import Path

rom = Path(os.environ['PAYBACK_ROM'])
song = Path(sys.argv[1]).name
with rom.with_suffix('.calls').open('a') as log:
    print(song, file=log)
if song == 'remix2' and not rom.with_suffix('.retry').exists():
    sys.exit(1)
with wave.open(sys.argv[1] + '.wav', 'wb') as w:
    w.setparams((2, 2, 44100, 0, 'NONE', ''))
    w.writeframes(struct.pack('<hh', 100, 300) * 441)
"""


@unittest.skipUnless(find_spec('numpy') and find_spec('scipy'), 'optional remix dependencies')
class RemixCacheTests(unittest.TestCase):
    def test_retry_starts_at_first_missing_song(self):
        import numpy as np
        from scipy.signal import resample_poly

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rom = root / 'input.gba'
            rom.write_bytes(b'fixture')
            for _, script in mkradio.SONGS:
                (root / script).write_text(RENDERER)
            build = root / 'build'
            with patch.object(mkradio, 'MUSIC', str(root)):
                with self.assertRaises(mkradio.Unavailable):
                    mkradio.renders(rom, build)
                self.assertEqual(sorted(p.name for p in build.rglob('*.npy')), ['remix1.npy'])
                rom.with_suffix('.retry').touch()
                songs, key = mkradio.renders(rom, build)
                cached, cached_key = mkradio.renders(rom, build)
            self.assertEqual(rom.with_suffix('.calls').read_text().splitlines(),
                             ['remix1', 'remix2', 'remix2', 'remix4'])
            self.assertEqual(key, cached_key)
            expected = resample_poly(np.full(441, 200 / 32768), 12001, 22050).astype(np.float32)
            for n, _ in mkradio.SONGS:
                np.testing.assert_array_equal(songs[n], expected)
                np.testing.assert_array_equal(cached[n], expected)
