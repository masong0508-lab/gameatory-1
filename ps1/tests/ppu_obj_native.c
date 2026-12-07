/* pp_obj (stage19/ps1rt/ppu12.h) with and without the stock-speed path PP_OBJ2 on the same random sprites, tiles and display registers:
 * the GP0 word streams (tile uploads, then the quads) and the quad counts must be the same, present after present.  Synthetic data only. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32; typedef uint16_t u16; typedef uint8_t u8;
u32 old_run(const u8*,const u8*,u16,u16,u16,u16,u32,u32*,u32,u32*);
u32 new_run(const u8*,const u8*,u16,u16,u16,u16,u32,u32*,u32,u32*);
static u32 seed=0x2468aceu;
static u32 rnd(void){ seed^=seed<<13; seed^=seed>>17; seed^=seed<<5; return seed; }
static u8 o[1024], tiles[0x4000];
static u32 wa[1<<18], wb[1<<18];
static void put16(u8*p,u32 v){ p[0]=v; p[1]=v>>8; }
int main(void){
  u32 presents=0, quads=0, affq=0, words=0;
  for(u32 i=0;i<sizeof(tiles);i++) tiles[i]=rnd();
  for(int trial=0;trial<3000;trial++){
    /* tiles: some all zero (no quad), some changed (uploads) */
    for(int k=0;k<24;k++){ u32 t=rnd()%512; memset(tiles+t*32,rnd()%3?0:rnd(),32); }
    for(int k=0;k<8;k++) tiles[rnd()%sizeof(tiles)]=rnd();
    int nspr=trial%5==0?128:1+rnd()%100;
    memset(o,0,sizeof(o));
    for(int i=0;i<128;i++){
      u32 a0,a1,a2;
      if(i>=nspr){ a0=0x200; a1=0; a2=0; }                         /* disabled */
      else {
        u32 y=rnd()%4?rnd()%176:rnd()&255, x=rnd()%4?(rnd()%264-16)&511:rnd()&511;
        u32 mode=rnd()%8;                                             /* affine / double / disabled mixes */
        u32 b89=mode<5?0:mode==5?1:mode==6?3:2;
        u32 gm=rnd()%8==0?2:rnd()%5==0?1:0, b8=rnd()%3==0, sh=rnd()%16==0?3:rnd()%3;
        a0=y|(b89<<8)|(gm<<10)|((rnd()&1)<<12)|(b8<<13)|(sh<<14);
        a1=x|((rnd()&31)<<9)|((rnd()&3)<<14);
        a2=(rnd()%6==0?rnd()%512:512+rnd()%512)|((rnd()&3)<<10)|((rnd()&15)<<12);
      }
      put16(o+i*8,a0); put16(o+i*8+2,a1); put16(o+i*8+4,a2);
      int16_t pv=rnd()%7==0?0:(int16_t)(rnd()%5==0?(rnd()%1024)-512:(rnd()%200)+180); if(rnd()%4==0) pv=-pv;
      put16(o+i*8+6,(u16)pv);
    }
    u16 dispcnt=0x1000|(rnd()&0x40)|(rnd()%4==0?0x400:0)|(rnd()%3==0?4:3), bg2cnt=rnd()&3, bldcnt=rnd()&0xffff, blda=rnd()&0x1f1f;
    u32 now=trial*1500u+rnd()%1000, ka, kb, qa, qb;
    ka=old_run(o,tiles,dispcnt,bg2cnt,bldcnt,blda,now,wa,1<<18,&qa);
    kb=new_run(o,tiles,dispcnt,bg2cnt,bldcnt,blda,now,wb,1<<18,&qb);
    if(ka!=kb||qa!=qb||ka>(1u<<18)||memcmp(wa,wb,ka*4)){
      u32 i=0; while(i<ka&&i<kb&&wa[i]==wb[i]) i++;
      fprintf(stderr,"trial %d: words %u/%u quads %u/%u, first difference at word %u (%08x/%08x)\n",trial,ka,kb,qa,qb,i,i<ka?wa[i]:0,i<kb?wb[i]:0);
      return 1;
    }
    presents++; quads+=qa; words+=ka;
    for(u32 i=0;i+9<=ka;i++) if(wa[i]==0x2c000000u||wa[i]==0x2e000000u) affq++;   /* (no such command: placeholder count) */
  }
  printf("pp_obj and PP_OBJ2 agree: %u presents, %u quads, %u GP0 words\n",presents,quads,words);
  (void)affq;
  return 0;
}
