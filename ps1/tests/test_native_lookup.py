"""ROM-free semantic coverage of the native ROM lookup."""

import ctypes
from pathlib import Path
import subprocess
import tempfile
import unittest


SFGLUE = Path(__file__).resolve().parents[1] / "merged" / "sfglue.h"


class NativeLookupTests(unittest.TestCase):
    def check_queries(self, entries, queries, loaded=0):
        # Compile the production definition by itself. The other functions in
        # this header depend on the MIPS stack and PS1 memory mappings.
        header = SFGLUE.read_text()
        start = header.index("void *sf_native_of(")
        end = header.index("\n}", start) + 2
        lookup_source = header[start:end]
        rows = ", ".join(f"{{{key:#x}u, {target:#x}u}}" for key, target in entries)

        with tempfile.TemporaryDirectory(prefix="ps1-native-lookup-") as directory:
            source = Path(directory) / "lookup.c"
            table = Path(directory) / "table.c"
            library = Path(directory) / "lookup.so"
            source.write_text(
                "#include <stdint.h>\n"
                "typedef uint32_t u32;\n"
                "extern const u32 sfnat_nent, sfnat_ent[][2];\n"
                f"u32 sf_ov_cur = {loaded};\n"
                f"{lookup_source}\n"
            )
            table.write_text(
                "#include <stdint.h>\n"
                f"const uint32_t sfnat_nent = {len(entries)};\n"
                f"const uint32_t sfnat_ent[][2] = {{{rows or '{0, 0}'}}};\n"
            )
            subprocess.run(
                ["cc", "-std=c99", "-O2", "-shared", "-fPIC", "-Wno-int-to-pointer-cast",
                 str(source), str(table), "-o", str(library)],
                check=True,
            )
            lookup = ctypes.CDLL(str(library)).sf_native_of
            lookup.argtypes = [ctypes.c_uint32]
            lookup.restype = ctypes.c_void_p
            # a target with a set number k in its low bits is native only while set k is loaded (sf_ov_cur)
            expected = {key | state: target & ~3 for key, target in entries for state in (0, 1)
                        if not target & 3 or target & 3 == loaded}
            for address in queries:
                with self.subTest(address=f"{address:#010x}"):
                    self.assertEqual(lookup(address), expected.get(address))

    def test_empty_table_misses(self):
        self.check_queries((), (0, 1, 0x081B0100, 0x081B0101, 0xFFFFFFFE, 0xFFFFFFFF))

    def test_singleton_first_key_and_neighbors_in_both_states(self):
        self.check_queries(((0x081B0100, 0x80020004),), range(0x081B00FC, 0x081B0106))

    def test_sorted_table_boundaries_and_gaps_in_both_states(self):
        entries = (
            (0x081B0100, 0x80020100),
            (0x081B0102, 0x80020040),
            (0x081B010C, 0x80020800),
            (0x081B0120, 0x80020080),
        )
        self.check_queries(entries, (0, 1, *range(0x081B00FC, 0x081B0126), 0xFFFFFFFE, 0xFFFFFFFF))

    def test_functions_of_a_set_only_while_it_is_loaded(self):
        entries = (
            (0x081B0100, 0x80020100),
            (0x081B0102, 0x800C0041),
            (0x081B010C, 0x800C0802),
            (0x081B0120, 0x80020080),
        )
        for loaded in (0, 1, 2, 3):
            with self.subTest(loaded=loaded):
                self.check_queries(entries, (0x081B0100, 0x081B0101, 0x081B0102, 0x081B0103, 0x081B010C, 0x081B010D,
                                             0x081B0120, 0x081B0104), loaded)

    def test_top_of_unsigned_address_space(self):
        entries = ((0, 0x80020004), (0x80000000, 0x80020008), (0xFFFFFFFE, 0x8002000C))
        self.check_queries(entries, (0, 1, 2, 3, 0x7FFFFFFE, 0x7FFFFFFF, 0x80000000, 0x80000001,
                                     0xFFFFFFFC, 0xFFFFFFFD, 0xFFFFFFFE, 0xFFFFFFFF))


if __name__ == "__main__":
    unittest.main()
