"""Boot cache victim policy: original resident frames stay owned."""
import pathlib, re, subprocess, tempfile, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
RUNTIME = ROOT / 'stage19/ps1rt/rt.c'

class BootCacheTest(unittest.TestCase):
    def test_victim_policy(self):
        src=RUNTIME.read_text()
        m=re.search(r'/\* B3_BOOT_PICK_BEGIN \*/(.*?)/\* B3_BOOT_PICK_END \*/',src,re.S)
        self.assertIsNotNone(m,'boot victim helper not implemented')
        harness='''#include <assert.h>
        typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8;
        '''+m.group(1)+'''
        int main(void){
          u16 owners[8]={1,2,3,4,5,6,0,8}; u8 b=0;
          const u8 *mapped[8]={&b,&b,&b,&b,&b,&b,0,&b}; u32 hand=0;
          assert(b3_boot_pick(3,8,&hand,owners,mapped)==6);
          assert(hand==7); assert(mapped[0]&&mapped[1]&&mapped[2]);
          owners[6]=7; mapped[6]=&b;
          assert(b3_boot_pick(3,8,&hand,owners,mapped)==7);
          assert(hand==3); assert(mapped[0]&&mapped[1]&&mapped[2]);
          assert(!mapped[3]&&!mapped[4]&&!mapped[5]&&!mapped[6]&&!mapped[7]);
          assert(b3_boot_pick(3,8,&hand,owners,mapped)==3);
          assert(owners[0]==1&&owners[1]==2&&owners[2]==3&&owners[3]==4);
          return 0;
        }'''
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td);(p/'test.c').write_text(harness)
            subprocess.run(['cc','-std=c99','-Wall','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
            subprocess.run([str(p/'test')],check=True)
    def test_integration_keeps_boot_and_pause_separate(self):
        src=RUNTIME.read_text()
        self.assertIn('if(!rom_pool) f=b3_boot_pick(pool_rp,pool_rp+NSLOT+SF_NAT_EXT_N',src)
        self.assertIn('int b3_active=b3_cache_active() || !rom_pool || b3_loading;',src)
        self.assertIn('#if defined(POOL_THRASH) && !defined(B3_BOOT_CACHE)',src)
        self.assertIn('#if defined(PCPAIR) && !defined(B3_BOOT_CACHE)',src)
        # disc 15: the second-level store stays on through the pause, and the pause block's displaced pages keep copies
        self.assertNotIn('if(pz_arm || (pz_done==c && pz_lclk==c)) return 0;',src)
        self.assertIn('#define PZ_GIVE(f,pg,st) pool_take(f,pg,st)',src)
if __name__=='__main__': unittest.main()
