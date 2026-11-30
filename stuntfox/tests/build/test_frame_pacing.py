"""Exercise the patched European cartridge timer loop using synthetic clock reads."""
import os
from pathlib import Path
import struct
import sys
import unittest

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP
except ImportError:
    Uc = None

ROM = os.environ.get('PAYBACK_ROM')
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from build import MERGE_PACE


@unittest.skipUnless(ROM and Uc, 'needs the European Payback ROM and Unicorn')
class FramePacingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        image = bytearray(Path(ROM).read_bytes()[0x24000:0x25000])
        for address, old, new in MERGE_PACE:
            offset = address - 0x08024000
            assert struct.unpack_from('<H', image, offset)[0] == old
            struct.pack_into('<H', image, offset, new)
        cls.code = bytes(image)

    def frame(self, start, reads):
        m = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        m.mem_map(0x08024000, 0x1000)
        m.mem_write(0x08024000, self.code)
        m.mem_map(0x08077000, 0x1000)
        m.mem_write(0x08077c84, b'\x70\x47')  # bx lr
        m.mem_map(0x03000000, 0x8000)
        m.reg_write(UC_ARM_REG_SP, 0x03007000)
        m.mem_write(0x03007030, struct.pack('<I', start))
        times = iter(reads)

        def clock(machine, address, size, data):
            machine.reg_write(UC_ARM_REG_R0, next(times) & 0xffffffff)

        m.hook_add(UC_HOOK_CODE, clock, begin=0x08077c84, end=0x08077c84)
        m.emu_start(0x0802471d, 0x08024758, count=180)
        self.assertEqual(m.reg_read(UC_ARM_REG_PC), 0x08024758)
        self.assertEqual(list(times), [])
        return tuple(struct.unpack('<I', m.mem_read(addr, 4))[0]
                     for addr in (0x03000010, 0x03000020, 0x0300001c))

    def test_fast_frames_wait_once_without_doubling_simulation_time(self):
        elapsed, mirrors, steps = zip(*(self.frame(t, [t, t+1, t+2]) for t in range(0, 120, 2)))
        self.assertEqual(sum(elapsed), 120)
        self.assertEqual(elapsed, mirrors)
        self.assertEqual(sum(steps), 30)
        self.assertEqual(steps[:4], (0, 1, 0, 1))

    def test_slow_frames_mixed_refreshes_and_timer_rollover(self):
        for start, duration in ((1, 3), (3, 5), (0, 8), (6, 37), (0xfffffffe, 4)):
            with self.subTest(start=start, duration=duration):
                dt = min(duration, 19)
                self.assertEqual(self.frame(start, [start+duration, start+duration]),
                                 (dt, dt, ((start & 3) + dt) // 4))
