"""The traffic chooser must not rescan a city on each draw at clock wrap."""
import unittest
from test_clock_and_sky import run_c, SRC


class FillerClockTests(unittest.TestCase):
    def test_wrapped_clock_does_not_invalidate_cached_grid(self):
        source = (SRC / 'merge.c').read_text()
        start = source.index('static u32 filler_corner, filler_clock;')
        end = source.index('/* Payback reads the keypad', start)
        run_c(r'''
#include <assert.h>
#include "clockwrap.h"
#define CITY 128
#define PICK_X 0x0803cf6e
#define PICK_Y 0x0803cf78
static u32 grid[CITY * CITY], clock_now;
static unsigned reads;
static const u32 *read_grid(void) { ++reads; return grid; }
#define PB_GRID read_grid()
#define PB_LEVEL_CLOCK clock_now
static int PB_RAND(int n) { return n - 1; }
''' + source[start:end] + r'''
int main(void) {
    /* A cold cache must scan even when the corner and clock are zero. */
    grid[10 * CITY + 12] = 1;
    assert(sf_pick_rand(32) == 31);
    assert(filler_box[0] == 10 && filler_box[2] == 12);
    /* Re-enter near rollover by changing the corner. */
    clock_now = 0xfffffffeu;
    grid[0] = 1;
    sf_pick_rand(32);
    clock_now = 0xffffffffu;
    unsigned before = reads;
    for (int i = 0; i < 32; ++i) assert(sf_pick_rand(32) == 31);
    assert(reads - before == 32);
    clock_now = 0;
    before = reads;
    for (int i = 0; i < 32; ++i) sf_pick_rand(32);
    assert(reads - before == 32);
    /* A genuine backward restart with the same corner must rescan. */
    clock_now = 100;
    sf_pick_rand(32);
    clock_now = 0;
    before = reads;
    sf_pick_rand(32);
    assert(reads - before == 2);
    /* A different first column still triggers a fresh scan. */
    grid[0] = 2;
    before = reads;
    sf_pick_rand(32);
    assert(reads - before == 2);
    return 0;
}
''')


if __name__ == '__main__':
    unittest.main()
