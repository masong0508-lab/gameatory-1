/* Second-level store for ROM pages of the merged PS1 build (CD audio only:
 * never enable it with sample playback, voice/reverb allocation, or CDSIM).
 * A 4 KiB ROM page that leaves its RAM frame keeps a copy in memory the
 * game does not use:
 *   fast tier  112 strips of 128x16 pixels in the seven world texture pages
 *              that sf3stub leaves unused (B3_VRAM_CACHE)
 *   slow tier  SPU RAM [0x1000,0x80000) through DMA4: 127 pages, about
 *              1.6 ms a transfer on SwanStation at stock.  The SPU plays no
 *              samples and has reverb off (hw_cdda.h: SPUCNT 0xC001), so only
 *              its capture buffers [0,0x1000) are written behind our back;
 *              stock speed: the 31 pages above and below the old window
 *              [0x10000,0x70000) were idle while busy streets read pages
 *              from the disc again
 * ROM pages never change, so a copy stays good for as long as its slot is
 * not reused: a page that comes back into RAM keeps its copy and leaves
 * again without a write.  A new copy takes an empty slot, else the slot of
 * a page that sits in RAM (the one that came into RAM longest ago: such a
 * page costs a write when it leaves, never a disc read), and only then the
 * only copy of a page, the one that left RAM longest ago (b3_l2_used).
 * An only copy moves from the fast tier to the slow one, through
 * B3_L2_BOUNCE, before its strip is reused; in the slow tier it is given
 * up.  So the store holds as many different pages as it has slots when it
 * has to, and saves the writes when it has room.  A page read from the
 * slow tier gives its slot up when the fast tier has a cheaper slot for
 * it, so its next eviction writes it there.
 * Data in this store are disposable; the CD remains authoritative: a copy
 * that fails its check turns its device off and the page comes from the
 * disc.
 */
#ifndef B3_SPU_CACHE_H
#define B3_SPU_CACHE_H
#define B3_SPU_N 127u
#ifdef B3_VRAM_CACHE
#define B3_VRAM_N 112u
#define B3_BACK_N (B3_SPU_N + B3_VRAM_N)
/* sf3stub leaves seven 128x256 world atlas pages unused. Each 128x16
 * strip holds exactly one 4 KiB page. PPU atlas starts at (576,256). */
static u32 b3_vram_xy(u32 slot){
  u32 page=slot/16u;
  u32 x=320u+128u*(page%5u);
  u32 y=256u*(page/5u)+16u*(slot%16u);
  return (y<<16)|x;
}
static int b3_vram_transfer(u32 slot,u8 *p,int write);
/* b3_spu_hits/writes remain the aggregate successful backing operations. */
volatile u32 b3_vram_reads,b3_vram_writes;
/* Slot numbers: the device named first by the build comes first. */
#ifdef B3_VRAM_FIRST
#define B3_FAST_LO 0u
#define B3_SLOW_LO B3_VRAM_N
#else
#define B3_FAST_LO B3_SPU_N
#define B3_SLOW_LO 0u
#endif
#define B3_FAST_N B3_VRAM_N
#else
#define B3_BACK_N B3_SPU_N
#define B3_FAST_LO 0u
#define B3_FAST_N 0u
#define B3_SLOW_LO 0u
#endif
#define B3_SPU_U16(a) (*(volatile u16*)(a))
#define B3_SPU_U32(a) (*(volatile u32*)(a))
#define B3_SPU_CTRL B3_SPU_U16(0x1f801daau)
#define B3_SPU_STAT B3_SPU_U16(0x1f801daeu)
#define B3_SPU_ADDR B3_SPU_U16(0x1f801da6u)
#define B3_SPU_D4_CH B3_SPU_U32(0x1f8010c8u)
#define B3_SPU_D4_MA B3_SPU_U32(0x1f8010c0u)
#define B3_SPU_D4_BC B3_SPU_U32(0x1f8010c4u)
#define B3_SPU_DPCR B3_SPU_U32(0x1f8010f0u)
#define B3_SPU_DICR B3_SPU_U32(0x1f8010f4u)
#define B3_SPU_DEV4 B3_SPU_U32(0x1f801014u)
/* What the pager tells the store (rt.c sets all four before the include). */
#ifndef B3_L2_NPG
#define B3_L2_NPG 4096u               /* ROM pages */
#endif
#ifndef B3_L2_DATA
#define B3_L2_DATA                    /* the section of the tables: the runtime's own BSS has no room for them */
#endif
#ifndef B3_L2_RESIDENT
#define B3_L2_RESIDENT(pg) 0          /* page pg sits in a RAM frame now */
#endif
#ifndef B3_L2_CODE
#define B3_L2_CODE __attribute__((noinline))   /* where the store's larger functions go */
#endif
#if B3_FAST_N && !defined(B3_L2_BOUNCE)
#error "the two-tier store needs B3_L2_BOUNCE, 4 KiB of word-aligned RAM that no page fault interrupts"
#endif
/* Every n-th word of a page goes into its check value: eight words of each
 * strip row with 8, the whole page with 1 (soak tests). */
