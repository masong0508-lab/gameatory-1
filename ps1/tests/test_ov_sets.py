"""ROM-free coverage of the native code sets' loader (merged/sfglue.h sf_ov_check, B3 phase 4).

The production loader is compiled for the host with a fake disc: which set each game mode asks for (air, ground, the station's rooms),
the directory and word sums of OVL.BIN as build.sh writes it, the retry of a bad read, and the fall back to interpreted code."""

import ctypes
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import unittest


SFGLUE = Path(__file__).resolve().parents[1] / "merged" / "sfglue.h"
LBA = 100
SIZE = 0x4000


def ovl_bin(images):
    """OVL.BIN as build.sh packs it: a directory sector ("OVL1", n, then first sector, sector count, bytes, word sum per set), the images"""
    dirs, first = [], 1
    for d in images:
        n = (len(d) + 2047) // 2048
        dirs.append((first, n, len(d), sum(struct.unpack('<%dI' % (len(d) // 4), d)) & 0xffffffff))
        first += n
    head = struct.pack('<4sI', b'OVL1', len(images)) + b''.join(struct.pack('<4I', *r) for r in dirs)
    return head.ljust(2048, b'\0') + b''.join(d.ljust((len(d) + 2047) // 2048 * 2048, b'\0') for d in images)


class Loader:
    def __init__(self, directory, sets, room):
        header = SFGLUE.read_text()
        start = header.index("extern const u32 CD_OV_LBA;")
        end = header.index("\n}\n", header.index("static void sf_ov_check(void){", start)) + 3
        source = Path(directory) / ("ov%d.c" % room)
        library = Path(directory) / ("ov%d.so" % room)
        source.write_text(
            "#include <stdint.h>\n#include <string.h>\n"
            "typedef uint32_t u32; typedef uint8_t u8;\n"
            f"u32 slot_buf[{SIZE // 4}];\n"
            "u8 mode_byte, room_byte, disc[1 << 16];\n"
            "u32 sf_depth, sf_ov_cur, reads, corrupt;\n"
            f"const u32 CD_OV_LBA = {LBA};\n"
            f"#define SF_OV_LO ((uintptr_t)slot_buf)\n#define SF_OV_SIZE {SIZE:#x}u\n#define SF_OV_N {sets}u\n"
            "#define SF_OV_MODE_HOST ((uintptr_t)&mode_byte)\n#define SF_OV_MODE_AIR 2u\n"
            + ("#define SF_OV_ROOM_HOST ((uintptr_t)&room_byte)\n#define SF_OV_ROOM_SET 3u\n" if room else "")
            + "static void cd_read(u32 lba, u32 n, u8 *dst) {\n"
            "  reads++; memcpy(dst, disc + (lba - CD_OV_LBA) * 2048u, n * 2048u);\n"
            "  if (corrupt) { corrupt--; dst[5] ^= 1; }\n}\n"
            "static void flush_icache(void) {}\nstatic void dbg(const char *s) { (void)s; }\nstatic void dec(u32 v) { (void)v; }\n"
            + header[start:end]
            + "void check(void) { sf_ov_check(); }\n")
        subprocess.run(["cc", "-std=c99", "-O1", "-shared", "-fPIC", "-Wno-int-to-pointer-cast", str(source), "-o", str(library)],
                       check=True)
        self.lib = ctypes.CDLL(str(library))

    def var(self, name, kind=ctypes.c_uint32):
        return kind.in_dll(self.lib, name)

    def put_disc(self, data):
        ctypes.memmove(ctypes.addressof(self.var('disc', ctypes.c_uint8 * (1 << 16))), data, len(data))

    def slot(self, n):
        return ctypes.string_at(ctypes.addressof(self.var('slot_buf', ctypes.c_uint32 * (SIZE // 4))), n)

    def ask(self, mode, room=0):
        self.var('mode_byte', ctypes.c_uint8).value = mode
        self.var('room_byte', ctypes.c_uint8).value = room
        self.lib.check()
        return self.var('sf_ov_cur').value


class OverlaySetTests(unittest.TestCase):
    def setUp(self):
        rnd = random.Random(7)
        self.images = [bytes(rnd.randrange(256) for _ in range(n)) for n in (5000, 9000, 3000)]
        self.tmp = tempfile.TemporaryDirectory(prefix="ps1-ov-sets-")

    def tearDown(self):
        self.tmp.cleanup()

    def loader(self, sets=3, room=True, disc=None):
        ld = Loader(self.tmp.name, sets, room)
        ld.put_disc(disc if disc is not None else ovl_bin(self.images[:sets]))
        return ld

    def test_each_mode_loads_its_set(self):
        ld = self.loader()
        # (merge.c mode, station.c stw.room) -> set: FLY is 2; the station's rooms only count in FLY
        for mode, room, want in ((0, 0, 2), (2, 0, 1), (2, 5, 3), (2, 1, 3), (0, 5, 2), (1, 0, 2), (2, 0, 1)):
            with self.subTest(mode=mode, room=room):
                self.assertEqual(ld.ask(mode, room), want)
                self.assertEqual(ld.slot(len(self.images[want - 1])), self.images[want - 1])
        self.assertEqual(ld.var('sf_ov_loads').value, 5)    # (2, 1, 3, 2, 1: room 5 to room 1 and mode 0 to 1 keep the set)
        self.assertEqual(ld.var('sf_ov_bad').value, 0)
        self.assertEqual(ld.var('reads').value, 6)          # (the directory once, then a read per change of set)

    def test_two_sets_without_the_station_byte(self):
        ld = self.loader(sets=2, room=False)
        self.assertEqual(ld.ask(2, 5), 1)
        self.assertEqual(ld.ask(0, 5), 2)

    def test_the_loaded_set_is_not_read_again(self):
        ld = self.loader()
        ld.ask(2, 3)
        reads = ld.var('reads').value
        for _ in range(5):
            self.assertEqual(ld.ask(2, 7), 3)
        self.assertEqual(ld.var('reads').value, reads)

    def test_nothing_changes_under_running_native_code(self):
        ld = self.loader()
        ld.ask(0)
        ld.var('sf_depth').value = 1
        self.assertEqual(ld.ask(2), 2)
        ld.var('sf_depth').value = 0
        self.assertEqual(ld.ask(2), 1)

    def test_a_bad_read_is_read_again(self):
        ld = self.loader()
        ld.ask(0)
        ld.var('corrupt').value = 1
        self.assertEqual(ld.ask(2, 4), 3)
        self.assertEqual(ld.var('sf_ov_bad').value, 1)
        self.assertEqual(ld.slot(len(self.images[2])), self.images[2])

    def test_a_set_read_wrong_twice_stays_interpreted(self):
        ld = self.loader()
        ld.ask(0)
        ld.var('corrupt').value = 2
        self.assertEqual(ld.ask(2, 4), 0)                   # (0: no set in the slot, every set function runs interpreted)
        self.assertEqual(ld.var('sf_ov_dead').value, 1 << 3)
        reads = ld.var('reads').value
        self.assertEqual(ld.ask(2, 4), 0)
        self.assertEqual(ld.var('reads').value, reads)      # (not tried again)
        self.assertEqual(ld.ask(2, 0), 1)                   # (the other sets still load)
        self.assertEqual(ld.ask(0, 0), 2)

    def test_a_wrong_directory_leaves_every_set_interpreted(self):
        for disc in (b'OVL2' + ovl_bin(self.images)[4:], ovl_bin(self.images[:2])):     # (wrong magic; a disc of two sets for three)
            with self.subTest(disc=disc[:8]):
                ld = self.loader(disc=disc)
                self.assertEqual(ld.ask(0), 0)
                self.assertEqual(ld.var('sf_ov_dead').value, 0xffffffff)
                self.assertEqual(ld.ask(2, 3), 0)

    def test_a_set_bigger_than_the_slot_is_refused(self):
        big = [self.images[0], bytes(SIZE + 2048), self.images[2]]
        ld = self.loader(disc=ovl_bin(big))
        self.assertEqual(ld.ask(0), 0)
        self.assertEqual(ld.var('sf_ov_dead').value, 1 << 2)
        self.assertEqual(ld.ask(2), 1)


if __name__ == "__main__":
    unittest.main()
