"""The native block of a writable ARM block, alone and with the loops around it (merged/iwloop.py), against the
interpreter alone.

The image is independently authored test code (no instruction or location comes from a game): a block of eight
four-instruction periods (byte load with a live offset, add, halfword store, conditional eor), a row loop that
plants a word into it (a literal: 'bx r2' that comes back through a literal return address, or what a test
puts there, such as a register copy) and a store in the loop that tests can point at covered code.  Each run
starts the same state twice (tests/iwloop.c) and compares registers, flags, all of memory and the slow accesses."""
import pathlib
import platform
import struct
import subprocess
import sys
import tempfile
import unittest

PS1 = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PS1 / 'merged'))
import iwblock
import iwloop

START, END, HEAD, RET = 0x03000400, 0x03000480, 0x0300050c, 0x03000518
PERIOD = (0xe5fb3001,   # ldrb r3, [r11, #1]!
          0xe0833005,   # add r3, r3, r5
          0xe0c730b2,   # strh r3, [r7], #2
          0x10244003)   # eorne r4, r4, r3
ROUTINE = {0x03000500: 0xe59f2030,   # ldr r2, [pc, #0x30]       return address (literal 0x03000538)
           0x03000504: 0xe59f9030,   # ldr r9, [pc, #0x30]       'bx r2' (literal 0x0300053c)
           0x03000508: 0xe58a9000,   # str r9, [r10]             plant it
           HEAD:       0xe1a07008,   # mov r7, r8
           0x03000510: 0xe08cb206,   # add r11, r12, r6, lsl #4
           0x03000514: 0xeaffffb9,   # b START
           RET:        0xe2888040,   # add r8, r8, #0x40
           0x0300051c: 0xe50d4004,   # str r4, [r13, #-4]
           0x03000520: 0xe2566001,   # subs r6, r6, #1
           0x03000524: 0xaafffff8,   # bge HEAD
           0x03000528: 0xe12fff1e,   # bx lr
           0x03000538: RET,
           0x0300053c: 0xe12fff12,   # bx r2
           END:        0xea000024}   # b RET (a row without a plant)


def image():
    data = bytearray(0x8000)
    for period in range(8):
        struct.pack_into('<4I', data, START - 0x03000000 + 16 * period, *PERIOD)
    for address, word in ROUTINE.items():
        struct.pack_into('<I', data, address - 0x03000000, word)
    return bytes(data)


def branch(at, to):
    return 0xea000000 | (((to - at - 8) >> 2) & 0xffffff)


def run(pc=0x03000500, flags=0, plant=START + 16 * 3, rows=5, dest=0x02010000, source=0x02001000, stack=0x02030000,
        patches=()):
    regs = [0x11, 0x22, 0x33, 0x44, 0x55, 3, rows, 0, dest, 0, plant, 0, source, stack, 0x80100000]
    return ' '.join('%08x' % v for v in [pc, flags << 28] + regs) + ''.join(' ' + p for p in patches)


