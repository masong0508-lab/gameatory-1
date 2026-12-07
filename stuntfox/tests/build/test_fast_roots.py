"""fx.c's square root and vnorm's reciprocal by table give exactly what the bit-by-bit root and the division gave."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SRC = Path(__file__).resolve().parents[2] / "src"

HARNESS = r'''
#include <stdio.h>
#include "fx.c"

static u32 root_ref(u32 v)
{
    u32 r = 0, b = 1u << 30;
    while (b > v) b >>= 2;
    while (b) {
        if (v >= r + b) { v -= r + b; r = (r >> 1) + b; }
        else r >>= 1;
        b >>= 2;
    }
    return r;
}

/* vnorm as it was: the root bit by bit, the reciprocal by dividing */
static V3 vnorm_ref(V3 v)
{
    int s = 0;
    s32 m = iabs(v.x) | iabs(v.y) | iabs(v.z);
    if (!m) return v3(0, ONE, 0);
    while (m >= 16384) m >>= 1, s++;
    while (m < 4096) m <<= 1, s--;
    v = s >= 0 ? vshr(v, s) : v3(v.x << -s, v.y << -s, v.z << -s);
    s32 l = (s32)root_ref((u32)(v.x * v.x + v.y * v.y + v.z * v.z));
    u32 r = (1u << 30) / (u32)l;
    return v3(ndiv(v.x, r, l), ndiv(v.y, r, l), ndiv(v.z, r, l));
}

static unsigned long cases;

static int root(u32 v)
{
    cases++;
    if (isqrt(v) == root_ref(v)) return 0;
    fprintf(stderr, "isqrt(%u) = %u, expected %u\n", v, isqrt(v), root_ref(v));
    return 1;
}

static u32 seed = 0x2545f491;
static u32 word(void) { seed = seed * 1664525u + 1013904223u; return seed; }

int main(void)
{
    /* around every whole root the table path gives (2^12 .. 2^15) and every line of the table (2^22 apart at the
       top, 2^18 at the bottom), then a fine comb through all of 2^24 .. 2^30 and both ends of it */
    for (u32 r = 4095; r <= 32768; r++)
        for (int d = -2; d <= 2; d++)
            if (root(r * r + d)) return 1;
    for (u32 t = 1u << 18; t < 1u << 30; t += 1u << 18)
        for (int d = -3; d <= 3; d++)
            if (root(t + d)) return 1;
    for (u32 v = 1u << 24; v < 1u << 30; v += 97)
        if (root(v)) return 1;
    for (u32 v = 0; v < 1u << 20; v++)
        if (root(v) || root(~v)) return 1;
    /* every divisor the reciprocal takes, and the ones it hands back to the division */
    for (u32 l = 1; l < 1u << 16; l++, cases++)
        if (recip30(l) != (1u << 30) / l) {
            fprintf(stderr, "recip30(%u) = %u, expected %u\n", l, recip30(l), (1u << 30) / l);
            return 1;
        }
    /* vnorm itself, on vectors of every size and direction */
    for (u32 i = 0; i < (1u << 21); i++, cases++) {
        int sh = word() % 18;
        V3 v = v3((s32)word() >> (14 + sh), (s32)word() >> (14 + sh), (s32)word() >> (14 + sh));
        V3 a = vnorm(v), b = vnorm_ref(v);
        if (a.x != b.x || a.y != b.y || a.z != b.z) {
            fprintf(stderr, "vnorm(%d, %d, %d) differs\n", v.x, v.y, v.z);
            return 1;
        }
    }
    printf("%lu exact\n", cases);
    return 0;
}
'''


class FastRootTests(unittest.TestCase):
    def test_root_and_reciprocal_match_the_slow_ones(self):
        compiler = os.environ.get("HOSTCC", "cc")
        if not shutil.which(compiler):
            raise unittest.SkipTest("requires a host C compiler")
        with tempfile.TemporaryDirectory(prefix="stuntfox-fast-roots-") as work:
            program, binary = Path(work) / "roots.c", Path(work) / "roots"
            program.write_text(HARNESS)
            build = subprocess.run([compiler, "-std=gnu11", "-O2", "-fwrapv", "-Wno-unused-function",
                                    "-ffunction-sections", "-fdata-sections", "-I", str(SRC), str(program),
                                    "-Wl,--gc-sections", "-o", str(binary)], capture_output=True, text=True)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn(" exact", run.stdout)


if __name__ == "__main__":
    unittest.main()
