/* Bounded exact mode-4 software raster spans. Linked WITHOUT guest
 * IR rewriting: validated addresses refer directly to host RAM.
 * Return zero before any write when the generic sfport fallback is needed. */
typedef unsigned int u32; typedef int s32; typedef unsigned char u8;
typedef unsigned short half __attribute__((may_alias));
typedef u32 word __attribute__((may_alias));
extern void *sf_resolve(u32,u32*);
extern void sf_fast_poll(void);
static u8 *screen(void *p,u32 len){
  u32 a=(u32)p,o;
  if(a-0x06000000u<0x14000u)o=a-0x06000000u;
  else if(a-0x80181000u<0x14000u)o=a-0x80181000u;
  else return 0;
  u32 k=o>=0xa000u?o-0xa000u:o;
  if(k>=38400u||len>38400u-k)return 0;
  return (u8*)(0x80181000u+o);
}
static const u8 *tilemap(const u8 *p,u32 n){
  u32 a=(u32)p;
  if(a>=0x80010000u&&a<0x80200000u&&n<=0x80200000u-a)return p;
  u32 av=0;const u8 *d=sf_resolve(a,&av);return av>=n?d:0;
}
/* PS1 stock speed: a ROM tile that straddles two 4 KiB ROM pages has no single host pointer, so tilemap() gave up and the generic C
 * span (sfport.c) read every texel through sf_rd, about ten times slower (a quarter of Payback's 1 KiB floor tiles lie across a page
 * boundary).  tilemap1() copies such a tile into the PS1 scratchpad (1 KiB of fast RAM that no other code of the stock build uses:
 * build_b3.py's scratchpad-register option compiles this file with SFNAT_NOSPAD) and keeps it there while the same tile comes again.
 * ROM never changes, so the copy stays valid; RAM tiles are never copied.  Each page is copied before the next one is resolved
 * (resolving may fetch a page and evict another), and only the span functions that hold one tile use it.  The copy goes by words
 * (a ROM page and the scratchpad agree modulo 4 when the tile does): byte by byte it took 3 % of a picture. */
#ifndef SFNAT_NOSPAD
#define SPAD ((u8 *)0x1f800000u)
static u32 spad_a, spad_n;                 /* the ROM address and length of the tile in the scratchpad (0: none) */
u32 sf_spad_fills, sf_spad_hits;           /* (rig counters) */
static __attribute__((noinline)) const u8 *tilefill(u32 a,u32 n){
  if((a>>24)!=8||n>1024u)return 0;
  spad_a=0;
  for(u32 o=0;o<n;){
    u32 av=0;const u8 *s=sf_resolve(a+o,&av);
    if(!s||!av)return 0;
    u32 k=n-o<av?n-o:av,i=0;u8 *q=SPAD+o;
    if(!(((u32)s^(u32)q)&3u)){
      for(;i<k&&((u32)(q+i)&3u);i++)q[i]=s[i];
      for(;i+16<=k;i+=16){word w0=*(const word*)(s+i),w1=*(const word*)(s+i+4),w2=*(const word*)(s+i+8),w3=*(const word*)(s+i+12);
        *(word*)(q+i)=w0;*(word*)(q+i+4)=w1;*(word*)(q+i+8)=w2;*(word*)(q+i+12)=w3;}
      for(;i+4<=k;i+=4)*(word*)(q+i)=*(const word*)(s+i);
    }
    for(;i<k;i++)q[i]=s[i];
    o+=k;
  }
  spad_a=a;spad_n=n;sf_spad_fills++;
  return SPAD;
}
static inline __attribute__((always_inline)) const u8 *tilemap1(const u8 *p,u32 n){
  if((u32)p==spad_a&&n<=spad_n){sf_spad_hits++;return SPAD;}   /* (spad_a is 0 or a ROM address: never a RAM tile) */
  const u8 *d=tilemap(p,n);
  return d?d:tilefill((u32)p,n);
}
#else
#define tilemap1 tilemap
#endif
/* PS1 stock speed, round 3: a fill took 6 % of a driving picture, two thirds of it in the word loop at six instructions a word; it
 * stores four words a pass now.  Every row's span must lie in 0..240 before anything is written.  An edge is linear in the row, so
 * with steps and starts small enough that no row's sum can wrap (|step| below 64 pixels a row, |start| below 8192 pixels: 160 rows
 * stay far inside 31 bits) the first and the last row bound every row; else each row is checked as before. */
