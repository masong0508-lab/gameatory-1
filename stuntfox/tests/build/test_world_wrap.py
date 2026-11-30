"""Map seams preserve momentum and rebase Payback's collision history."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2] / "src"


def function(source, signature):
    start = source.index(signature)
    opening = source.index("{", start)
    end, depth = opening + 1, 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


HARNESS = r'''
#include <stdint.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "worldwrap.h"
#include "car.h"
FIELDS
static Car car;
static s32 iabs(s32 v) { return v < 0 ? -v : v; }
static int is_vehicle(const u8 *e) { (void)e; return 1; }
PRODUCTION
#define CHECK(c) do { if (!(c)) { fprintf(stderr, "line %d: %s\n", __LINE__, #c); return 1; } } while (0)

static s32 reference(s32 value, int bits)
{
    int64_t lo = (int64_t)WORLD_WRAP_LO << bits;
    int64_t span = (int64_t)WORLD_WRAP_SPAN << bits;
    int64_t rem = ((int64_t)value - lo) % span;
    return (s32)(lo + (rem < 0 ? rem + span : rem));
}

static int axes(void)
{
    const s32 positions[] = {INT_MIN, INT_MAX, -1000000000, 1000000000,
        -1, 0, 2047, 2048, 2049, 129023, 129024, 129025};
    for (int bits = 0; bits <= FX; bits++) {
        for (unsigned i = 0; i < sizeof(positions) / sizeof(*positions); i++) {
            s32 p = world_wrap_axis(positions[i], bits);
            CHECK(p == reference(positions[i], bits));
            CHECK(p >= (WORLD_WRAP_LO << bits) && p < (WORLD_WRAP_HI << bits));
            CHECK(world_wrap_axis(p, bits) == p);
        }
        for (int period = -16; period <= 16; period++) {
            s32 p = (WORLD_WRAP_LO + period * WORLD_WRAP_SPAN + 375) * (1 << bits);
            CHECK(world_wrap_axis(p, bits) == (WORLD_WRAP_LO + 375) * (1 << bits));
        }
    }
    V3 p = world_wrap_point(v3(WORLD_WRAP_HI + 17, -12345, WORLD_WRAP_LO - 35));
    CHECK(p.x == WORLD_WRAP_LO + 17 && p.z == WORLD_WRAP_HI - 35 && p.y == -12345);
    p = world_wrap_delta(v3(WORLD_WRAP_SPAN - 35, 798, -WORLD_WRAP_SPAN + 17));
    CHECK(p.x == -35 && p.z == 17 && p.y == 798);
    CHECK(world_wrap_separation(INT_MAX) >= -WORLD_WRAP_SPAN / 2);
    CHECK(world_wrap_separation(INT_MIN) <= WORLD_WRAP_SPAN / 2);
    return 0;
}

static int momentum(void)
{
    for (int dx = -1; dx <= 1; dx++) for (int dz = -1; dz <= 1; dz++) {
        if (!dx && !dz) continue;
        memset(&car, 0x35, sizeof(car));
        car.b.pos = v3(dx < 0 ? (WORLD_WRAP_LO << FX) - 375 :
                       dx > 0 ? (WORLD_WRAP_HI << FX) + 853 : 64000 << FX,
                       16000 << FX,
                       dz < 0 ? (WORLD_WRAP_LO << FX) - 611 :
                       dz > 0 ? (WORLD_WRAP_HI << FX) + 199 : 54000 << FX);
        car.b.vel = v3(-18177, 281, 23712);
        Car expected = car;
        expected.b.pos.x = reference(car.b.pos.x, FX);
        expected.b.pos.z = reference(car.b.pos.z, FX);
        car_fence();
        CHECK(!memcmp(&car, &expected, sizeof(car)));
    }
    return 0;
}

static int history(void)
{
    union { u32 alignment; u8 bytes[512]; } record, expected;
    memset(&record, 0, sizeof(record));
    u8 *e = record.bytes;
    s32 *w = (s32 *)e;
    w[E_X / 4] = (WORLD_WRAP_HI - 2) * 2;
    w[E_Y / 4] = (WORLD_WRAP_LO + 2) * 2;
    entity_put(e, v3(WORLD_WRAP_HI + 3, 1234, WORLD_WRAP_LO - 7),
               16384, v3(8192, 0, -4096));
    CHECK(w[E_X / 4] == (WORLD_WRAP_LO + 3) * 2);
    CHECK(w[E_Y / 4] == (WORLD_WRAP_HI - 7) * 2);
    CHECK(w[E_PREV1 / 4] == w[E_X / 4] && w[E_PREV2 / 4] == w[E_X / 4]);
    CHECK(w[E_PREV1 / 4 + 1] == w[E_Y / 4] && w[E_PREV2 / 4 + 1] == w[E_Y / 4]);
    CHECK(*(s16 *)(e + E_VX) == 128 && *(s16 *)(e + E_VY) == -64);
    CHECK(*(s16 *)(e + E_HEAD) == 1440);
    s32 previous_x = w[E_X / 4], previous_z = w[E_Y / 4];
    entity_put(e, v3(WORLD_WRAP_LO + 7, 1234, WORLD_WRAP_HI - 9),
               16384, v3(8192, 0, -4096));
    CHECK(w[E_PREV1 / 4] == previous_x && w[E_PREV2 / 4] == previous_x);
    CHECK(w[E_PREV1 / 4 + 1] == previous_z && w[E_PREV2 / 4 + 1] == previous_z);

    memset(&record, 0x35, sizeof(record));
    w[E_X / 4] = WORLD_WRAP_HI * 2 + 17;
    w[E_Y / 4] = WORLD_WRAP_LO * 2 - 35;
    expected = record;
    s32 *q = (s32 *)expected.bytes;
    q[E_X / 4] = q[E_PREV1 / 4] = q[E_PREV2 / 4] = WORLD_WRAP_LO * 2 + 17;
    q[E_Y / 4] = q[E_PREV1 / 4 + 1] = q[E_PREV2 / 4 + 1] = WORLD_WRAP_HI * 2 - 35;
    foot_wrap(e);
    CHECK(!memcmp(&record, &expected, sizeof(record)));
    foot_wrap(e);
    CHECK(!memcmp(&record, &expected, sizeof(record)));
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "axes")) return axes();
    if (!strcmp(argv[1], "momentum")) return momentum();
    if (!strcmp(argv[1], "history")) return history();
    return 2;
}
'''


class WorldWrapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = os.environ.get("HOSTCC") or shutil.which("gcc") or shutil.which("clang")
        if not compiler:
            raise RuntimeError("world wrap tests need a host C compiler")
        cls.directory = tempfile.TemporaryDirectory(prefix="stuntfox-world-wrap-")
        cls.addClassCleanup(cls.directory.cleanup)
        work = Path(cls.directory.name)
        source = (SRC / "merge.c").read_text()
        functions = "\n\n".join(function(source, signature) for signature in (
            "static void car_fence(void)", "static void entity_put(", "static void foot_wrap("))
        program = work / "world_wrap.c"
        program.write_text(HARNESS.replace("FIELDS", "\n".join(re.findall(r"^#define E_.*", source, re.M)))
                           .replace("PRODUCTION", functions))
        cls.binary = work / "world_wrap"
        result = subprocess.run([
            compiler, "-std=c11", "-O1", "-g", "-fwrapv", "-fno-strict-aliasing",
            "-fsanitize=address,undefined", "-fno-sanitize=shift-base", "-fno-sanitize-recover=all",
            "-I", str(SRC), str(program), "-o", str(cls.binary),
        ], capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)

    def run_case(self, name):
        result = subprocess.run([str(self.binary), name], capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_extreme_coordinates_fractional_overshoot_and_periods(self):
        self.run_case("axes")

    def test_every_edge_and_corner_preserves_car_state_except_position(self):
        self.run_case("momentum")

    def test_crossing_rebases_both_history_samples_without_losing_momentum(self):
        self.run_case("history")


if __name__ == "__main__":
    unittest.main()