#ifndef B3_CHECK_STEP
#define B3_CHECK_STEP 8u
#endif
_Static_assert(B3_BACK_N<255u, "b3_pg_slot holds slot+1 in a byte");
static u16 b3_spu_owner[B3_BACK_N] B3_L2_DATA;    /* page+1 whose copy each slot holds, 0 = empty */
static u32 b3_spu_hash[B3_BACK_N] B3_L2_DATA;     /* check value of that copy */
static u32 b3_l2_used[B3_BACK_N] B3_L2_DATA;      /* b3_l2_now when the page last came into RAM from the copy or left RAM */
static u8 b3_pg_slot[B3_L2_NPG] B3_L2_DATA;       /* slot+1 that holds the copy of each page, 0 = none */
static u32 b3_l2_now;
/* Stock speed: comparing every slot for each new copy (b3_l2_oldest) took 2.7 to 4.1 % of a walking or driving picture.  The slots of
 * each tier now sit on two lists in the order of b3_l2_used (oldest first): the copies of pages that sit in RAM and the only copies.
 * The choice is the same: an empty slot (the lowest), else the first copy on the tier's in-RAM list, else the first only copy, never
 * the copy of `wanted`.  rt.c tells the store when a page that has a copy comes into a RAM frame or leaves it (b3_l2_res from pool_set
 * and pool_drop), so a copy is always on the list of its page's state. */
#define B3_L2_NL 4u                                   /* fast tier in RAM, fast only, slow in RAM, slow only */
_Static_assert(B3_BACK_N+B3_L2_NL<=255u, "list links are bytes");
static u8 b3_l2_nx[B3_BACK_N+B3_L2_NL] B3_L2_DATA;    /* next slot on its list; B3_BACK_N+l is list l's own end */
static u8 b3_l2_pv[B3_BACK_N+B3_L2_NL] B3_L2_DATA;    /* previous slot */
static u8 b3_l2_ls[B3_BACK_N] B3_L2_DATA;             /* list+1 that each slot is on, 0 = none (empty slot) */
static u32 b3_l2_nocc[2] B3_L2_DATA;                  /* slots in use in the fast and in the slow tier */
static u32 b3_l2_ok B3_L2_DATA;                       /* the list ends are set up (at the first copy) */
u32 b3_spu_hits,b3_spu_writes,b3_spu_errors,b3_spu_disabled,b3_vram_disabled;
/* evictions that needed no write, only copies moved to the slow tier, only
 * copies given up, reads from the slow tier */
u32 b3_l2_kept,b3_l2_moved,b3_l2_lost,b3_l2_slow;

static u32 b3_spu_page_hash(const u8 *p){
  const u32 *w=(const u32*)p; u32 h=0x811c9dc5u;
  for(u32 j=0;j<1024;j+=B3_CHECK_STEP){ h=(h<<5)|(h>>27); h^=w[j]; }
  return h;
}
#ifndef B3_SPU_DEVICE
static int b3_spu_wait(u32 mask,u32 value){
  for(u32 i=0;i<500000u;i++) if((B3_SPU_STAT&mask)==value) return 1;
  return 0;
}
#endif
/* One page between RAM and a slot.  A failed SPU transfer turns the SPU
 * tier off here; the caller forgets its copies (b3_l2_drop). */
