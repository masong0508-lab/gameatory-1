/* pp_obj (stage19/ps1rt/ppu12.h) with and without the stock-speed path PP_OBJ2 on the same random sprites, tiles and display registers,
 * present after present.  The tile uploads must be the same words.  The quads may differ (PP_OBJ2 draws a run of tiles side by side in a
 * row as one quad, and identical sprites side by side as one strip with the texture window): what must be the same is what each pixel of
 * the picture area gets, and in what order: every quad is laid on the pixels it covers, and each pixel keeps a check of the sequence of
 * (command, CLUT, texture page, texel u, texel v) it was given.  A sprite quad that is not a rectangle (rotated sprites, the same in both)
 * gives its words instead of a texel, over its bounding box.  The texel of a pixel is the quad's u and v at the pixel's centre, rounded
 * down, then the texture window (GP0 E2) applied: exact rational arithmetic, so a quad of one tile and a run's quad over the same pixels
 * agree only where they map the same texel.  Each present is laid twice: with u and v taken at the pixel's centre, and at its top left
 * corner rounded to the nearest texel (as the PlayStation's GPU interpolates: a quad whose u falls from left to right shows its u0, the
 * texel past the tile's end, in its first column).  With -DPP_TEST_WIDE (the wide picture, where PP_OBJ2 draws one quad a tile) the words must
 * be the same too.  Synthetic data only. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32; typedef uint16_t u16; typedef uint8_t u8; typedef int32_t s32; typedef uint64_t u64;
u32 old_run(const u8*,const u8*,u16,u16,u16,u16,u32,u32*,u32,u32*);
u32 new_run(const u8*,const u8*,u16,u16,u16,u16,u32,u32*,u32,u32*);
static u32 seed=0x2468aceu;
static u32 rnd(void){ seed^=seed<<13; seed^=seed>>17; seed^=seed<<5; return seed; }
static u8 o[1024], tiles[0x4000];
static u32 wa[1<<18], wb[1<<18], ua[1<<18], ub[1<<18];
#ifdef PP_TEST_WIDE
#define CX0 0
#define CX1 320
#else
#define CX0 8
#define CX1 248
#endif
#define CY0 8
#define CY1 232
static u64 ha[240][CX1], hb[240][CX1];
static u32 na[240][CX1], nb[240][CX1];
static void put16(u8*p,u32 v){ p[0]=v; p[1]=v>>8; }
static s32 fdiv(s32 n,s32 d){ s32 q=n/d; if((n%d)&&((n<0)!=(d<0))) q--; return q; }
static s32 sx(u32 w){ return (s32)(int16_t)(w&0xffff); }
static s32 sy(u32 w){ return (s32)(int16_t)(w>>16); }
static u64 mix(u64 h,u64 v){ h^=v+0x9e3779b97f4a7c15ull+(h<<6)+(h>>2); return h*0xff51afd7ed558ccdull; }
/* the stream's uploads into up[] (their words), its quads onto h[][]/n[][]; returns the number of upload words, or -1 for a word that is
   not an upload, a texture window or a 4-point textured polygon */
static int tl;                       /* 1: u and v at the pixel's top left corner, rounded; 0: at its centre */
static s32 at(s32 a0,s32 a1,s32 p0,s32 p1,s32 p){   /* the texel coordinate at pixel p of a quad mapping a0..a1 over p0..p1 */
  return tl?a0+fdiv(2*(p-p0)*(a1-a0)+(p1-p0),2*(p1-p0)):a0+fdiv((2*(p-p0)+1)*(a1-a0),2*(p1-p0)); }
