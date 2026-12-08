"""Regress modular clock resets and merged waterfront background colors."""
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2] / 'src'


def run_c(code):
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / 'test.c'
        exe = Path(tmp) / 'test'
        source.write_text(code)
        subprocess.run([os.environ.get('HOSTCC', 'cc'), '-std=c99', '-O2',
                        '-I', str(SRC), str(source), '-o', str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


class ClockAndSkyTests(unittest.TestCase):
    def test_clock_wrap_and_restart_are_distinct(self):
        run_c(r'''
#include <assert.h>
#include "clockwrap.h"
int main(void) {
    assert(!sf_clock_backwards(0u, 0u));
    assert(!sf_clock_backwards(100u, 107u));
    assert(sf_clock_backwards(1000u, 0u));
    assert(sf_clock_backwards(100u, 99u));
    assert(!sf_clock_backwards(0xffffffffu, 0u));
    assert(!sf_clock_backwards(0xfffffff0u, 0x12u));
    for (u32 i = 0; i < 360; ++i) {
        u32 start = 0xffffffb0u, deadline = start + 180u;
        assert(sf_deadline_pending(start + i, deadline) == (i < 180));
        assert(sf_deadline_pending(1000u + i, 1180u) == (i < 180));
    }
    return 0;
}
''')

    def test_production_sky_submission_has_blue_water_fallback(self):
        source = (SRC / 'space.c').read_text()
        declarations = '\n'.join(re.search(r'^static const u8 ' + name + r'\b[^;]*;', source, re.M).group()
                                 for name in ('sky_ramp', 'sky_day', 'sea_ramp', 'sky_night'))
        start = source.index('void sky_draw(s32 alt)')
        end, depth = source.index('{', start) + 1, 1
        while depth:
            depth += (source[end] == '{') - (source[end] == '}')
            end += 1
        run_c(r'''
#include <assert.h>
#include "gba.h"
#define MERGE
static int sky_step = -1, sky_pending = -1, planet, calls, by_night;
static u8 pl_night;                 /* (planet.c: the planet's air ring by night) */
#define NIGHT_SKY by_night
static int pl_begin(s32 alt) { (void)alt; assert(pl_night == by_night); return planet; }
static void r_sky(const u16 *c, const s32 *b, int n, int drawn) {
    const u16 sea[] = {0x100|194, 0x100|195, 0x100|197, 0x100|198};
    /* by night (Corona City): black overhead to a deep blue at the horizon, and the sea the black of its night water */
    const u16 sea_dark[] = {0x100|243, 0x100|244, 0x100|245, 0x100|246};
    const u16 sky_dark[] = {0x100|246, 0x100|243, 0x100|206, 0x100|205, 0x100|203};
    assert(n == 9 && drawn == 9);
    assert(b[4] == 0 && b[7] == -3000);
    for (int i = 0; i < 4; i++) assert(c[5+i] == (by_night ? sea_dark : sea)[i]);
    if (sky_step == 0) for (int i = 0; i < 5; i++) assert(c[i] == (by_night ? sky_dark[i] : (0x100 | (198-i))));
    calls++;
}
static void pl_draw(const u16 *c, const s32 *b) {
    assert(planet && b[4] == 0);
    if (sky_step == 16) assert(c[0] == (0x100|246));
    calls++;
}
''' + declarations + '\n' + source[start:end] + r'''
int main(void) {
    sky_draw(-100); sky_draw(0); sky_draw(2500);
    planet = 1; sky_draw(34000);
    assert(sky_step == 16);
    planet = 0; sky_draw(0);
    assert(sky_step == 0 && calls == 5);
    by_night = 1; sky_draw(0); sky_draw(2500);
    planet = 1; sky_draw(34000);
    assert(sky_step == 16 && calls == 8);
    return 0;
}
''')

    @unittest.skipUnless(os.environ.get('PAYBACK_ROM'), 'requires owner ROM')
    def test_owner_palette_water_fallback_matches_reflection(self):
        rom = Path(os.environ['PAYBACK_ROM']).read_bytes()
        colors = [(v >> 10 & 31, v >> 5 & 31, v & 31)
                  for v in struct.unpack_from('<256H', rom, 0x6367a8)]
        water = rom[0x2f6de8:0x2f6de8 + 240 * 162]
        mean = [sum(colors[p][k] for p in water) / len(water) for k in range(3)]
        for i in (194, 195, 197, 198):
            r, g, b = colors[i]
            self.assertGreater(b, r)
            self.assertGreater(b, g)
        self.assertLess(sum((a-b)**2 for a,b in zip(colors[198], mean)), 1)

    @unittest.skipUnless(os.environ.get('PAYBACK_ROM'), 'requires owner ROM')
    def test_owner_night_palette_sea_is_the_night_reflection(self):
        # By night (Corona City) the water shows Payback's second reflection, a black starry sky:
        # the night's sea bands (space.c sea_night: 243 .. 246) are as dark.
        rom = Path(os.environ['PAYBACK_ROM']).read_bytes()
        colors = [(v >> 10 & 31, v >> 5 & 31, v & 31)
                  for v in struct.unpack_from('<256H', rom, 0x636ba8)]
        water = rom[0x2f6de8 + 240 * 162:0x2f6de8 + 2 * 240 * 162]
        mean = [sum(colors[p][k] for p in water) / len(water) for k in range(3)]
        for i in (243, 244, 245, 246):
            self.assertLessEqual(max(colors[i]), 3)
        self.assertLess(sum((a-b)**2 for a,b in zip(colors[246], mean)), 2)