static B3_L2_CODE int b3_spu_copy(u32 slot,u8 *p,int write){
  if(slot>=B3_BACK_N || ((u32)p&3)) return 0;
#ifdef B3_VRAM_CACHE
  if(slot-B3_FAST_LO<B3_FAST_N) return b3_vram_disabled?0:b3_vram_transfer(slot-B3_FAST_LO,p,write);
  slot-=B3_SLOW_LO;
#endif
  if(b3_spu_disabled) return 0;
#ifdef B3_SPU_DEVICE                  /* host tests: a stand-in for DMA4 */
  return B3_SPU_DEVICE(slot,p,write);
#else
  u16 orig=B3_SPU_CTRL;
  u32 dp=B3_SPU_DPCR,dev=B3_SPU_DEV4;
  /* Do not take over an active transfer. Disable rather than fighting it. */
  if((orig&0x30)||(B3_SPU_D4_CH&0x01000000u)){
    b3_spu_disabled=1; b3_spu_errors++; return 0;
  }
  u32 mode=write?0x20u:0x30u; int ok=0;
  B3_SPU_U16(0x1f801dacu)=4;
  B3_SPU_DEV4=0x220931e1u; B3_SPU_DPCR=dp|0x00080000u;
  B3_SPU_CTRL=orig&~0x30u;
  if(!b3_spu_wait(0x30u,0)) goto done;
  B3_SPU_ADDR=(0x1000u+slot*4096u)>>3;
  B3_SPU_CTRL=(orig&~0x30u)|mode;
  if(!b3_spu_wait(0x30u,mode)) goto done;
  B3_SPU_D4_MA=(u32)p&0x1fffffu; B3_SPU_D4_BC=0x00400010u;
  B3_SPU_D4_CH=write?0x01000201u:0x01000200u;
  for(u32 j=0;j<500000u;j++) if(!(B3_SPU_D4_CH&0x01000000u)){ok=1;break;}
  if(ok&&write&&!b3_spu_wait(0x400u,0)) ok=0;
done:
  if(B3_SPU_D4_CH&0x01000000u) B3_SPU_D4_CH=0;
  B3_SPU_CTRL=orig;
  if(!b3_spu_wait(0x30u,orig&0x30u)) ok=0;
  /* DICR status bits are write-one-to-clear; acknowledge channel 4 only. */
  if(B3_SPU_DICR&0x10000000u) B3_SPU_DICR=(B3_SPU_DICR&0x00ffffffu)|0x10000000u;
  B3_SPU_DPCR=dp; B3_SPU_DEV4=dev;
  if(!ok){b3_spu_errors++;b3_spu_disabled=1;}
  return ok;
#endif
}
static inline u32 b3_l2_tier(u32 s){
#if B3_FAST_N
  return s-B3_FAST_LO<B3_FAST_N?0u:1u;
#else
  (void)s; return 1u;
#endif
}
static void b3_l2_unlink(u32 s){
  u32 p=b3_l2_pv[s], n=b3_l2_nx[s];
  b3_l2_nx[p]=(u8)n; b3_l2_pv[n]=(u8)p; b3_l2_ls[s]=0;
}
/* Slot s (in use) onto the list of its page's state, at the place of its b3_l2_used: searched from the newest end, so a copy used
 * just now costs one step. */
static B3_L2_CODE void b3_l2_place(u32 s){
  if(b3_l2_ls[s]) b3_l2_unlink(s);
  u32 o=b3_spu_owner[s], l=2u*b3_l2_tier(s)+(B3_L2_RESIDENT(o-1u)?0u:1u);
  u32 h=B3_BACK_N+l, p=b3_l2_pv[h], u=b3_l2_used[s];
  while(p!=h && (int)(b3_l2_used[p]-u)>0) p=b3_l2_pv[p];
  u32 n=b3_l2_nx[p];
  b3_l2_nx[s]=(u8)n; b3_l2_pv[s]=(u8)p; b3_l2_nx[p]=(u8)s; b3_l2_pv[n]=(u8)s; b3_l2_ls[s]=(u8)(l+1u);
}
/* Page pg came into a RAM frame or left it (rt.c pool_set, pool_drop): its copy, if it has one, changes lists. */
static inline void b3_l2_res(u32 pg){
  u32 s=b3_pg_slot[pg];
  if(s) b3_l2_place(s-1u);
}
/* Slot s counts as used at time u (rt.c read-ahead: a page that was never read is the first to go). */
static void b3_l2_age(u32 s,u32 u){ b3_l2_used[s]=u; b3_l2_place(s); }
static void b3_l2_free(u32 s){
  u32 o=b3_spu_owner[s];
  if(o){ b3_pg_slot[o-1]=0; b3_spu_owner[s]=0; if(b3_l2_ls[s]) b3_l2_unlink(s); b3_l2_nocc[b3_l2_tier(s)]--; }
}
/* The device of slot s is not used again: every copy on it is forgotten. */
static B3_L2_CODE void b3_l2_drop(u32 s){
  u32 lo=B3_SLOW_LO;
#if B3_FAST_N
  if(s-B3_FAST_LO<B3_FAST_N){ b3_vram_disabled=1; lo=B3_FAST_LO; s=B3_FAST_N; } else
#endif
  { b3_spu_disabled=1; s=B3_SPU_N; }
  for(u32 j=lo;j<lo+s;j++) b3_l2_free(j);
}
/* The slot of one tier that a new copy goes into: an empty one, else the oldest copy of a page that sits in RAM, else the oldest only
 * copy.  Never the copy of `wanted`, which is read next. */
