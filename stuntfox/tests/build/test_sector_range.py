"""Check the renderer's sector range against the original per-sector visibility rule."""
import subprocess
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / 'src'


class SectorRangeTests(unittest.TestCase):
    def test_inclusive_edges_and_off_map_cameras(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            program = work / 'range.c'
            program.write_text(r'''
#include <stdio.h>
#include "citydraw.c"

int main(void)
{
    const int reaches[] = {-4095, -1, 0, 1, 4095, 4096, 4097,
                           6144, 8191, 8192, 8193, 12288, 28672};
    for (unsigned r = 0; r < sizeof(reaches) / sizeof(reaches[0]); r++) {
        int reach = reaches[r];
        for (int pos = -32768; pos <= CITY * CELL + 32768; pos++) {
            int first, last;
            sector_range(pos, reach, &first, &last);
            if (first <= last && (first < 0 || last >= CITY / 8)) return 1;
            for (int s = 0; s < CITY / 8; s++) {
                int offset = (s * 8 + 4) * CELL - pos;
                int wanted = offset >= -reach && offset <= reach;
                if (wanted != (first <= s && s <= last)) {
                    fprintf(stderr, "sector %d pos %d reach %d range %d..%d\n",
                            s, pos, reach, first, last);
                    return 1;
                }
            }
        }
    }
    return 0;
}
''')
            binary = work / 'range'
            subprocess.run(['cc', '-O2', '-ffunction-sections', '-fdata-sections',
                            '-I', str(SRC), str(program), '-Wl,--gc-sections',
                            '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True)
