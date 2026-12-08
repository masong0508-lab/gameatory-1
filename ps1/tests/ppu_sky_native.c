/* The sky by the GPU (stage19/ps1rt/ppu12.h, MERGED_NATIVE: sf_sky_open, sf_sky_band, pp_sky_draw) on a host: for random cameras the strips
 * it sends are drawn here by a small rasterizer and must
 *   - cover every pixel of the picture area exactly once (a hole would show the black fill behind the page, an overlap a wrong edge),
 *   - stay inside what the PS1's GPU draws at all (a primitive wider than 1023 or taller than 511 pixels is dropped; vertices are 11 bits),
 *   - have, at every pixel, the colour the bands' description asks for there or a pixel beside it (the stops worked out again here, in
 *     floating point).
 * Compiled twice: the narrow picture (256-pixel mode) and, with -DPP_TEST_WIDE, the wide one.  Synthetic numbers only: no guest program,
 * ROM, palette or emulator. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32; typedef int32_t s32;
typedef uint16_t u16; typedef int16_t s16; typedef uint8_t u8;
static u8 ew[0x40000], vram[0x18000], palette[1024], oam_mem[1024], rom[0x1000];
static u32 ring[4096]; static u8 scratch[4096];
static u16 io[0x100];
#define EW ew
#define VRAM vram
#define PAL palette
#define OAM oam_mem
#define DL ring
#define PP_MEM ((uintptr_t)scratch)
#define GP1 0x0c000000u
#define XY(x,y) (((u32)(y)<<16)|((x)&0xffff))
#define PP_GPUREAD 0u
#define RTC64 1
#define PP_DIRTY 1
#define MERGED_NATIVE 1
static u32 rec[4096], nrec;
static void gp0(u32 word){ if(nrec<4096) rec[nrec]=word; nrec++; }
#define gp0c gp0
#define gp0p gp0
#define gp0e gp0
static void gpu_dma(const void *src,u32 words){ const u32 *p=src; for(u32 i=0;i<words;i++) gp0(p[i]); }
static void gp0_2(u32 c,u32 p1,u32 p2){ gp0(c); gp0(p1); gp0(p2); }
static const u8 *rom_page(u32 page){ (void)page; return rom; }
static u32 rom_read(u32 address,int size){ (void)address; (void)size; return 0; }
static u32 io16(u32 offset){ return io[(offset>>1)&0xff]; }
static u32 clk_now32(void){ return 0; }
static void dbg(const char*s){ (void)s; }
static void dec(u32 value){ (void)value; }
#include "ppu12.h"

#define W 320
#define H 240
static u8 cov[H][W];
static double col[H][W][3];
static int fails;
#define FAIL(...) do{ if(fails++<12){ printf(__VA_ARGS__); printf("\n"); } }while(0)

typedef struct { int x, y; double c[3]; } Vx;
static int sx11(u32 v){ int x=v&0x7ff; return x>=0x400?x-0x800:x; }
static Vx vertex(u32 xy,u32 rgb){ Vx v; v.x=sx11(xy); v.y=sx11(xy>>16); for(int k=0;k<3;k++) v.c[k]=(rgb>>(8*k))&255; return v; }
static long long edge(const Vx*a,const Vx*b,int px,int py){ return (long long)(b->x-a->x)*(py-a->y)-(long long)(b->y-a->y)*(px-a->x); }
static int topleft(const Vx*a,const Vx*b){ int dx=b->x-a->x, dy=b->y-a->y; return (dy==0&&dx>0)||dy<0; }
static void tri(Vx a,Vx b,Vx c){
  int xl=a.x, xh=a.x, yl=a.y, yh=a.y;
  if(b.x<xl) xl=b.x; if(c.x<xl) xl=c.x; if(b.x>xh) xh=b.x; if(c.x>xh) xh=c.x;
  if(b.y<yl) yl=b.y; if(c.y<yl) yl=c.y; if(b.y>yh) yh=b.y; if(c.y>yh) yh=c.y;
  if(xh-xl>1023||yh-yl>511) FAIL("a triangle of %d x %d pixels: the GPU drops it",xh-xl,yh-yl);
  long long area=edge(&a,&b,c.x,c.y);
  if(!area) return;
  if(area<0){ Vx t=b; b=c; c=t; area=-area; }
  if(xl<0) xl=0; if(yl<0) yl=0; if(xh>W-1) xh=W-1; if(yh>H-1) yh=H-1;
  for(int y=yl;y<=yh;y++) for(int x=xl;x<=xh;x++){
    long long e0=edge(&a,&b,x,y), e1=edge(&b,&c,x,y), e2=edge(&c,&a,x,y);
    if(e0<0||e1<0||e2<0) continue;
    if((e0==0&&!topleft(&a,&b))||(e1==0&&!topleft(&b,&c))||(e2==0&&!topleft(&c,&a))) continue;
    if(cov[y][x]<255) cov[y][x]++;
    for(int k=0;k<3;k++) col[y][x][k]=(e1*a.c[k]+e2*b.c[k]+e0*c.c[k])/(double)area;
  }
}

static u32 rnd_s=12345;
static u32 rnd(void){ rnd_s=rnd_s*1664525u+1013904223u; return rnd_s>>8; }
static double frand(void){ return (rnd()&0xffffff)/16777216.0; }

/* the colours the description asks for between the elevation sines v0 and v1 (1.15), each channel's least and greatest: as ppu12.h's
   comment has it, worked out apart from its code */