static inline __attribute__((always_inline)) int fill_x_ok(s32 x){ s32 a=(x+0x7fff)>>16; return a>=0&&a<=240; }
int sf_fast_fill_trap(u8 *row,int rows,s32 xl,s32 sl,s32 xr,s32 sr,u32 color4){
  if(rows<=0)return 1;
  u8 *d=rows<=160?screen(row,(u32)rows*240u):0;
  if(!d)return 0;
  u32 l=(u32)xl,r=(u32)xr;
  if((u32)sl+0x400000u<0x800000u&&(u32)sr+0x400000u<0x800000u&&(u32)xl+0x20000000u<0x40000000u&&(u32)xr+0x20000000u<0x40000000u){
    s32 k=rows-1;
    if(!fill_x_ok(xl)||!fill_x_ok(xr)||!fill_x_ok(xl+k*sl)||!fill_x_ok(xr+k*sr))return 0;
  }else
  for(int i=0;i<rows;i++,l+=(u32)sl,r+=(u32)sr){
    s32 a=(s32)(l+0x7fffu)>>16,e=(s32)(r+0x7fffu)>>16;
    if(a<0||a>240||e<0||e>240)return 0;
  }
  u32 c=(u8)color4;c|=c<<8;c|=c<<16;l=(u32)xl;r=(u32)xr;
  for(int i=0;i<rows;i++,d+=240,l+=(u32)sl,r+=(u32)sr){
    s32 a=(s32)(l+0x7fffu)>>16,e=(s32)(r+0x7fffu)>>16;
    u8 *p=d+a;int n=e-a;
    while(n>0&&((u32)p&3u)){*p++=(u8)c;n--;}
    for(;n>=16;p+=16,n-=16){*(word*)p=c;*(word*)(p+4)=c;*(word*)(p+8)=c;*(word*)(p+12)=c;}
    while(n>=4){*(word*)p=c;p+=4;n-=4;}
    while(n>0){*p++=(u8)c;n--;}
  }
  sf_fast_poll();return 1;
}
/* The tile resolve can evict a ROM-backed LUT. Accept stable RAM LUTs
 * only, and resolve the tile last. No fetch while holding that tile. */
static const u8 *lutmap(const u8 *p){
  u32 a=(u32)p,b=a>>24;
  if(b==2||b==3||b==5||b==6||b==7)return tilemap(p,256);
  if(a>=0x80180000u&&a<=0x801f8000u-256)return p;
  return 0;
}
#define TEXEL(u) (((u)>>6&0x3e0)|(u)>>27)
static u8 *span(u8 *d,int n,u32 stride,u32 width,int tail){
  if(n<=0||n>160||tail<0||tail>720||((u32)d&(width-1u))||((u32)tail&(width-1u)))return 0;
  return screen(d,((u32)n-1u)*stride+width+(u32)tail);
}
/* PS1 stock speed: the reflection Payback's water shows is a ROM image (240 x 162), and a span reads up to (n-1)*2 + row2 + 256 bytes
 * of it.  A range across a 4 KiB ROM page edge (about one span in seven) has no single host pointer: it took the generic C span, which
 * read every word through sf_rd and was most of the water's time.  Such a range now reads from both pages (sf_resolve_pair: both in RAM
 * at once); a word or halfword read never straddles the edge, as each is aligned to its size in the ROM. */
