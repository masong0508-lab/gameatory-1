"""Keep visible planet limbs when an earlier cut removes a later plane's outliers."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


SRC = Path(__file__).resolve().parents[2] / "src"

HARNESS = r'''
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#define MERGE
#include "render.c"

/* A real renderer pool, placed in host memory instead of GBA EWRAM. The
   linker supplies its end symbol. No clipping or allocation code is mocked. */
u8 __pool_a[65536];
const u32 rtab[2048] = { RTAB };

typedef struct { int n; s16 xy[NPOLYN * 2]; } Result;

static Result draw(const V3 *input, int n, int large)
{
    V3 vertices[NPOLYN];
    u8 codes[NPOLYN];
    Result result = {0};
    memcpy(vertices, input, n * sizeof(*input));
    for (int i = 0; i < n; i++)
        codes[i] = r_ocode(&vertices[i], focal);
    pool_at = __pool_a;
    npoly = nbg = 0;
    if (large)
        r_polyn(vertices, codes, n, 0x101, 1);
    else
        r_poly(vertices, n, 0x101, 0, 1);
    if (npoly) {
        const Poly *p = (const Poly *)__pool_a;
        result.n = p->n;
        memcpy(result.xy, p->xy, 2 * result.n * sizeof(*p->xy));
    }
    return result;
}

static long long area(const Result *p)
{
    long long sum = 0;
    for (int i = 0; i < p->n; i++) {
        int j = i + 1 == p->n ? 0 : i + 1;
        sum += (long long)p->xy[2 * i] * p->xy[2 * j + 1]
             - (long long)p->xy[2 * j] * p->xy[2 * i + 1];
    }
    return sum;
}

static int regression(void)
{
    /* planet.c's actual ten retained limb corners at altitude 8000,
       pitch -34 degrees, roll 8 degrees and focal length 136. The near,
       right and left cuts remove every top-plane outlier; the top cut
       must then be skipped. The visible result has nine vertices. */
    const V3 limb[] = {
        {16013,-3911,1108}, {12174,3167,10707}, {9011,5089,12876},
        {5215,6551,14240}, {1071,7450,14705}, {-3184,7735,14245},
        {-7238,7380,12886}, {-10793,6415,10737}, {6780,-10636,-10670},
        {15119,-6200,-2438}
    };
    focal = 136;
    Result ordinary = draw(limb, 10, 0), large = draw(limb, 10, 1);
    if (ordinary.n != 9 || large.n != 9 || !area(&large)) {
        fprintf(stderr, "visible ground limb: expected 9 vertices, ordinary=%d large=%d\n",
                ordinary.n, large.n);
        return 1;
    }
    return 0;
}

static int inside(void)
{
    const V3 vertices[] = {
        {256,0,2048}, {222,128,2048}, {128,222,2048}, {0,256,2048},
        {-128,222,2048}, {-222,128,2048}, {-256,0,2048}, {-222,-128,2048},
        {-128,-222,2048}, {0,-256,2048}, {128,-222,2048}, {222,-128,2048}
    };
    /* Exact existing 28.4 projection: no clipping changes these corners. */
    const s16 expected[] = {
        2192,1280, 2155,1144, 2056,1045, 1920,1008,
        1784,1045, 1684,1144, 1648,1280, 1684,1416,
        1784,1516, 1920,1552, 2056,1516, 2155,1416
    };
    focal = 136;
    Result result = draw(vertices, 12, 1);
    if (result.n != 12 || memcmp(result.xy, expected, sizeof(expected))) {
        fprintf(stderr, "unclipped limb changed: expected 12 original projected corners, got %d\n", result.n);
        return 1;
    }
    return 0;
}

static unsigned seed = 0x51a71e;
static unsigned random_word(void)
{
    seed = seed * 1664525u + 1013904223u;
    return seed;
}

static int sweep(void)
{
    int visible = 0, clipped = 0;
    for (int sample = 0; sample < 4096; sample++) {
        /* Convex rings at reproducible camera angles, positions and scales.
           Ten inputs leave room for all five cuts in ordinary r_poly. */
        double pitch = (int)(random_word() % 36000) * (3.141592653589793 / 18000.0);
        double roll = (int)(random_word() % 36000) * (3.141592653589793 / 18000.0);
        double cp = cos(pitch), sp = sin(pitch), cr = cos(roll), sr = sin(roll);
        int cx = (int)(random_word() % 30001) - 15000;
        int cy = (int)(random_word() % 30001) - 15000;
        int cz = (int)(random_word() % 20001) - 2000;
        int radius = 1000 + (int)(random_word() % 14000);
        V3 vertices[10];
        focal = sample & 1 ? 136 : 176;
        int any = 0;
        for (int i = 0; i < 10; i++) {
            double a = i * (2 * 3.141592653589793 / 10), x = radius * cos(a), y = radius * sin(a);
            vertices[i] = v3(cx + (int)lround(cr * x - sr * cp * y),
                             cy + (int)lround(sr * x + cr * cp * y),
                             cz + (int)lround(sp * y));
            any |= r_ocode(&vertices[i], focal);
        }
        Result ordinary = draw(vertices, 10, 0), large = draw(vertices, 10, 1);
        if (!!ordinary.n != !!large.n) {
            fprintf(stderr, "angle sample %d: ordinary=%d large=%d outcodes=%d\n",
                    sample, ordinary.n, large.n, any);
            return 1;
        }
        if (large.n) {
            visible++;
            clipped += !!any;
            long long a = area(&ordinary), b = area(&large);
            /* Ignore subpixel slivers: the two existing projection paths
               intentionally use different reciprocal precision. */
            if (llabs(a) > 4096 && llabs(b) > 4096 && (a < 0) != (b < 0)) {
                fprintf(stderr, "angle sample %d reversed the visible limb winding\n", sample);
                return 1;
            }
            for (int i = 0; i < large.n; i++) {
                if (large.xy[2*i] < 0 || large.xy[2*i] > 3840 ||
                    large.xy[2*i+1] < 0 || large.xy[2*i+1] > 2560) {
                    fprintf(stderr, "angle sample %d escaped the screen bounds\n", sample);
                    return 1;
                }
            }
        }
    }
    if (visible < 1000 || clipped < 1000) {
        fprintf(stderr, "insufficient visible/clipped angle coverage: %d/%d\n", visible, clipped);
        return 1;
    }
    printf("4096 angle cases: %d visible, %d clipped\n", visible, clipped);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (!strcmp(argv[1], "regression")) return regression();
    if (!strcmp(argv[1], "inside")) return inside();
    if (!strcmp(argv[1], "sweep")) return sweep();
    return 2;
}
'''


class PlanetClippingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        compiler = os.environ.get("HOSTCC", "cc")
        if not shutil.which(compiler):
            raise unittest.SkipTest("requires a host C compiler")
        cls.directory = tempfile.TemporaryDirectory(prefix="stuntfox-planet-clipping-")
        cls.addClassCleanup(cls.directory.cleanup)
        work = Path(cls.directory.name)
        program = work / "planet_clipping.c"
        # The production reciprocal table's documented, ROM-free definition.
        table = ",".join(str(0x80000000 // (2048 + i)) + "u" for i in range(2048))
        program.write_text(HARNESS.replace("RTAB", table))
        cls.binary = work / "planet_clipping"
        build = subprocess.run([
            compiler, "-std=gnu11", "-O2", "-ffunction-sections", "-fdata-sections",
            "-Wno-attributes", "-Wno-pointer-to-int-cast", "-Wno-int-to-pointer-cast",
            "-I", str(SRC), str(program), "-Wl,--gc-sections",
            "-Wl,--defsym=__pool_a_end=__pool_a+65536", "-lm", "-o", str(cls.binary),
        ], capture_output=True, text=True)
        if build.returncode:
            raise AssertionError(build.stdout + build.stderr)

    def run_case(self, name):
        result = subprocess.run([str(self.binary), name], capture_output=True,
                                text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_later_plane_becomes_fully_inside_after_earlier_cuts(self):
        self.run_case("regression")

    def test_fully_inside_limb_keeps_coordinates_and_winding(self):
        self.run_case("inside")

    def test_camera_angle_sweep_matches_ordinary_polygon_visibility(self):
        self.run_case("sweep")


if __name__ == "__main__":
    unittest.main()
