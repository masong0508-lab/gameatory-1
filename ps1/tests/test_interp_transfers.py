"""Exercise register transfers on the ordinary and fused stock interpreters."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
INTERP = TESTS.parent / 'stage19' / 'interp'


class InterpreterTransferTests(unittest.TestCase):
    def test_all_register_lists(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / 'interp-transfers'
            for flags in ([], ['-DB3_IP_CACHE', '-DB3_IP_LOOP']):
                with self.subTest(flags=flags):
                    subprocess.run([os.environ.get('HOSTCC', 'cc'), '-std=c99', '-O2',
                                    *flags, '-I', str(INTERP), str(TESTS / 'interp_transfers.c'),
                                    '-o', str(binary)], check=True)
                    subprocess.run([str(binary)], check=True, timeout=30)
