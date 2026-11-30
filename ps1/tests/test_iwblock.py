"""Guard selection and mutable overlay equivalence with synthetic ARM instructions."""
import pathlib
import struct
import subprocess
import sys
import tempfile
import unittest

PS1 = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PS1 / 'merged'))
import iwblock


class WritableArmBlockTests(unittest.TestCase):
    def test_unrecognized_or_incomplete_input(self):
        self.assertEqual(iwblock.generate(bytes(32768)), '#define IW_BLOCK_AVAILABLE 0\n')
        with self.assertRaises(ValueError):
            iwblock.generate(bytes(16384))

    def test_guarded_blocks_match_the_interpreter(self):
        # ADDEQ, STRH, preincrementing byte load, EORNE. Independently authored
        # test data includes no instructions or locations extracted from a game.
        words = (0x00826001, 0xe0c740b2, 0xe5f54001, 0x10213006)
        image = bytearray(32768)
        for group in range(8):
            struct.pack_into('<4I', image, 0x80 + 16 * group, *words)
        with tempfile.TemporaryDirectory() as directory:
            folder = pathlib.Path(directory)
            (folder / 'iw.bin').write_bytes(image)
            header = iwblock.generate(image)
            self.assertIn('#define IW_BLOCK_AVAILABLE 1', header)
            (folder / 'guestblock.h').write_text(header)
            binary = folder / 'check'
            subprocess.run(['cc', '-std=c99', '-O2', '-I', str(folder),
                            '-I', str(PS1 / 'stage19/interp'), str(PS1 / 'tests/iwblock.c'),
                            '-o', str(binary)], check=True)
            subprocess.run([binary, folder / 'iw.bin'], check=True, timeout=15)


if __name__ == '__main__':
    unittest.main()