static B3_L2_CODE u32 b3_l2_oldest(u32 lo,u32 n,u32 wanted){
  u32 t=b3_l2_tier(lo);
  if(b3_l2_nocc[t]<n){ for(u32 s=lo;s<lo+n;s++) if(!b3_spu_owner[s]) return s; }
  if(!b3_l2_ok) return B3_BACK_N;
  for(u32 l=2u*t;l<2u*t+2u;l++){
    u32 h=B3_BACK_N+l;
    for(u32 s=b3_l2_nx[h];s!=h;s=b3_l2_nx[s]) if(b3_spu_owner[s]!=wanted+1u) return s;
  }
  return B3_BACK_N;
}
/* Page pg (data d) into slot s, whatever that held. */
static B3_L2_CODE int b3_l2_put(u32 s,u32 pg,u8 *d){
  b3_l2_free(s);
  if(!b3_spu_copy(s,d,1)){ b3_l2_drop(s); return 0; }
  if(!b3_l2_ok){ for(u32 l=0;l<B3_L2_NL;l++) b3_l2_nx[B3_BACK_N+l]=b3_l2_pv[B3_BACK_N+l]=(u8)(B3_BACK_N+l); b3_l2_ok=1; }
  b3_spu_hash[s]=b3_spu_page_hash(d); b3_spu_owner[s]=pg+1; b3_pg_slot[pg]=s+1;
  b3_l2_used[s]=++b3_l2_now; b3_spu_writes++; b3_l2_nocc[b3_l2_tier(s)]++;
  b3_l2_place(s);
  return 1;
}
static int b3_l2_only(u32 s){
  u32 o=s<B3_BACK_N?b3_spu_owner[s]:0;
  return o && !B3_L2_RESIDENT(o-1);
}
/* The copy of page pg, if there is one, counts as used now: it is wanted soon (rt.c lv_block). */
static void b3_l2_touch(u32 pg){
  u32 s=b3_pg_slot[pg];
  if(s) b3_l2_age(s-1u,++b3_l2_now);
}
/* Page pg leaves its RAM frame (data d); `wanted` comes into that frame next. */
static void b3_spu_store(u32 pg,u8 *d,u32 wanted){
  if(pg==wanted) return;
  if(b3_pg_slot[pg]){ b3_l2_age(b3_pg_slot[pg]-1u,++b3_l2_now); b3_l2_kept++; return; }
  u32 s=B3_BACK_N;
#if B3_FAST_N
  if(!b3_vram_disabled){
    s=b3_l2_oldest(B3_FAST_LO,B3_FAST_N,wanted);
    if(b3_l2_only(s)){
      u32 t=b3_spu_disabled?B3_BACK_N:b3_l2_oldest(B3_SLOW_LO,B3_SPU_N,wanted);
      if(t==B3_BACK_N) b3_l2_lost++;
      else {
        u32 o=b3_spu_owner[s], used=b3_l2_used[s];
        if(!b3_spu_copy(s,B3_L2_BOUNCE,0) || b3_spu_page_hash(B3_L2_BOUNCE)!=b3_spu_hash[s]){
          b3_spu_errors++; b3_l2_drop(s); s=B3_BACK_N;
        } else {
          if(b3_l2_only(t)) b3_l2_lost++;
          b3_l2_free(s);
          if(b3_l2_put(t,o-1,B3_L2_BOUNCE)){ b3_l2_age(t,used); b3_l2_moved++; }
        }
      }
    }
  }
#endif
  if(s==B3_BACK_N){
    if(b3_spu_disabled) return;
    s=b3_l2_oldest(B3_SLOW_LO,B3_SPU_N,wanted);
    if(s==B3_BACK_N) return;
    if(b3_l2_only(s)) b3_l2_lost++;
  }
  b3_l2_put(s,pg,d);
}
/* Page pg into RAM (frame data d) from its copy; 0 = no usable copy, the
 * caller reads the disc. */
static int b3_spu_restore(u32 pg,u8 *d){
  u32 s=b3_pg_slot[pg];
  if(!s) return 0;
  s--;
  if(!b3_spu_copy(s,d,0)){ b3_l2_drop(s); return 0; }
  if(b3_spu_page_hash(d)!=b3_spu_hash[s]){ b3_spu_errors++; b3_l2_drop(s); return 0; }
  b3_spu_hits++;
#if B3_FAST_N
  if(s-B3_FAST_LO>=B3_FAST_N){
    b3_l2_slow++;
    if(!b3_vram_disabled){
      u32 f=b3_l2_oldest(B3_FAST_LO,B3_FAST_N,pg);
      if(f!=B3_BACK_N && (!b3_l2_only(f) || b3_l2_used[f]<b3_l2_used[s])){ b3_l2_free(s); return 1; }
    }
  }
#endif
  b3_l2_age(s,++b3_l2_now);
  return 1;
}
#endif
