import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


class ScalarCacheTest(unittest.TestCase):
    def test_offsets_evictions_and_collisions(self):
        cc = shutil.which("cc") or shutil.which("clang")
        if not cc:
            self.skipTest("C compiler required")
        header = Path(__file__).resolve().parents[1] / "stage19" / "ps1rt"
        source = r'''
#include <assert.h>
#include <stdint.h>
typedef uint8_t u8;
typedef uint32_t u32;
static u32 rom[4][1024], reads;
static const u8 *rom_page(u32 pg) { reads++; return (const u8 *)rom[pg]; }
#define B3_SCALAR_SETS 2
#include "b3_scalar.h"
int main(void) {
    for (u32 i=0;i<4;i++) for (u32 j=0;j<1024;j++) rom[i][j] = 0x7f52a419u*(1+i*1024+j);
    const u8 *expected=(const u8*)rom;
    for (u32 i=0;i<16;i++) assert(*b3_scalar_slice(i)==expected[i]);
    assert(reads==1);
    for (u32 j=0;j<4*4096;j+=16) {
        for (u32 i=0;i<16;i++) assert(*b3_scalar_slice(j+i)==expected[j+i]);
    }
    assert(reads==1024);
    assert(*b3_scalar_slice(0)==expected[0] && reads==1025);
    return 0;
}
'''
        with tempfile.TemporaryDirectory() as temp:
            binary = Path(temp) / "scalar-cache"
            subprocess.run([cc, "-std=c11", "-O2", "-Werror", "-I", str(header),
                            "-x", "c", "-", "-o", str(binary)], input=source,
                           text=True, check=True)
            subprocess.run([str(binary)], check=True)