class NativeLoopTests(unittest.TestCase):
    def test_coverage(self):
        data = image()
        self.assertEqual(iwloop.loop_heads(data, START, END), [HEAD])
        covered = iwloop.cover(data, START, END, [HEAD])
        self.assertEqual(sorted(covered), [END] + list(range(HEAD, 0x0300052c, 4)))
        self.assertTrue(all(covered.values()))
        self.assertEqual(iwloop.return_labels(data, START, covered, [HEAD]), [RET])
        block = '((pc)-0x%08xu<0x%xu && !((pc)&3u))' % (START, END - START)
        self.assertIn('#define IW_LOOP_ENTRY(pc) (%s||(pc)==0x%08xu)' % (block, HEAD), iwblock.header(data, 'loops'))
        native = iwblock.header(data, 'block')
        self.assertIn('#define IW_LOOP_ENTRY(pc) (%s)' % block, native)
        self.assertIn('#define IW_LOOP_STATIC 0', native)
        self.assertIn('u32 r3=s->r[3],r4=s->r[4],r5=s->r[5],r7=s->r[7],r11=s->r[11];\n  u32 fz=(s->f>>30)&1u;', native)
        for mode in ('block', 'loops'):
            self.assertEqual(iwblock.header(bytes(0x8000), mode),
                             '#ifndef IW_LOOP_BODY\n#define IW_BLOCK_AVAILABLE 0\n#endif\n#define IW_LOOP_AVAILABLE 0\n')
            self.assertTrue(iwblock.header(data, mode).startswith('#ifndef IW_LOOP_BODY\n#define IW_BLOCK_AVAILABLE 0\n#endif\n'))
        self.assertEqual(iwblock.header(data), iwblock.generate(data))

    def test_decode_follows_the_interpreter_rules(self):
        self.assertIsNone(iwloop.decode(0xe3a00007, 0x03000000))            # mov r0, #7: interp.c remembers it
        self.assertIn('IWL_MAP', iwloop.decode(0xe3a07406, 0x03000000).code)  # mov r7, #0x06000000: folded
        self.assertIsNone(iwloop.decode(0xe59f2030, None))                   # pc-relative inside the block
        self.assertIsNone(iwloop.decode(0xeb000000, 0x03000000))             # bl
        self.assertEqual(iwloop.decode(0xf0000000, 0x03000000).code, '')     # never runs

    @unittest.skipUnless(platform.system() == 'Linux' and platform.machine() in ('x86_64', 'aarch64'),
                         'maps the PS1 runtime addresses (Linux, 64-bit)')
    def test_native_code_matches_the_interpreter(self):
        data = image()
        runs = [run()]
        for period in range(8):
            for slot in range(4):
                runs.append(run(plant=START + 16 * period + 4 * slot, flags=(period + slot) & 15))
        runs += [
            run(plant=0x02020000),                                            # no plant: whole rows, then the tail
            run(plant=0x02020000, rows=0),
            run(rows=40, flags=4),
            run(plant=0x02020000, patches=('03000410=e57b3003', '03000450=e5fb3007')),   # offsets patched in the block
            run(dest=0x80181000),                                             # host VRAM
            run(dest=0x06000000),                                             # guest VRAM: each store needs the slow path
            run(source=0x08000fc0, patches=('romhalf',)),                    # ROM pages, half of them not in RAM
            run(pc=0x030004fc, patches=('030004fc=e3a00007',)),              # mov r0, #7 first: provenance, no native run
            run(stack=0x03000484),                                            # the loop's store rewrites covered code
            run(patches=('03000518=e2888020',)),                              # covered code differs from the image
        ]
        for period in (0, 5):
            at = START + 16 * period + 8
            runs.append(run(plant=at, patches=('0300053c=%08x' % branch(at, RET),)))    # a planted 'b' back
            runs.append(run(plant=at, patches=('0300053c=e2833001',)))                  # a planted add: interpreted
        for slot in range(4):                                                     # planted register copies (no 'bx')
            at = START + 16 * (slot + 2) + 4 * slot
            runs.append(run(plant=at, patches=('0300053c=e1a04003',), flags=slot))       # mov r4, r3: native
            runs.append(run(plant=at, patches=('0300053c=e1a09008',)))                  # mov r9, r8: r9 not kept
        runs.append(run(plant=START + 4, patches=('0300053c=e1a0f003',)))               # mov pc, r3: interpreted
        for mode in ('block', 'loops'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                folder = pathlib.Path(directory)
                (folder / 'iw.bin').write_bytes(data)
                (folder / 'guestblock.h').write_text(iwblock.header(data, mode))
                (folder / 'runs.txt').write_text('\n'.join(runs) + '\n')
                binary = folder / 'check'
                subprocess.run(['cc', '-std=c99', '-O1', '-DB3_IW_BLOCK', '-DB3_IW_LOOP', '-DB3_IP_LOOP', '-I', str(folder),
                                '-I', str(PS1 / 'stage19/interp'), str(PS1 / 'tests/iwloop.c'), '-o', str(binary)], check=True)
                out = subprocess.run([binary, folder / 'iw.bin', folder / 'runs.txt'], capture_output=True, text=True,
                                     timeout=60).stdout
                if out.startswith('SKIP'):
                    self.skipTest(out.strip())
                self.assertIn('%d runs, 0 different' % len(runs), out, out)
                used = int(out.rsplit(', ', 1)[1].split()[0])
                self.assertGreaterEqual(used, len(runs) - 4, out)


if __name__ == '__main__':
    unittest.main()
