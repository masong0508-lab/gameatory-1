"""ROM-free tests: the rig names the firmware a core runs (ps1game.firmware_id) and refuses a state of another firmware
(ps1game.state_firmware_problem).

Why: a state carries RAM but not the ROM, and openboot runs part of its code from the ROM.  A soak started on Beetle without the
openboot system directory loaded a state made with openboot while the core ran its built-in BIOS; 7 frames later the game
reached the ROM and the machine rebooted into that other BIOS, which read as a game fault."""
from __future__ import annotations
import hashlib
import pathlib
import sys
import tempfile
import unittest

RIG = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RIG))
import ps1game  # noqa: E402

SWAN_OPTS = {'swanstation_BIOS_PathNTSCU': b'scph5501.bin', 'swanstation_BIOS_PathNTSCJ': b'scph5500.bin',
             'swanstation_BIOS_PathPAL': b'scph5502.bin'}


class FirmwareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='ps1 rig firmware ')
        self.empty = pathlib.Path(self.tmp.name) / 'empty'
        self.ob = pathlib.Path(self.tmp.name) / 'openboot'
        self.empty.mkdir()
        self.ob.mkdir()
        self.image = b'openboot test image' * 100
        for n in ps1game.BIOS_NAMES:
            (self.ob / n).write_bytes(self.image)
        self.sha = 'sha1:' + hashlib.sha1(self.image).hexdigest()[:12]

    def tearDown(self):
        self.tmp.cleanup()

    def test_pcsx_rearmed_runs_its_own(self):
        self.assertEqual(ps1game.firmware_id('pcsx_rearmed', str(self.empty), {'pcsx_rearmed_bios': b'HLE'}), 'HLE')
        self.assertEqual(ps1game.firmware_id('pcsx_rearmed', str(self.ob), {}), 'HLE')

    def test_beetle_takes_any_file_under_the_names(self):
        self.assertEqual(ps1game.firmware_id('beetle', str(self.ob), {}), self.sha)
        self.assertEqual(ps1game.firmware_id('beetle', str(self.empty), {}), 'built-in')

    def test_swanstation_needs_the_path_options(self):
        self.assertEqual(ps1game.firmware_id('swanstation', str(self.ob), SWAN_OPTS), self.sha)
        self.assertEqual(ps1game.firmware_id('swanstation', str(self.ob), {}), 'built-in')
        self.assertEqual(ps1game.firmware_id('swanstation', str(self.empty), SWAN_OPTS), 'built-in')

    def test_state_of_another_firmware_is_refused(self):
        self.assertIn('this run has built-in', ps1game.state_firmware_problem({'firmware': self.sha}, 'built-in', True))
        self.assertIn('made with firmware sha1:', ps1game.state_firmware_problem({'firmware': self.sha}, 'sha1:000000000000', False))
        self.assertEqual(ps1game.state_firmware_problem({'firmware': self.sha}, self.sha, True), '')

    def test_older_state_is_judged_by_openboot_in_its_ram(self):
        self.assertIn('built-in BIOS', ps1game.state_firmware_problem({}, 'built-in', True))
        self.assertEqual(ps1game.state_firmware_problem({}, 'built-in', False), '')
        self.assertEqual(ps1game.state_firmware_problem({}, self.sha, True), '')
        self.assertEqual(ps1game.state_firmware_problem({}, 'HLE', False), '')


if __name__ == '__main__':
    unittest.main()