u32 sf_water_fail[4];                       /* (rig counters) spans left to the generic code: no span/wave, no reflection, misaligned, a fetch moved the wave */
static inline __attribute__((always_inline)) void water_rows(u8 *d, int n, u32 uv, u32 duv, int row2, const u8 *r, const u8 *w,
                                                             unsigned phase, u32 mis, const u8 *hi, u32 split, int two)
{
#define WP(o) (two && (o) >= split ? hi + ((o) - split) : r + (o))
    u32 o = 0;
    while (n > 0) {
        unsigned shift = w[(TEXEL(uv) + phase) & 1023];
        int width = n >= 2 && !((u32)d & 2) ? (n >= 4 ? 8 : 4) : 2;
        if (width >= 4) {
            shift &= ~3u;
            if (shift == 112) shift = 116;
            for (int x = 0; x < width; x += 4) {
                u32 at = o + x + shift;
                if (mis) {
                    /* a reflection two bytes out of step with the picture: the same bytes, read as two halfwords */
                    *(word *)(d + x) = *(const half *)WP(at) | (u32)*(const half *)WP(at + 2) << 16;
                    if (row2) *(word *)(d + x + row2) = *(const half *)WP(at + row2) | (u32)*(const half *)WP(at + row2 + 2) << 16;
                } else {
                    *(word *)(d + x) = *(const word *)WP(at);
                    if (row2) *(word *)(d + x + row2) = *(const word *)WP(at + row2);
                }
            }
        } else {
            shift &= ~1u;
            *(half *)d = *(const half *)WP(o + shift);
            if (row2) *(half *)(d + row2) = *(const half *)WP(o + row2 + shift);
        }
        d += width; o += width; n -= width / 2;
        uv += duv * (width / 2);
    }
#undef WP
}
extern u32 sf_resolve_pair(u32 a, u32 n, const u8 **lo, const u8 **hi);
extern const u8 *sf_mapped(u32 a);
int sf_fast_water_span(u8 *dst, int n, u32 uv, u32 duv, int row2,
                       const u8 *base, const u8 *wave, unsigned phase)
{
    if (n <= 0) return 1;
    u8 *d = span(dst, n, 2, 2, row2);
    /* The wave tile is in IWRAM or EWRAM, or in the ROM: the coast's (Payback's tile 0x311 there), which this path once refused, so
     * every water span along the coast took the generic code.  A ROM wave tile's page is resolved first; the reflection's fetches may
     * take its frame, so it must still be mapped where it was afterwards (else once more, then the generic code). */
    u32 wa = (u32)wave, wb = wa >> 24;
    if (!d || !(wb == 2 || wb == 3 || wb == 8)) { sf_water_fail[0]++; return 0; }
    u32 len = (u32)(n - 1) * 2 + (u32)row2 + 256, split;
    const u8 *w, *r, *hi;
    for (int t = 0;; t++) {
        w = tilemap(wave, 1024);
        r = tilemap(base, len); hi = 0; split = 0;
        if (!r) split = sf_resolve_pair((u32)base, len, &r, &hi);
        if (!w || !r) { sf_water_fail[1]++; return 0; }
        if (wb != 8 || sf_mapped(wa) == w) break;
        if (t) { sf_water_fail[3]++; return 0; }
    }
    u32 mis = ((u32)r ^ (u32)d) & 3;
    if ((mis & 1) || (row2 & 3)) { sf_water_fail[2]++; return 0; }
    if (split) water_rows(d, n, uv, duv, row2, r, w, phase, mis, hi, split, 1);
    else water_rows(d, n, uv, duv, row2, r, w, phase, mis, 0, 0, 0);
    sf_fast_poll();
    return 1;
}
int sf_fast_tex_hrun(u8 *dst,int n,u32 uv,u32 duv,const u8 *tile,int row2){
  if(n<=0)return 1;u8 *d=span(dst,n,2,2,row2);const u8*t=d?tilemap1(tile,1024):0;
  if(!t)return 0;
  for(;n>0;n--,d+=2,uv+=duv){u32 v=t[TEXEL(uv)];v|=v<<8;*(half*)(d+row2)=v;*(half*)d=v;}
  sf_fast_poll();return 1;
}
int sf_fast_tex_hrun4(u32 *dst,int n,u32 uv,u32 duv,const u8 *tile,int row2){
  if(n<=0)return 1;u8*d=span((u8*)dst,n,4,4,row2);const u8*t=d?tilemap1(tile,1024):0;
  if(!t)return 0;
  for(;n>0;n--,d+=4,uv+=duv){u32 v=t[TEXEL(uv)];v|=v<<8;v|=v<<16;*(word*)(d+row2)=v;*(word*)d=v;}
  sf_fast_poll();return 1;
}
int sf_fast_tex_mrun1(u8*dst,int n,u32 uv,u32 duv,const u8*mip,int row2){
  if(n<=0)return 1;u8*d=span(dst,n,2,2,row2);const u8*t=d?tilemap1(mip,256):0;
  if(!t)return 0;
  for(;n>0;n--,d+=2,uv+=duv){u32 v=t[(uv>>8&0xf0)|uv>>28];v|=v<<8;*(half*)(d+row2)=v;*(half*)d=v;}
  sf_fast_poll();return 1;
}
int sf_fast_tex_mrun(u8*dst,int n,u32 uv,u32 duv,const u8*mip,int row2,u32 lv){
  if(n<=0)return 1;u32 size=lv==0x1b0603e0u?1024:lv==0x1c0800f0u?256:lv==0x1d0a0038u?64:lv==0x1e0c000cu?16:0;
  u8*d=size?span(dst,n,2,2,row2):0;const u8*t=d?tilemap1(mip,size):0;
  if(!t)return 0;
  u32 mask=lv&255,cs=lv>>24,rs=lv>>16&255;
  for(;n>0;n--,d+=2,uv+=duv){u32 v=t[((uv>>rs)&mask)|uv>>cs];v|=v<<8;*(half*)(d+row2)=v;*(half*)d=v;}
  sf_fast_poll();return 1;
}
int sf_fast_tex_vrun(u8*dst,int n,u32 uv,u32 duv,const u8*tile,const u8*lut,int row2){
  if(n<=0)return 1;u8*d=span(dst,n,480,2,row2);const u8*l=lut&&d?lutmap(lut):0;const u8*t=d&&(!lut||l)?tilemap1(tile,1024):0;
  if(!t)return 0;
  for(;n>0;n--,d+=480,uv+=duv){u32 v=t[TEXEL(uv)];if(l)v=l[v];v|=v<<8;*(half*)(d+row2)=v;*(half*)d=v;}
  sf_fast_poll();return 1;
}
int sf_fast_tex_vrun4(u8*dst,int n,u32 uv,u32 duv,const u8*tile,const u8*lut){
  if(n<=0)return 1;u8*d=span(dst,n,960,2,720);const u8*l=lut&&d?lutmap(lut):0;const u8*t=d&&(!lut||l)?tilemap1(tile,1024):0;
  if(!t)return 0;
  for(;n>0;n--,d+=960,uv+=duv){u32 v=t[TEXEL(uv)];if(l)v=l[v];v|=v<<8;*(half*)(d+240)=v;*(half*)(d+480)=v;*(half*)(d+720)=v;*(half*)d=v;}
  sf_fast_poll();return 1;
}