static void want(int n,int m,const u8*ci,const s16*b,double v0,double v1,double*lo,double*hi){
  double st[24]; int sc[24], ns=0;
#define MID(k) ((b[(k)-1]+b[k])/2.0)
  st[ns]=1e9; sc[ns++]=ci[0];
  if(m>=2){ double s1=n>=3?MID(1):b[0]-1024.0; st[ns]=2.0*b[0]-s1; sc[ns++]=ci[0]; }
  for(int k=1;k<m;k++){ st[ns]=k<n-1?MID(k):(k>=2?2.0*b[k-1]-MID(k-1):b[k-1]-1024.0); sc[ns++]=ci[k]; }
  for(int k=m;k<n;k++){ int c=sc[ns-1]; st[ns]=b[k-1]; sc[ns++]=c; st[ns]=b[k-1]; sc[ns++]=ci[k]; }
  { int c=sc[ns-1]; st[ns]=-1e9; sc[ns++]=c; }
#undef MID
  if(v0>v1){ double t=v0; v0=v1; v1=t; }
  for(int k=0;k<3;k++){ lo[k]=1e9; hi[k]=-1e9; }
  for(int i=0;i+1<ns;i++){
    if(v1<st[i+1]||v0>st[i]) continue;                 /* this piece runs from st[i] (above) down to st[i+1] */
    double a=v1<st[i]?v1:st[i], z=v0>st[i+1]?v0:st[i+1], d=st[i]-st[i+1];
    for(int e=0;e<2;e++){
      double v=e?z:a, t=d>0?(st[i]-v)/d:(double)e; if(st[i]>1e8) t=1; if(st[i+1]<-1e8) t=0;
      for(int k=0;k<3;k++){
        u32 p0=palette[2*sc[i]]|(palette[2*sc[i]+1]<<8), p1=palette[2*sc[i+1]]|(palette[2*sc[i+1]+1]<<8);
        double c0=((p0>>(5*k))&31)*8+4, c1=((p1>>(5*k))&31)*8+4, c=c0+(c1-c0)*t;
        if(c<lo[k]) lo[k]=c; if(c>hi[k]) hi[k]=c; } } }
}

