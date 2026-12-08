/* One copy of the production 2D layer (stage19/ps1rt/ppu12.h) with a GP0 recorder, for ppu_obj_native.c: compiled twice, with and
 * without -DPP_OBJ2, under the names TU(run) (TU_old / TU_new).  Synthetic sprites and tiles only: no guest program, ROM or emulator. */
#include <stdint.h>
#include <string.h>

typedef uint32_t u32; typedef int32_t s32;
typedef uint16_t u16; typedef int16_t s16; typedef uint8_t u8;
static u8 ew[0x40000], vram[0x18000], palette[1024], oam_mem[1024], rom[0x1000];   /* (not "oam": pp_obj's own local is) */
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
#ifndef PP_DIRTY
#define PP_DIRTY 1
#endif
static u32 *rec, nrec, maxrec, now;
static void gp0(u32 word){ if(nrec<maxrec) rec[nrec]=word; nrec++; }
#define gp0c gp0
#define gp0p gp0
#define gp0e gp0
static void gpu_dma(const void *src,u32 words){ const u32 *p=src; for(u32 i=0;i<words;i++) gp0(p[i]); }
static void gp0_2(u32 c,u32 p1,u32 p2){ gp0(c); gp0(p1); gp0(p2); }
static const u8 *rom_page(u32 page){ (void)page; return rom; }
static u32 rom_read(u32 address,int size){ (void)address; (void)size; return 0; }
static u32 io16(u32 offset){ return io[(offset>>1)&0xff]; }
static u32 clk_now32(void){ return now; }
static void dbg(const char*s){ (void)s; }
static void dec(u32 value){ (void)value; }
#include "ppu12.h"

#define CAT_(a,b) a##_##b
#define CAT(a,b) CAT_(a,b)
/* one present of the sprites: OAM, the OBJ tiles, DISPCNT, BG2CNT, BLDCNT, BLDALPHA and the clock in; the GP0 words out (their count back) */
u32 CAT(TU,run)(const u8 *o,const u8 *tiles,u16 dispcnt,u16 bg2cnt,u16 bldcnt,u16 blda,u32 t,u32 *out,u32 max,u32 *nobj){
  memcpy(oam_mem,o,1024); memcpy(vram+0x14000,tiles,0x4000);
  io[0]=dispcnt; io[6]=bg2cnt; io[0x28]=bldcnt; io[0x29]=blda; now=t;
  rec=out; nrec=0; maxrec=max;
  pp_nobj=0;                     /* (pp_obj leaves it as it was when it draws no sprites) */
  pp_obj();
  *nobj=pp_nobj;
  return nrec;
}
