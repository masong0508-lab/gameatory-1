"""Exercise the speed session without a PS1 disc or libretro core."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ps1game import Game


class RecordedGame:
    has = Game.has
    speed = Game.speed
    fps = 50.0
    _held = ('CROSS',)

    def __init__(self, flips, levels=None, misses=None):
        self.flips = flips
        self.levels = [1] * len(flips) if levels is None else levels
        self.sym = {'nat_flips', 'nat_lvl'}
        self.misses = misses
        if misses is not None:
            self.sym.add('rom_miss_count')
        self.frame = 0

    def run(self, frames, buttons):
        assert buttons == self._held
        self.frame += frames

    def v(self, name):
        if name == 'rom_miss_count' and self.misses is not None:
            return self.misses[self.frame]
        if name in self.sym:
            return (self.flips if name == 'nat_flips' else self.levels)[self.frame]
        if name == 'g_pres':
            return self.frame
        return None

    def gframes(self):
        return self.frame

    def level_clock(self):
        return self.frame


class NativePacingTests(unittest.TestCase):
    def test_counts_completed_pictures_and_includes_clipped_tail(self):
        game = RecordedGame([0xffffffff, 0, 0, 1, 1, 1, 1, 1])
        row = game.speed(7)
        self.assertAlmostEqual(row['native_pictures_per_second'], 2 * 50 / 7)
        self.assertEqual(row['longest_native_hold_ms'], 80)
        self.assertEqual(row['presents_per_60'], 60)

    def test_no_flip_in_window_records_the_whole_hold(self):
        row = RecordedGame([10, 10, 10]).speed(2)
        self.assertEqual(row['native_pictures_per_second'], 0)
        self.assertEqual(row['longest_native_hold_ms'], 40)

    def test_counts_work_done_during_the_longest_hold(self):
        game = RecordedGame([0, 1, 1, 1, 2, 3], misses=[9, 11, 12, 15, 18, 20])
        row = game.speed(5)
        self.assertEqual(row['longest_native_hold_ms'], 60)
        self.assertEqual(row['longest_native_hold_counters'], {'rom_miss_count': 7})

    def test_excludes_mixed_level_and_legacy_runtime(self):
        legacy = RecordedGame([0, 0, 0])
        legacy.sym = set()
        mixed = RecordedGame([1, 2, 3], [1, 0, 1])
        for name, game in [('mixed', mixed), ('legacy', legacy)]:
            with self.subTest(name=name):
                row = game.speed(2)
                self.assertNotIn('native_pictures_per_second', row)
                self.assertNotIn('longest_native_hold_ms', row)
                self.assertEqual(row['presents_per_60'], 60)
