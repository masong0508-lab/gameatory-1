"""The shared clipping quotient is exact at normalized-distance boundaries."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SRC = Path(__file__).resolve().parents[2] / "src"

HARNESS = r'''
#include <stdio.h>
#include <stdint.h>
#include "render.h"

const u32 rtab[2048] = { RTAB };
static u32 seed = 0x57c19a3d;
static u32 random_word(void)
{
    seed = seed * 1664525u + 1013904223u;
    return seed;
}

static int check(u32 n, u32 d)
{
    u32 expected = (u32)(((uint64_t)n << 12) / d);
    u32 actual = r_cut12(n, d);
    if (actual == expected) return 0;
    fprintf(stderr, "%u / %u: clipping fraction %u, expected %u\n", n, d, actual, expected);
    return 1;
}

int main(void)
{
    unsigned long cases = 0;
    /* Exhaustive small denominators exercise left normalization, including
       the smallest nonzero divisor and both endpoint fractions. */
    for (u32 d = 1; d <= 2048; d++)
        for (u32 n = 0; n <= d; n++, cases++)
            if (check(n, d)) return 1;
    /* Every legal denominator, through 2^19-1, at the endpoint and midpoint
       boundaries. Neither the shifted numerator nor correction products may
       overflow. XPT can reach 524287 when a negative odd distance rounds
       down while its absolute-value normalization mask rounds down too. */
    for (u32 d = 1; d < (1u << 19); d++) {
        const u32 ns[] = {0, 1, d / 2, d - 1, d};
        for (unsigned i = 0; i < sizeof(ns) / sizeof(ns[0]); i++, cases++)
            if (check(ns[i], d)) return 1;
    }
    if (check(262144, 524287)) return 1;  /* XPT's -524287/+524287 after one shift */
    cases++;
    /* Independent signed-plane magnitudes reproduce the legal arguments of
       both the terrain and camera-space cutters, with a deterministic seed. */
    for (u32 i = 0; i < (1u << 22); i++) {
        u32 a = random_word() % 262144, b = random_word() % 262144;
        if (a + b) {
            if (check(a, a + b)) return 1;
            cases++;
        }
    }
    printf("%lu exact clipping fractions\n", cases);
    return 0;
}
'''


class ClipFractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = os.environ.get("HOSTCC", "cc")
        if not shutil.which(compiler):
            raise unittest.SkipTest("requires a host C compiler")
        cls.directory = tempfile.TemporaryDirectory(prefix="stuntfox-clip-fraction-")
        cls.addClassCleanup(cls.directory.cleanup)
        work = Path(cls.directory.name)
        program = work / "fraction.c"
        reciprocal = ",".join(str(0x80000000 // (2048 + i)) + "u" for i in range(2048))
        program.write_text(HARNESS.replace("RTAB", reciprocal))
        cls.binaries = {}
        for name, defines in (("reciprocal", []), ("ps1_division", ["-DPS1"])):
            binary = work / name
            # Separate translation units prove the shared header and external
            # linkage as well as the arithmetic; dead game code is discarded.
            build = subprocess.run([
                compiler, "-std=gnu11", "-O2", "-DMERGE", *defines,
                "-ffunction-sections", "-fdata-sections", "-Wno-attributes",
                "-Wno-pointer-to-int-cast", "-Wno-int-to-pointer-cast",
                "-I", str(SRC), str(program), str(SRC / "render.c"),
                "-Wl,--gc-sections", "-o", str(binary),
            ], capture_output=True, text=True)
            if build.returncode:
                raise AssertionError(build.stdout + build.stderr)
            cls.binaries[name] = binary

    def check_platform(self, name):
        result = subprocess.run([str(self.binaries[name])], capture_output=True,
                                text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("8915964 exact clipping fractions", result.stdout)

    def test_gba_reciprocal_matches_integer_division(self):
        self.check_platform("reciprocal")

    def test_ps1_native_division_matches_integer_division(self):
        self.check_platform("ps1_division")


if __name__ == "__main__":
    unittest.main()
