"""Exercise the patched European cartridge timer loop using synthetic clock reads."""
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import sys
import unittest

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB
    from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP, UC_ARM_REG_LR
except ImportError:
    Uc = None

ROM = os.environ.get('PAYBACK_ROM')
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from build import MERGE_GUARDS, MERGE_PACE


@unittest.skipUnless(ROM and Uc, 'needs the European Payback ROM and Unicorn')
class FramePacingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rom = Path(ROM).read_bytes()
        image = bytearray(cls.rom[0x24000:0x25000])
        for address, old, new in MERGE_PACE:
            offset = address - 0x08024000
            assert struct.unpack_from('<H', image, offset)[0] == old
            struct.pack_into('<H', image, offset, new)
        # Link the exact assembly used by the cartridge. The small test image
        # reserves only the two hooks and their private four-byte clock state.
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            script = work / 'clock.ld'
            script.write_text('SECTIONS { . = 0x081b0000; .text : { KEEP(*(.text.sf_hook_step_time)) '
                              'KEEP(*(.text.sf_hook_level_time)) } . = 0x02030000; '
                              '.bss (NOLOAD) : { *(.bss.sf_clock_extra30) } /DISCARD/ : { *(.text*) *(.data*) *(.bss*) *(.ARM*) } }')
            obj, elf, raw = (work / name for name in ('clock.o', 'clock.elf', 'clock.bin'))
            src = Path(__file__).resolve().parents[2] / 'src/keyhook.s'
            subprocess.run(['clang', '--target=armv4t-none-eabi', '-c', str(src), '-o', str(obj)], check=True)
            subprocess.run(['ld.lld', '-T', str(script), '-e', 'sf_hook_step_time', str(obj), '-o', str(elf)], check=True)
            subprocess.run(['llvm-objcopy', '-O', 'binary', '--only-section=.text', str(elf), str(raw)], check=True)
            cls.hooks = raw.read_bytes()
            symbols = {f[2]: int(f[0], 16) for line in subprocess.check_output(['llvm-nm', str(elf)], text=True).splitlines()
                       if len(f := line.split()) == 3}
        for address, old, name in MERGE_GUARDS:
            if name not in ('sf_hook_step_time', 'sf_hook_level_time'):
                continue
            offset = address - 0x08024000
            assert struct.unpack_from('<HH', image, offset) == old
            disp = (symbols[name] & ~1) - address - 4
            struct.pack_into('<HH', image, offset, 0xf000 | ((disp >> 12) & 0x7ff), 0xf800 | ((disp >> 1) & 0x7ff))
        cls.code = bytes(image)

    def frame(self, start, reads, level_clock=1000):
        m = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        m.mem_map(0x08024000, 0x1000)
        m.mem_write(0x08024000, self.code)
        m.mem_map(0x08077000, 0x1000)
        m.mem_write(0x08077c84, b'\x70\x47')  # bx lr
        m.mem_map(0x081b0000, 0x1000)
        m.mem_write(0x081b0000, self.hooks)
        m.mem_map(0x02000000, 0x40000)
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
        m.mem_write(0x02001e00, struct.pack('<I', level_clock))
        m.emu_start(0x08024633, 0x0802463e, count=32)
        actual_clock = struct.unpack('<I', m.mem_read(0x02001e00, 4))[0]
        assert actual_clock >= level_clock
        return tuple(struct.unpack('<I', m.mem_read(addr, 4))[0]
                     for addr in (0x03000010, 0x03000020, 0x0300001c)) + (actual_clock - level_clock,)

    def test_fast_frames_wait_once_without_doubling_simulation_time(self):
        elapsed, mirrors, steps, level = zip(*(self.frame(t, [t, t+1, t+2]) for t in range(0, 120, 2)))
        self.assertEqual(sum(elapsed), 120)
        self.assertEqual(elapsed, mirrors)
        self.assertEqual(sum(steps), 30)
        self.assertEqual(steps, level)
        self.assertEqual(steps[:4], (0, 1, 0, 1))

    def test_slow_frames_mixed_refreshes_and_timer_rollover(self):
        for start, duration in ((1, 3), (3, 5), (0, 8), (6, 37), (0xfffffffe, 4)):
            with self.subTest(start=start, duration=duration):
                dt = min(duration, 19)
                self.assertEqual(self.frame(start, [start+duration, start+duration]),
                                 (dt, dt, ((start & 3) + dt) // 4, ((start & 3) + duration) // 4))

    def divided_time(self, raw):
        # Execute the original cartridge's timer reader and signed divider
        # rather than inventing a 32-bit rollover of its divided result.
        m = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        m.mem_map(0x08000000, 0x800000)
        m.mem_write(0x08000000, self.rom)
        m.mem_map(0x03000000, 0x8000)
        m.mem_map(0x04000000, 0x1000)
        m.mem_write(0x04000108, struct.pack('<H', raw & 0xffff))
        m.mem_write(0x0400010c, struct.pack('<H', raw >> 16))
        m.reg_write(UC_ARM_REG_SP, 0x03007000)
        m.reg_write(UC_ARM_REG_LR, 0x08000101)
        m.emu_start(0x08077c85, 0x08000100, count=10000)
        self.assertEqual(m.reg_read(UC_ARM_REG_PC), 0x08000100)
        return m.reg_read(UC_ARM_REG_R0)

    def test_backward_divided_clock_never_becomes_negative_actor_step(self):
        # The native signed divider jumps at the sign bit of the raw timer.
        # Its previous signed <=19 comparison accepted a negative step;
        # this corrupted the level clock and could look like a level reset.
        before = self.divided_time(0x7fffff00)
        after = self.divided_time(0x80000100)
        self.assertLess(before, 0x80000000)
        self.assertGreaterEqual(after, 0x80000000)
        for start, end in ((before, after), (10000, 0), (100, 99)):
            with self.subTest(start=start, end=end):
                dt = ((start & 3) + 19) // 4
                self.assertEqual(self.frame(start, [end, end]), (19, 19, dt, dt))

    def test_first_level_tick_discards_previous_level_delay(self):
        self.assertEqual(self.frame(0, [60, 60], level_clock=0), (19, 19, 4, 4))
