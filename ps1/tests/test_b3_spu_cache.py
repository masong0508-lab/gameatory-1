"""ROM-free SPU cache metadata selection and MIPS-I compile gate."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[1]
HEADER=ROOT/"stage19"/"ps1rt"/"b3_spu_cache.h"

class SpuCacheTest(unittest.TestCase):
    def run_policy(self, body, flags=()):
        cc = shutil.which("cc") or shutil.which("clang")
        if not cc:
            self.skipTest("host C compiler unavailable")
        with tempfile.TemporaryDirectory() as d:
            src = pathlib.Path(d) / "test.c"
            exe = src.with_suffix("")
            src.write_text(
                'typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;\n'
                '#include <assert.h>\n#include "b3_spu_cache.h"\n' + body
            )
            subprocess.run([cc, *flags, "-std=c99", "-O2", "-Wno-int-to-pointer-cast",
                            "-Wno-pointer-to-int-cast", "-I", str(HEADER.parent),
                            str(src), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_exclusive_metadata(self):
        self.run_policy("""
            int main(void) {
                assert(b3_spu_pick(7,8)<B3_SPU_N);
                for (u32 j=0;j<B3_SPU_N;j++) b3_spu_owner[j]=j+1;
                assert(b3_spu_pick(3,99)==B3_SPU_N);
                b3_spu_hand=0;
                assert(b3_spu_pick(100,0)==1);
                b3_spu_forget(5);
                assert(!b3_spu_owner[5] && b3_spu_pick(100,0)==5);
                assert(b3_spu_pick(100,100)==B3_SPU_N);
                return 0;
            }
        """)

    def test_recent_backed_pages_survive_first_turnover(self):
        self.run_policy("""
            static void insert(u32 page) {
                u32 slot=b3_spu_pick(page,4095);
                assert(slot<B3_SPU_N);
                b3_spu_owner[slot]=page+1;
            }

            int main(void) {
                /* Fill 96 slots, then displace the first 16 pages. A duplicate
                 * insertion is refused while the original is still backed. */
                for (u32 pg=0;pg<112;pg++) insert(pg);
                for (u32 pg=80;pg<96;pg++)
                    assert(b3_spu_pick(pg,4095)==B3_SPU_N);

                /* A freshly reused hole at the eviction hand also survives. */
                b3_spu_forget(16);
                insert(112);
                insert(113);
                assert(b3_spu_pick(112,4095)==B3_SPU_N);
                return 0;
            }
        """)

    def test_vram_strips_and_raw_page_round_trip(self):
        # The regular renderer's seven world texture pages are available only
        # in the sf3stub build. The persistent VRAM layout test proves that
        # these page rectangles exclude every display, palette and PPU region.
        for gpu_first in (False, True):
            flags = ["-DB3_VRAM_CACHE"]
            if gpu_first:
                flags.append("-DB3_VRAM_FIRST")
            with self.subTest(gpu_first=gpu_first):
                self.run_policy("""
                    #include <string.h>
                    static u16 occupied[512][1024];
                    static u32 bank[112][1024], source[1024], dest[1024];
                    static int b3_vram_transfer(u32 s,u8 *p,int write) {
                        assert(s<112);
                        if(write) memcpy(bank[s],p,4096);
                        else memcpy(p,bank[s],4096);
                        return 1;
                    }
                    int main(void) {
                        assert(B3_BACK_N==208);
                        for(u32 s=0;s<112;s++) {
                            u32 xy=b3_vram_xy(s), x=xy&65535u, y=xy>>16;
                            assert(x>=320 && x+128<=(y>=256 ? 576 : 960));
                            assert(y+16<=512);
                            for(u32 j=y;j<y+16;j++)
                                for(u32 k=x;k<x+128;k++) assert(!occupied[j][k]++);
                            #ifdef B3_VRAM_FIRST
                            u32 owner=s;
                            #else
                            u32 owner=B3_SPU_N+s;
                            #endif
                            for(u32 k=0;k<1024;k++) source[k]=s*0xff01a5u+k*0x90807711u;
                            assert(b3_spu_copy(owner,(u8*)source,1));
                            memset(dest,0,sizeof dest);
                            b3_spu_owner[owner]=s+1;
                            b3_spu_hash[owner]=b3_spu_page_hash((u8*)source);
                            assert(b3_spu_restore(s,(u8*)dest));
                            assert(memcmp(dest,source,4096)==0 && !b3_spu_owner[owner]);
                            if(s==111) {
                                bank[s][1023]^=0x80001001u;
                                b3_spu_owner[owner]=s+1;
                                assert(!b3_spu_restore(s,(u8*)dest));
                                assert(b3_spu_errors==1 && b3_spu_disabled);
                            }
                        }
                        return 0;
                    }
                """, flags)

    def test_mips_compile(self):
        cc=shutil.which("clang")
        if not cc: self.skipTest("clang unavailable")
        targets=subprocess.run([cc,"--print-targets"],capture_output=True,text=True)
        if "mips" not in targets.stdout: self.skipTest("MIPS target unavailable")
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)
            c=p/"test.c"
            c.write_text('typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;\n'
              '#include "b3_spu_cache.h"\n'
              'int f(u32 p,u8 *d,u32 w){b3_spu_store(p,d,w);b3_spu_forget(p);return b3_spu_restore(w,d);}\n')
            subprocess.run([cc,"--target=mipsel-none-elf","-march=mips1","-mabi=32","-msoft-float","-ffreestanding","-fno-pic","-mno-abicalls","-G0","-O2","-I",str(HEADER.parent),"-c",str(c),"-o",str(p/"test.o")],check=True)

if __name__=="__main__": unittest.main()
