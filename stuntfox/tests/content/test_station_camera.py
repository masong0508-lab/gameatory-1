"""The fast station camera must be bit-exact with the original production math."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from common import HOSTCC, needs_cc

ROOT = Path(__file__).resolve().parents[2]


class StationCameraTest(unittest.TestCase):
    @needs_cc
    def test_fast_and_fallback_bases(self):
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / 'camera.c'
            exe = Path(temp) / 'camera'
            src.write_text(r'''#include <assert.h>
#include <string.h>
#include "station_camera.h"
int main(void) {
    for (int dy = -800; dy <= 800; ++dy)
        for (int dz = 0; dz <= 1400; dz += 10) {
            M3 old, now;
            old.f = v3(0, dy, dz); old.u = v3(0, ONE, 0);
            morth(&old); st_camera_basis(&now, dy, dz);
            assert(!memcmp(&old, &now, sizeof(M3)));
        }
    return 0;
}
''')
            subprocess.run([HOSTCC, '-O2', '-ffunction-sections', '-fdata-sections',
                            '-Wl,--gc-sections', '-I', str(ROOT/'src'), str(src),
                            str(ROOT/'src/fx.c'), '-o', str(exe)], check=True)
            subprocess.run([str(exe)], check=True, timeout=30)
