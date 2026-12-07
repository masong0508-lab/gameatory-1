"""ROM-free synthetic framebuffer tests for exact direct spans."""
import pathlib
import shutil
import subprocess
import tempfile
import unittest
SRC=pathlib.Path(__file__).resolve().parents[1]/"merged"/"sfspan.c"
class FastSpanTest(unittest.TestCase):
    def test_reference_spans_and_rejection(self):
        cc=shutil.which("cc")
        if not cc: self.skipTest("C compiler unavailable")
        code=r'''
#define _GNU_SOURCE
#include <sys/mman.h>
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdlib.h>
#include "sfspan.c"
static u8 *fb=(u8*)0x80181000u,*tile=(u8*)0x801d0000u;
static u8 ref[0x14000];
static u8 reflection[8192] __attribute__((aligned(4))), wave[1024], romtile[8192];
static u8 refllo[8192] __attribute__((aligned(4))), reflhi[4096] __attribute__((aligned(4)));
static unsigned polls, pairs, mapped_mode, mapped_calls;
/* whether the ROM wave tile's page is still mapped after the reflection was resolved: 1 yes, 2 not the first time, 0 never */
const u8 *sf_mapped(u32 a){
 mapped_calls++;
 if(a!=0x08100000u)return 0;
 if(mapped_mode==1||(mapped_mode==2&&!(mapped_calls&1)))return wave;
 return 0;
}
void sf_fast_poll(void){polls++;}
/* both pages of a reflection range across a page edge: the first page's copy is spoilt past the edge and the second page is a separate
   buffer, so a read from the wrong page shows */
u32 sf_resolve_pair(u32 a,u32 n,const u8 **lo,const u8 **hi){
 if(a-0x08200000u>=sizeof(reflection)||n>4096u)return 0;
 u32 k=4096u-(a&4095u),edge=(a-0x08200000u)+k;
 if(k>=n||edge+4096u>sizeof(reflection))return 0;
 memcpy(refllo,reflection,sizeof(refllo));for(u32 i=edge;i<sizeof(refllo);i++)refllo[i]^=0x5a;
 memcpy(reflhi,reflection+edge,4096);
 *lo=refllo+(a-0x08200000u);*hi=reflhi;pairs++;return k;
}
void *sf_resolve(u32 a,u32 *av){
 if(a==0x0300002cu){*av=sizeof(wave);return wave;}
 if(a==0x08100000u){*av=4096;return wave;}          /* the wave tile in the ROM (as on the coast) */
 if(a-0x08200000u<sizeof(reflection)){*av=4096-(a&4095);return reflection+(a-0x08200000u);}
 if(a-0x08300000u<sizeof(romtile)){*av=4096-(a&4095);return romtile+(a-0x08300000u);}
 *av=0;return 0;
}
static u32 seed=0x1357u;
static u32 rnd(void){seed=seed*1664525u+1013904223u;return seed;}
int main(void){
 assert(mmap(fb,0x80000,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0)==fb);
 for(unsigned j=0;j<1024;j++)tile[j]=rnd()>>24;
 for(unsigned k=0;k<80;k++){
   for(unsigned j=0;j<sizeof(ref);j++)ref[j]=rnd()>>24;
   memcpy(fb,ref,sizeof(ref));
   unsigned off=(k&1?0xa000:0)+(rnd()%70)*240,x=rnd()%100;
   int rows=1+rnd()%40,l=x<<16,r=(x+100)<<16,sl=123,sr=-321,c=rnd()>>24;
   for(int i=0;i<rows;i++)for(int j=(l+i*sl+0x7fff)>>16;j<(r+i*sr+0x7fff)>>16;j++)ref[off+i*240+j]=c;
   assert(sf_fast_fill_trap((u8*)(uintptr_t)(0x06000000u+off),rows,l,sl,r,sr,c));
   assert(!memcmp(fb,ref,sizeof(ref)));
   unsigned uv=rnd(),duv=rnd(),a=uv;int count=50;
   for(int i=0;i<count;i++,a+=duv){u8 v=tile[TEXEL(a)];ref[off+i*2]=ref[off+i*2+1]=ref[off+240+i*2]=ref[off+241+i*2]=v;}
   assert(sf_fast_tex_hrun(fb+off,count,uv,duv,tile,240));
   assert(!memcmp(fb,ref,sizeof(ref)));
   assert(!sf_fast_fill_trap(fb+off,rows,-65536,0,r,0,c));
   assert(!sf_fast_tex_hrun(fb+38398,2,uv,duv,tile,240));
   assert(!sf_fast_tex_hrun(fb+off,2,uv,duv,(u8*)0x08000fffu,240));
   assert(!memcmp(fb,ref,sizeof(ref)));
 }
 assert(polls==160);
 /* round 3: the end rows bound the rows when the steps are small; steep or far edges still check every row.  Random trapezoids, some
    leaving the screen part-way: taken exactly when every row lies in 0..240, and then drawn as the per-row reference */
 unsigned polls_kept=polls;
 for(unsigned k=0;k<4000;k++){
   for(unsigned j=0;j<sizeof(ref);j++)ref[j]=(u8)j;
   memcpy(fb,ref,sizeof(ref));
   int rows=1+rnd()%160,big=rnd()%4==0;
   s32 l=(s32)(rnd()%(300u<<16))-(30<<16),r=(s32)(rnd()%(300u<<16))-(30<<16);
   s32 sl=big?(s32)rnd()>>(rnd()%24):(s32)(rnd()%(8u<<16))-(4<<16),sr=big?(s32)rnd()>>(rnd()%24):(s32)(rnd()%(8u<<16))-(4<<16);
   if(rnd()%8==0){l=(s32)rnd();sl=(s32)rnd();}
   int ok=1;u32 al=(u32)l,ar=(u32)r;
   for(int i=0;i<rows;i++,al+=(u32)sl,ar+=(u32)sr){s32 a=(s32)(al+0x7fffu)>>16,e=(s32)(ar+0x7fffu)>>16;if(a<0||a>240||e<0||e>240)ok=0;}
   unsigned before=polls;
   if(ok){al=(u32)l;ar=(u32)r;
     for(int i=0;i<rows;i++,al+=(u32)sl,ar+=(u32)sr)for(s32 j=(s32)(al+0x7fffu)>>16;j<(s32)(ar+0x7fffu)>>16;j++)ref[i*240+j]=0xc3;}
   assert(sf_fast_fill_trap(fb,rows,l,sl,r,sr,0xc3)==ok);
   assert(polls==before+(unsigned)ok);
   assert(!memcmp(fb,ref,sizeof(ref)));
 }
 polls=polls_kept;
 for(unsigned i=0;i<sizeof(reflection);i++)reflection[i]=rnd()>>24;
 for(unsigned i=0;i<sizeof(wave);i++)wave[i]=rnd()>>24;
 for(int row2=0;row2<=240;row2+=240)for(unsigned prefix=0;prefix<=2;prefix+=2){
   const unsigned n=31,phase=31,duv=0xa1280700u,start=0x726abc00u;
   const u8 *screen_base=(const u8*)(uintptr_t)(0x08200070u+prefix),*guest_wave=(const u8*)0x0300002cu;
   unsigned uv=start,off=0xa000+1600+prefix;
   for(unsigned j=0;j<n;){
     unsigned shift=wave[(TEXEL(uv)+phase)&1023],dst=off+2*j;
     unsigned width=(dst&2||j+1==n)?2:n-j>=4?8:4;
     shift-=shift%(width==2?2:4);
     if(width>=4 && shift==112)shift=116;
     unsigned at=0x70+prefix+2*j+shift;
     memcpy(ref+dst,reflection+at,width);
     if(row2)memcpy(ref+dst+row2,reflection+at+row2,width);
     j+=width/2;uv+=duv*(width/2);
   }
   assert(sf_fast_water_span(fb+off,n,start,duv,row2,screen_base,guest_wave,phase));
   assert(!memcmp(fb,ref,sizeof(ref)));
   assert(!sf_fast_water_span(fb+off,n,start,duv,row2,(const u8*)0x08400ff0u,guest_wave,phase));   /* no host pointer */
   assert(!sf_fast_water_span(fb+off,n,start,duv,row2,screen_base,(const u8*)0x05000010u,phase));   /* a wave tile in no window */
   assert(!memcmp(fb,ref,sizeof(ref)));
   /* the same wave tile in the ROM: drawn the same while its page stays mapped, resolved once more if a fetch moved it, else refused */
   const u8 *rom_wave=(const u8*)0x08100000u;
   unsigned f3=sf_water_fail[3];
   mapped_mode=1; mapped_calls=0; memset(fb+off,0x77,2*n); if(row2)memset(fb+off+row2,0x77,2*n);
   assert(sf_fast_water_span(fb+off,n,start,duv,row2,screen_base,rom_wave,phase)); assert(mapped_calls==1);
   assert(!memcmp(fb,ref,sizeof(ref)));
   mapped_mode=2; mapped_calls=0; memset(fb+off,0x77,2*n); if(row2)memset(fb+off+row2,0x77,2*n);
   assert(sf_fast_water_span(fb+off,n,start,duv,row2,screen_base,rom_wave,phase)); assert(mapped_calls==2);
   assert(!memcmp(fb,ref,sizeof(ref)));
   mapped_mode=0; mapped_calls=0;
   assert(!sf_fast_water_span(fb+off,n,start,duv,row2,screen_base,rom_wave,phase)); assert(mapped_calls==2 && sf_water_fail[3]==f3+1);
   assert(!memcmp(fb,ref,sizeof(ref)));
 }
 assert(polls==172);
 /* a reflection two bytes out of step with the picture: the same bytes, read as halfwords (stock speed) */
 for(int row2=0;row2<=240;row2+=240)for(unsigned prefix=0;prefix<=2;prefix+=2){
   const unsigned n=37,phase=9,duv=0x31280900u,start=0x126abc40u,rp=prefix^2;
   const u8 *screen_base=(const u8*)(uintptr_t)(0x08200070u+rp),*guest_wave=(const u8*)0x0300002cu;
   unsigned uv=start,off=0xa000+3200+prefix;
   for(unsigned j=0;j<n;){
     unsigned shift=wave[(TEXEL(uv)+phase)&1023],dst=off+2*j;
     unsigned width=(dst&2||j+1==n)?2:n-j>=4?8:4;
     shift-=shift%(width==2?2:4);
     if(width>=4 && shift==112)shift=116;
     unsigned at=0x70+rp+2*j+shift;
     memcpy(ref+dst,reflection+at,width);
     if(row2)memcpy(ref+dst+row2,reflection+at+row2,width);
     j+=width/2;uv+=duv*(width/2);
   }
   assert(sf_fast_water_span(fb+off,n,start,duv,row2,screen_base,guest_wave,phase));
   assert(!memcmp(fb,ref,sizeof(ref)));
   assert(!sf_fast_water_span(fb+off,n,start,duv,row2,(const u8*)(uintptr_t)(0x08200071u+rp),guest_wave,phase));
   assert(!memcmp(fb,ref,sizeof(ref)));
 }
 assert(polls==176);
 /* a reflection range across a ROM page edge, in step and two bytes out of step: read from both pages */
 for(int row2=0;row2<=240;row2+=240)for(unsigned prefix=0;prefix<=2;prefix+=2)for(unsigned rp=0;rp<=2;rp+=2){
   const unsigned n=45,phase=17,duv=0x51283900u,start=0x326abc40u;
   const unsigned b0=0xf00u+rp;                        /* the page edge (offset 256 - rp) falls inside every read range */
   const u8 *screen_base=(const u8*)(uintptr_t)(0x08200000u+b0),*guest_wave=(const u8*)0x0300002cu;
   unsigned uv=start,off=0xa000+4800+prefix;
   for(unsigned j=0;j<n;){
     unsigned shift=wave[(TEXEL(uv)+phase)&1023],dst=off+2*j;
     unsigned width=(dst&2||j+1==n)?2:n-j>=4?8:4;
     shift-=shift%(width==2?2:4);
     if(width>=4 && shift==112)shift=116;
     unsigned at=b0+2*j+shift;
     memcpy(ref+dst,reflection+at,width);
     if(row2)memcpy(ref+dst+row2,reflection+at+row2,width);
     j+=width/2;uv+=duv*(width/2);
   }
   unsigned p0=pairs;
   assert(sf_fast_water_span(fb+off,n,start,duv,row2,screen_base,guest_wave,phase));
   assert(pairs==p0+1);
   assert(!memcmp(fb,ref,sizeof(ref)));
 }
 assert(polls==184);
#ifndef SFNAT_NOSPAD
 /* a ROM tile across a page edge: copied once into the scratchpad, then used from there while it comes again */
 assert(mmap((void*)0x1f800000u,0x1000,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0)==(void*)0x1f800000u);
 for(unsigned i=0;i<sizeof(romtile);i++)romtile[i]=rnd()>>24;
 static const unsigned bases[9]={0xd00,0xfe0,0xd00,0xfe0,0xe80,0xe80,0xc00,0xe80,0xf01};   /* (0xf01: not word aligned, copied by bytes) */
 for(unsigned k=0;k<9;k++){
   unsigned base=bases[k], off=(k&1?0xa000:0)+(rnd()%60)*240+(rnd()%60)*2;
   unsigned uv=rnd(),duv=rnd(),a=uv;int count=40;
   const u8 *t=romtile+base;
   for(int i=0;i<count;i++,a+=duv){u8 v=t[TEXEL(a)];ref[off+i*2]=ref[off+i*2+1]=ref[off+240+i*2]=ref[off+241+i*2]=v;}
   assert(sf_fast_tex_hrun(fb+off,count,uv,duv,(const u8*)(uintptr_t)(0x08300000u+base),240));
   assert(!memcmp(fb,ref,sizeof(ref)));
   a=uv;
   for(int i=0;i<count/2;i++,a+=duv<<1){u8 v=t[TEXEL(a)];memset(ref+(off&~3u)+i*4,v,4);memset(ref+(off&~3u)+240+i*4,v,4);}
   assert(sf_fast_tex_hrun4((u32*)(fb+(off&~3u)),count/2,uv,duv<<1,(const u8*)(uintptr_t)(0x08300000u+base),240));
   assert(!memcmp(fb,ref,sizeof(ref)));
 }
 /* one copy each time the straddling tile changes (0xd00, 0xfe0, 0xd00, 0xfe0, 0xe80, 0xf01); 0xc00 ends on the page edge and is used in place */
 assert(sf_spad_fills==6 && sf_spad_hits==10);
 assert(!sf_fast_tex_hrun(fb,2,0,0,(const u8*)0x08000fffu,240));   /* not resolvable: still the generic span */
 assert(!sf_fast_tex_hrun(fb,2,0,0,(const u8*)0x02000ff0u,240));   /* RAM tiles are never copied */
#endif
 return 0;
}
'''
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d); (p/"test.c").write_text(code)
            for extra in ([],["-DSFNAT_NOSPAD"]):   # with and without the scratchpad tile copy
                subprocess.run([cc,"-O2","-fno-strict-aliasing","-Wno-int-to-pointer-cast","-Wno-pointer-to-int-cast",*extra,"-I",str(SRC.parent),str(p/"test.c"),"-o",str(p/"test")],check=True)
                subprocess.run([str(p/"test")],check=True)
if __name__=="__main__": unittest.main()
