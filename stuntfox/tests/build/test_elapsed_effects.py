"""Batched on-foot effects must reach the same state as single 60 Hz updates."""
from pathlib import Path
import subprocess
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2] / 'src'


class ElapsedEffectTest(unittest.TestCase):
    def test_shots_and_booms_expire_at_the_original_tick(self):
        with tempfile.TemporaryDirectory() as tmp:
            program = Path(tmp) / 'effects.c'
            program.write_text(r'''
#include "spacegame.c"

int main(void)
{
    const int life[] = {0, 1, 2, 7, 50, 150};
    const int periods[] = {0, 1, 2, 8, 12, 24, 48, 60};
    for (unsigned l = 0; l < sizeof life / sizeof *life; l++)
        for (unsigned t = 0; t < sizeof periods / sizeof *periods; t++) {
            for (int k = 0; k <= SPARK; k++) {
                shots[0].p = v3(13, -27, 45);
                shots[0].life = life[l];
                shots[0].vx = 6; shots[0].vy = -7; shots[0].vz = 2;
                booms[0].big = k;
                booms[0].t = life[l] ? 1 : 0;
                int age = booms[0].t, remaining = life[l], moves = 0;
                for (int i = 0; i < periods[t]; i++) {
                    if (remaining && --remaining) moves++;
                    int expiry = k == SPARK ? 12 : k == 2 || k >= 4 ? 48 : 24;
                    if (age && ++age > expiry) age = 0;
                }
                sg_fx_tick(periods[t]);
                if (booms[0].t != age || shots[0].life != remaining ||
                    shots[0].p.x != 13 + 6*moves || shots[0].p.y != -27 - 7*moves ||
                    shots[0].p.z != 45 + 2*moves) return 1;
            }
        }
    return 0;
}
''')
            binary = Path(tmp) / 'effects'
            subprocess.run(['cc', '-DMERGE', '-O0', '-ffunction-sections', '-fdata-sections',
                            '-I', str(SRC), str(program), '-Wl,--gc-sections',
                            '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)