int main(int argc,char**argv){
  int total=argc>1?atoi(argv[1]):2000;
  static const s16 city_b[8]={9000,5000,2500,800,0,-300,-1200,-3000};
  for(int i=0;i<256;i++){ u32 c=(rnd()&0x7fff); palette[2*i]=c; palette[2*i+1]=c>>8; }
  int runs=0, strips=0, widest=0;
  for(int t=0;t<total;t++){
    /* a camera: pitch and roll; now and then exactly level, upright, on its side, or looking straight up or down */
    double p=(frand()-0.5)*3.14159265, r=(frand()-0.5)*6.2831853;
    if(t%7==0) r=0; if(t%11==0) p=0; if(t%13==0) r=1.5707963*(1+2*(int)(rnd()&1)); if(t%17==0) p=(rnd()&1)?1.5707963:-1.5707963;
    if(t%19==0) r=0.7853981634*(1+2*(int)(rnd()&3));
    int wr=(int)lrint(16384*cos(p)*sin(r)), wu=(int)lrint(16384*cos(p)*cos(r)), wf=(int)lrint(16384*sin(p));
    int f=t%5==0?176:136;
    int n, m; u8 ci[9]; s16 b[8];
    if(t%3==0){ n=9; m=9; for(int k=0;k<8;k++) b[k]=city_b[k]; }
    else { n=5+(int)(rnd()%3); m=5; for(int k=0;k<4;k++) b[k]=city_b[k]; for(int k=4;k<n-1;k++) b[k]=(s16)(b[k-1]-1-(int)(rnd()%6000)); }
    for(int k=0;k<n;k++) ci[k]=(u8)(1+rnd()%250);
    if(t%23==0) ci[1]=ci[0];
    int page=t&1;
    if(!sf_sky_open((u32)page|(u32)n<<8|(u32)m<<16,wr,wu,((u32)wf&0xffff)|(u32)f<<16)){ FAIL("sf_sky_open refused %d bands",n); continue; }
    for(int k=0;k<n;k++) sf_sky_band(k,ci[k],k<n-1?b[k]:0);
    nrec=0; memset(cov,0,sizeof cov);
    pp_sky_draw(&pp_sky[page]);
    runs++;
    u32 i=0; int dith=0;
    while(i<nrec){
      u32 w=rec[i], op=w>>24;
      if(op==0xE1){ dith=(w>>9)&1; i++; }
      else if(op==0x38){
        if(!dith) FAIL("a strip without dither");
        Vx v0=vertex(rec[i+1],w), v1=vertex(rec[i+3],rec[i+2]), v2=vertex(rec[i+5],rec[i+4]), v3=vertex(rec[i+7],rec[i+6]);
        if(v0.y+240>1023||v1.y+240>1023||v2.y+240>1023||v3.y+240>1023) FAIL("a vertex below the GPU's range in the lower buffer");
        tri(v0,v1,v2); tri(v1,v2,v3); i+=8; strips++; }
      else if(op==0x60){
        Vx o=vertex(rec[i+1],w); int ww=rec[i+2]&0xffff, hh=rec[i+2]>>16;
        for(int y=o.y;y<o.y+hh;y++) for(int x=o.x;x<o.x+ww;x++) if(x>=0&&y>=0&&x<W&&y<H){ cov[y][x]++; for(int k=0;k<3;k++) col[y][x][k]=o.c[k]; }
        i+=3; strips++; }
      else { FAIL("an unexpected GP0 word %08x",w); break; }
    }
    if(dith) FAIL("dither left on");
    if((int)nrec/8>widest) widest=nrec/8;
    double A=pp_wide?21.0*wr/4:7.0*wr, B=-5.0*wu, K=7.0*f*wf, CX=(PP_X0+PP_X1)/2, CY=PP_Y0+PP_H/2;
    for(int y=PP_Y0;y<PP_Y0+PP_H&&fails<12;y++) for(int x=PP_X0;x<PP_X1;x++){
      if(cov[y][x]!=1){ FAIL("run %d (wr %d wu %d wf %d, %d bands): pixel %d,%d drawn %d times",t,wr,wu,wf,n,x,y,cov[y][x]); break; }
      /* the colour: asked for between the elevations of the pixel's neighbours one pixel away (a strip's corners are whole pixels: its
         edge, and the ramp with it, may lie up to a pixel off); the drawn one must lie within that range (and 6 steps of 255) */
      double lo[3], hi[3], Tl=1e18, Th=-1e18;
      for(int q=0;q<4;q++){ double T=A*(x+(q&1?2:-1)-CX)+B*(y+(q&2?2:-1)-CY)+K; if(T<Tl) Tl=T; if(T>Th) Th=T; }
      want(n,m,ci,b,Tl/(7.0*f),Th/(7.0*f),lo,hi);
      for(int k=0;k<3;k++) if(col[y][x][k]<lo[k]-6||col[y][x][k]>hi[k]+6){
        FAIL("run %d (wr %d wu %d wf %d, %d bands, %d soft): pixel %d,%d channel %d is %.1f, asked %.1f..%.1f",t,wr,wu,wf,n,m,x,y,k,col[y][x][k],lo[k],hi[k]); break; }
    }
  }
  if(fails){ printf("%d failures\n",fails); return 1; }
  printf("sky strips agree: %d skies, %d strips (at most %d a sky), picture %d..%d\n",runs,strips,widest,PP_X0,PP_X1);
  return 0;
}