static long lay(const u32*w,u32 k,u32*up,u64 h[240][CX1],u32 n[240][CX1],u32*quads){
  u32 nu=0, win=0, q=0;
  for(u32 i=0;i<k;){
    u32 c=w[i]>>24;
    if(c==0x01){ up[nu++]=w[i++]; continue; }
    if(c==0xA0){ if(i+3>k) return -1; u32 ww=w[i+2]&0xffff, hh=w[i+2]>>16, m=(ww*hh+1)/2; if(i+3+m>k) return -1;
      for(u32 j=0;j<3+m;j++) up[nu++]=w[i+j]; i+=3+m; continue; }
    if(c==0xE2){ win=w[i++]&0xfffff; continue; }
    if(c<0x2c||c>0x2f||i+9>k) return -1;
    const u32*p=w+i; i+=9; q++;
    s32 x0=sx(p[1]), y0=sy(p[1]), x1=sx(p[3]), y1=sy(p[3]), x2=sx(p[5]), y2=sy(p[5]), x3=sx(p[7]), y3=sy(p[7]);
    u32 clut=p[2]>>16, tp=p[4]>>16;
    if(y0==y1&&y2==y3&&x0==x2&&x1==x3&&x0<x1&&y0<y2){
      s32 u0=p[2]&255, v0=(p[2]>>8)&255, u1=p[4]&255, v1=(p[6]>>8)&255;
      if((p[4]>>8&255)!=(u32)v0||(p[6]&255)!=(u32)u0||(p[8]&255)!=(u32)u1||(p[8]>>8&255)!=(u32)v1) return -1;   /* (not a plain rectangle's UVs) */
      u32 mx=win&31, my=(win>>5)&31, ox=(win>>10)&31, oy=(win>>15)&31;
      for(s32 y=y0;y<y2;y++){ if(y<CY0||y>=CY1) continue;
        s32 v=at(v0,v1,y0,y2,y); v=(v&~(s32)(my*8))|(s32)((oy&my)*8);
        for(s32 x=x0;x<x1;x++){ if(x<CX0||x>=CX1) continue;
          s32 u=at(u0,u1,x0,x1,x); u=(u&~(s32)(mx*8))|(s32)((ox&mx)*8);
          h[y][x]=mix(h[y][x],((u64)c<<56)|((u64)clut<<40)|((u64)tp<<24)|((u64)(u&255)<<8)|(u64)(v&255)); n[y][x]++; } }
    } else {
      u64 t=c; for(int j=1;j<9;j++) t=mix(t,p[j]);
      s32 xl=x0, xr=x0, yl=y0, yr=y0; s32 X[3]={x1,x2,x3}, Y[3]={y1,y2,y3};
      for(int j=0;j<3;j++){ if(X[j]<xl) xl=X[j]; if(X[j]>xr) xr=X[j]; if(Y[j]<yl) yl=Y[j]; if(Y[j]>yr) yr=Y[j]; }
      for(s32 y=yl;y<yr;y++){ if(y<CY0||y>=CY1) continue; for(s32 x=xl;x<xr;x++){ if(x<CX0||x>=CX1) continue; h[y][x]=mix(h[y][x],t); n[y][x]++; } }
    }
  }
  *quads=q;
  return (long)nu;
}
int main(void){
  u32 presents=0, qold=0, qnew=0, words=0, strips=0;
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
    /* strips: runs of identical 8-pixel-wide sprites side by side (the message band), sometimes broken by one entry that differs */
    if(rnd()%2){
      int ns=1+rnd()%3;
      for(int s=0;s<ns;s++){
        int len=2+rnd()%31, i0=rnd()%128; if(i0+len>128) len=128-i0; if(len<2) continue;
        u32 sh=rnd()%2?2:0, sz=sh?rnd()%2:0, y=rnd()%4?rnd()%176:rnd()&255;
        u32 gm=rnd()%5==0?1:0, b8=rnd()%8==0, aff=rnd()%10==0;
        u32 a0=y|(aff<<8)|(gm<<10)|(b8<<13)|(sh<<14), flips=rnd()&3;
        u32 a2=512+rnd()%512|((rnd()&3)<<10)|((rnd()&15)<<12);
        int st=rnd()%2?8:-8, x=(int)(rnd()%280)-24;
        for(int k=0;k<len;k++){
          u32 xx=(u32)(x+st*k)&511, a1=xx|(flips<<12)|(sz<<14);
          if(rnd()%40==0) a1^=1u<<12;
          put16(o+(i0+k)*8,a0); put16(o+(i0+k)*8+2,a1); put16(o+(i0+k)*8+4,a2);
        }
        strips++;
      }
    }
    u16 dispcnt=0x1000|(rnd()&0x40)|(rnd()%4==0?0x400:0)|(rnd()%3==0?4:3), bg2cnt=rnd()&3, bldcnt=rnd()&0xffff, blda=rnd()&0x1f1f;
    u32 now=trial*1500u+rnd()%1000, ka, kb, qa, qb, nqa, nqb;
    ka=old_run(o,tiles,dispcnt,bg2cnt,bldcnt,blda,now,wa,1<<18,&qa);
    kb=new_run(o,tiles,dispcnt,bg2cnt,bldcnt,blda,now,wb,1<<18,&qb);
    if(ka>(1u<<18)||kb>(1u<<18)){ fprintf(stderr,"trial %d: %u/%u words: too many\n",trial,ka,kb); return 1; }
#ifdef PP_TEST_WIDE
    if(ka!=kb||qa!=qb||memcmp(wa,wb,ka*4)){
      u32 i=0; while(i<ka&&i<kb&&wa[i]==wb[i]) i++;
      fprintf(stderr,"trial %d (wide): words %u/%u quads %u/%u, first difference at word %u (%08x/%08x)\n",trial,ka,kb,qa,qb,i,i<ka?wa[i]:0,i<kb?wb[i]:0);
      return 1;
    }
#endif
    for(tl=0;tl<2;tl++){
      memset(ha,0,sizeof(ha)); memset(hb,0,sizeof(hb)); memset(na,0,sizeof(na)); memset(nb,0,sizeof(nb));
      long la=lay(wa,ka,ua,ha,na,&nqa), lb=lay(wb,kb,ub,hb,nb,&nqb);
      if(la<0||lb<0){ fprintf(stderr,"trial %d: a word that is not an upload, a texture window or a sprite quad (%ld/%ld)\n",trial,la,lb); return 1; }
      if(la!=lb||memcmp(ua,ub,(size_t)la*4)){ fprintf(stderr,"trial %d: the uploads differ (%ld/%ld words)\n",trial,la,lb); return 1; }
      if(nqa!=qa||nqb!=qb){ fprintf(stderr,"trial %d: quads counted %u/%u, laid %u/%u\n",trial,qa,qb,nqa,nqb); return 1; }
      for(int y=CY0;y<CY1;y++) for(int x=CX0;x<CX1;x++)
        if(ha[y][x]!=hb[y][x]||na[y][x]!=nb[y][x]){
          fprintf(stderr,"trial %d (%s): pixel (%d,%d) gets %u texels/%u (%016llx/%016llx); quads %u/%u\n",trial,tl?"top left":"centre",x,y,
                  na[y][x],nb[y][x],(unsigned long long)ha[y][x],(unsigned long long)hb[y][x],qa,qb);
          return 1; } }
    presents++; qold+=qa; qnew+=qb; words+=ka;
  }
  printf("pp_obj and PP_OBJ2 agree: %u presents, %u strips set up, quads %u -> %u, %u GP0 words\n",presents,strips,qold,qnew,words);
  return 0;
}
