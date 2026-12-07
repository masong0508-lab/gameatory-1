"""ROM-free tests of the second-level ROM page store (stage19/ps1rt/b3_spu_cache.h) and its MIPS-I compile gate.

The SPU tier's DMA is replaced by a host stand-in (B3_SPU_DEVICE), the VRAM tier's transfer by a function of the test, and whether a page
sits in a RAM frame (B3_L2_RESIDENT) by an array the test sets; like rt.c's pool_set and pool_drop, the test calls b3_l2_res after it
changes a page's entry."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
HEADER = ROOT / "stage19" / "ps1rt" / "b3_spu_cache.h"

PRELUDE = r'''
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
#include <assert.h>
#include <string.h>
static u8 spu_bank[127][4096];
static int spu_fail;
static int spu_dev(u32 slot, u8 *p, int write) {
    assert(slot < 127);
    if (spu_fail) return 0;
    if (write) memcpy(spu_bank[slot], p, 4096); else memcpy(p, spu_bank[slot], 4096);
    return 1;
}
#define B3_SPU_DEVICE spu_dev
static u8 res[4096];
#define B3_L2_RESIDENT(pg) (res[(pg)] != 0)
static u32 bounce[1024];
#define B3_L2_BOUNCE ((u8 *)bounce)
#include "b3_spu_cache.h"
static u32 buf[1024], out[1024];
static void fill(u32 pg) { for (u32 k = 0; k < 1024; k++) buf[k] = pg * 0x9e3779b9u + k * 0x85ebca6bu; }
static int same(u32 pg) { fill(pg); return !memcmp(out, buf, 4096); }
#define SLOT(pg) (b3_pg_slot[(pg)] - 1u)
'''

VRAM = r'''
static u16 occupied[512][1024];
static u32 vram_bank[112][1024];
static int b3_vram_transfer(u32 s, u8 *p, int write) {
    assert(s < 112);
    if (write) memcpy(vram_bank[s], p, 4096); else memcpy(p, vram_bank[s], 4096);
    return 1;
}
#define FAST(s) ((s) - B3_FAST_LO < B3_FAST_N)
'''


class SpuCacheTest(unittest.TestCase):
    def run_policy(self, body, flags=()):
        cc = shutil.which("cc") or shutil.which("clang")
        if not cc:
            self.skipTest("host C compiler unavailable")
        with tempfile.TemporaryDirectory() as d:
            src = pathlib.Path(d) / "test.c"
            exe = src.with_suffix("")
            src.write_text(PRELUDE + body)
            subprocess.run([cc, *flags, "-std=c99", "-O2", "-Wno-int-to-pointer-cast", "-Wno-pointer-to-int-cast",
                            "-I", str(HEADER.parent), str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_one_tier_keeps_copies_and_gives_up_the_oldest(self):
        self.run_policy(r'''
            int main(void) {
                assert(B3_BACK_N == 127 && B3_FAST_N == 0);
                for (u32 pg = 0; pg < 127; pg++) { fill(pg); b3_spu_store(pg, (u8 *)buf, 4095); }
                assert(b3_spu_writes == 127 && b3_l2_lost == 0);
                for (u32 pg = 0; pg < 127; pg++) assert(b3_pg_slot[pg] && b3_spu_owner[SLOT(pg)] == pg + 1);
                /* a page that leaves RAM again keeps its copy: no write, and the copy counts as used now */
                fill(5); b3_spu_store(5, (u8 *)buf, 4095);
                assert(b3_spu_writes == 127 && b3_l2_kept == 1);
                /* a page that comes back gets its bytes and the copy stays */
                assert(b3_spu_restore(7, (u8 *)out) && same(7) && b3_pg_slot[7] && b3_spu_hits == 1);
                /* the store is full: the copy of a page that sits in RAM goes first, and it is no loss */
                res[7] = 1; b3_l2_res(7); fill(200); b3_spu_store(200, (u8 *)buf, 4095);
                assert(!b3_pg_slot[7] && b3_pg_slot[200] && b3_l2_lost == 0);
                /* then the only copy that left RAM longest ago: page 0 (page 5 left again later) */
                fill(201); b3_spu_store(201, (u8 *)buf, 4095);
                assert(!b3_pg_slot[0] && b3_pg_slot[5] && b3_pg_slot[201] && b3_l2_lost == 1);
                /* never the copy of the page that comes into the frame next */
                fill(202); b3_spu_store(202, (u8 *)buf, 1);
                assert(b3_pg_slot[1] && !b3_pg_slot[2] && b3_l2_lost == 2);
                /* the page wanted next is not stored in its own place */
                fill(203); b3_spu_store(203, (u8 *)buf, 203); assert(!b3_pg_slot[203]);
                /* a copy that fails its check turns the device off and forgets every copy */
                spu_bank[SLOT(3)][32] ^= 1;
                assert(!b3_spu_restore(3, (u8 *)out) && b3_spu_errors == 1 && b3_spu_disabled);
                for (u32 pg = 0; pg < 4096; pg++) assert(!b3_pg_slot[pg]);
                fill(9); b3_spu_store(9, (u8 *)buf, 4095); assert(!b3_pg_slot[9]);
                return 0;
            }
        ''')

    def test_failed_transfer_turns_the_tier_off(self):
        self.run_policy(r'''
            int main(void) {
                fill(4); b3_spu_store(4, (u8 *)buf, 4095); assert(b3_pg_slot[4]);
                spu_fail = 1;
                assert(!b3_spu_restore(4, (u8 *)out) && b3_spu_disabled && !b3_pg_slot[4]);
                return 0;
            }
        ''')

    def test_vram_strips_and_raw_page_round_trip(self):
        # The regular renderer's seven world texture pages are available only in the sf3stub build. The persistent VRAM layout test proves
        # that these page rectangles exclude every display, palette and PPU region.
        for gpu_first in (False, True):
            flags = ["-DB3_VRAM_CACHE"] + (["-DB3_VRAM_FIRST"] if gpu_first else [])
            with self.subTest(gpu_first=gpu_first):
                self.run_policy(VRAM + r'''
                    int main(void) {
                        assert(B3_BACK_N == 239 && B3_FAST_N == 112);
                        for (u32 s = 0; s < 112; s++) {
                            u32 xy = b3_vram_xy(s), x = xy & 65535u, y = xy >> 16;
                            assert(x >= 320 && x + 128 <= (y >= 256 ? 576 : 960));
                            assert(y + 16 <= 512);
                            for (u32 j = y; j < y + 16; j++)
                                for (u32 k = x; k < x + 128; k++) assert(!occupied[j][k]++);
                            fill(s); assert(b3_spu_copy(B3_FAST_LO + s, (u8 *)buf, 1));
                            memset(out, 0, sizeof out); assert(b3_spu_copy(B3_FAST_LO + s, (u8 *)out, 0) && same(s));
                        }
                        /* a strip whose copy fails its check turns the VRAM tier off, not the SPU's */
                        fill(70); b3_spu_store(70, (u8 *)buf, 4095); assert(FAST(SLOT(70)));
                        vram_bank[SLOT(70) - B3_FAST_LO][8] ^= 0x80001001u;
                        assert(!b3_spu_restore(70, (u8 *)out) && b3_spu_errors == 1 && b3_vram_disabled && !b3_spu_disabled);
                        fill(71); b3_spu_store(71, (u8 *)buf, 4095); assert(b3_pg_slot[71] && !FAST(SLOT(71)));
                        return 0;
                    }
                ''', flags)

    def test_two_tiers_move_only_copies_down(self):
        for gpu_first in (False, True):
            flags = ["-DB3_VRAM_CACHE"] + (["-DB3_VRAM_FIRST"] if gpu_first else [])
            with self.subTest(gpu_first=gpu_first):
                self.run_policy(VRAM + r'''
                    int main(void) {
                        /* new copies go to the fast tier while it has room */
                        for (u32 pg = 0; pg < 112; pg++) { fill(pg); b3_spu_store(pg, (u8 *)buf, 4095); assert(FAST(SLOT(pg))); }
                        /* the fast tier is full: its oldest only copy (page 0) moves to the slow tier first */
                        fill(112); b3_spu_store(112, (u8 *)buf, 4095);
                        assert(FAST(SLOT(112)) && b3_pg_slot[0] && !FAST(SLOT(0)) && b3_l2_moved == 1 && b3_l2_lost == 0);
                        /* the moved copy reads back from the slow tier with the same bytes */
                        assert(b3_spu_restore(0, (u8 *)out) && same(0) && b3_l2_slow == 1 && b3_pg_slot[0]);
                        /* with a cheaper slot in the fast tier (the copy of a page in RAM), a page read from the slow tier gives its slot up:
                           it is written to the fast tier when it leaves RAM again */
                        res[5] = 1; b3_l2_res(5);
                        assert(b3_spu_restore(0, (u8 *)out) && same(0) && b3_l2_slow == 2 && !b3_pg_slot[0]);
                        res[0] = 1; b3_l2_res(0); fill(0); b3_spu_store(0, (u8 *)buf, 4095);
                        assert(b3_pg_slot[0] && FAST(SLOT(0)) && !b3_pg_slot[5]);
                        return 0;
                    }
                ''', flags)

    def test_lists_choose_as_a_full_scan(self):
        """b3_l2_oldest takes the first slot of its lists; on random page traffic (frames given up with and without a copy, touches)
        it must name the slot that comparing every slot names (the rule before the lists)."""
        for gpu_first in (False, True):
            flags = ["-DB3_VRAM_CACHE"] + (["-DB3_VRAM_FIRST"] if gpu_first else [])
            with self.subTest(gpu_first=gpu_first):
                self.run_policy(VRAM + r'''
                    static u32 scan(u32 lo, u32 n, u32 wanted) {
                        u32 best = B3_BACK_N, age = 0;
                        for (u32 s = lo; s < lo + n; s++) {
                            u32 o = b3_spu_owner[s];
                            if (!o) return s;
                            if (o == wanted + 1) continue;
                            u32 a = b3_l2_now - b3_l2_used[s];
                            if (res[o - 1]) a |= 0x80000000u;
                            if (best == B3_BACK_N || a > age) { best = s; age = a; }
                        }
                        return best;
                    }
                    static u32 rnd = 1;
                    static u32 R(void) { rnd = rnd * 1103515245u + 12345u; return rnd >> 8; }
                    static u16 fr[80];
                    int main(void) {
                        u32 hand = 0, checks = 0;
                        for (u32 i = 0; i < 60000; i++) {
                            u32 pg = R() % 1000 < 600 ? R() % 150 : R() % 700;
                            if (R() % 400 == 0) b3_l2_touch(R() % 700);
                            if (R() % 200 == 0) { u32 g = R() % 80; if (fr[g]) { u32 q = fr[g] - 1; fr[g] = 0; res[q] = 0; b3_l2_res(q); } }
                            if (res[pg]) continue;
                            u32 f = hand; hand = (hand + 1) % 80;
                            assert(b3_l2_oldest(B3_FAST_LO, B3_FAST_N, pg) == scan(B3_FAST_LO, B3_FAST_N, pg));
                            assert(b3_l2_oldest(B3_SLOW_LO, B3_SPU_N, pg) == scan(B3_SLOW_LO, B3_SPU_N, pg));
                            checks++;
                            if (fr[f]) { u32 q = fr[f] - 1; fill(q); b3_spu_store(q, (u8 *)buf, pg); res[q] = 0; b3_l2_res(q); }
                            if (b3_spu_restore(pg, (u8 *)out)) assert(same(pg));
                            fr[f] = pg + 1; res[pg] = 1; b3_l2_res(pg);
                        }
                        assert(checks > 20000 && b3_l2_moved > 1000 && b3_l2_lost > 1000 && b3_l2_slow > 1000 && !b3_spu_errors);
                        return 0;
                    }
                ''', flags)

    def test_mips_compile(self):
        cc = shutil.which("clang")
        if not cc:
            self.skipTest("clang unavailable")
        targets = subprocess.run([cc, "--print-targets"], capture_output=True, text=True)
        if "mips" not in targets.stdout:
            self.skipTest("MIPS target unavailable")
        with tempfile.TemporaryDirectory() as d:
            p = pathlib.Path(d)
            c = p / "test.c"
            c.write_text('typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;\n'
                         'static u32 bounce[1024];\n#define B3_L2_BOUNCE ((u8 *)bounce)\n'
                         '#include "b3_spu_cache.h"\n'
                         'static int b3_vram_transfer(u32 s,u8 *p,int w){(void)s;(void)p;(void)w;return 1;}\n'
                         'int f(u32 p,u8 *d,u32 w){b3_spu_store(p,d,w);b3_l2_touch(w);return b3_spu_restore(w,d);}\n')
            subprocess.run([cc, "--target=mipsel-none-elf", "-march=mips1", "-mabi=32", "-msoft-float", "-ffreestanding", "-fno-pic",
                            "-mno-abicalls", "-G0", "-O2", "-DB3_VRAM_CACHE", "-I", str(HEADER.parent), "-c", str(c), "-o",
                            str(p / "test.o")], check=True)


if __name__ == "__main__":
    unittest.main()
