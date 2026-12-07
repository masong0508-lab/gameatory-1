/* Milestone B stage B2 (PS1, -DMERGED_NATIVE): the runtime side of Stunt Fox compiled natively (ps1/merged/README.md).  Included by rt.c after
   interp_glue.h.  Code only: no Payback code or data.

   Guest -> native.  Payback reaches a Stunt Fox function through a call that the merged ROM's patches point into the mod's span (0x081aa8e0..):
   translated code takes RT_MISS -> h_miss -> not in the cold table -> interp_enter; interpreted code (Stunt Fox's own assembly hooks, which
   stay interpreted from the ROM: keyhook.s, guard.s, cart32.s, radiodec.s) takes its branch.  Both end in ip_hle(), which asks sf_hle() first:
   a guest address that sfnat_gen.c lists (a Stunt Fox C function compiled natively) is called natively with r0-r3 and the first twelve stack
   words as arguments, on the native stack, and r0/r1 take the result (AAPCS and MIPS O32 pass ints, pointers, structs and 64-bit values in the
   same words and pairs).
   Native -> guest.  A call of a Payback function (a constant or a pointer, irmem.py -> __sf_fnmap) or of Stunt Fox's assembly (guest stubs in
   sfnat_gen.c) is sf_guest_call(): the translated entry if there is one (ip_lookup loads its cold group), else the interpreter, with the guest
   stack the hook was entered with.  It may come back into native code (a Payback function calling a hook): the native stack then continues
   below the frame that made the call.
   Memory: sf_rd / sf_wr are the slow paths of sfmem.c (guest addresses: ROM pages, IO, guest-form RAM); host addresses never reach them. */
#ifndef SF_NAT_STACK_TOP
#error "MERGED_NATIVE needs the native stack (sfnat_place.h from ps1/merged/place.py)"
#endif
typedef unsigned long long u64;
extern const u32 sfnat_nent; extern const u32 sfnat_ent[][2]; extern u32 sf_ov_cur;
/* SF_NARG argument words cross each way: AAPCS and O32 both pass a struct by value (V3: three words) in the argument words, so a call such
   as city_scan(V3, V3, len, lim, range, *ray, *cand, *at) takes twelve; the words past the real ones are whatever the caller's stack holds. */
#define SF_NARG 16
extern u64 sf_call_on(u32 sp, u32 fn, const u32 *a);         /* below: switch to sp, fn(a[0..15]), switch back */
__asm__(".set push\n.set noreorder\n.set noat\n.text\n.globl sf_call_on\nsf_call_on:\n"
        "  addiu $4,$4,-96\n  sw $29,88($4)\n  sw $31,92($4)\n  move $29,$4\n  move $25,$5\n"
        "  lw $8,16($6)\n  lw $9,20($6)\n  lw $10,24($6)\n  lw $11,28($6)\n  lw $12,32($6)\n  lw $13,36($6)\n  lw $14,40($6)\n  lw $15,44($6)\n  sw $8,16($29)\n  sw $9,20($29)\n  sw $10,24($29)\n  sw $11,28($29)\n  sw $12,32($29)\n  sw $13,36($29)\n  sw $14,40($29)\n  sw $15,44($29)\n"
        "  lw $8,48($6)\n  lw $9,52($6)\n  lw $10,56($6)\n  lw $11,60($6)\n  sw $8,48($29)\n  sw $9,52($29)\n  sw $10,56($29)\n  sw $11,60($29)\n"
        "  lw $4,0($6)\n  lw $5,4($6)\n  lw $7,12($6)\n  lw $6,8($6)\n  jalr $25\n  nop\n"
        "  lw $31,92($29)\n  lw $29,88($29)\n  jr $31\n  nop\n.set pop\n");
u32 sf_gtarget, sf_gsp, sf_ns_cur, sf_depth, sf_calls_n, sf_gcalls_n, sf_gcalls_ip, sf_depth_max;
u32 sf_last_fn, sf_last_t, sf_last_lr, sf_last_r0, sf_prof_lines, sf_prof_f[16], sf_prof_l[16], sf_prof_n[16];

#ifdef SF_RD_PROF
/* TEST-ONLY (-DSF_RD_PROF, rig): native Stunt Fox's guest reads by outcome (0 ROM in a mapped page, 1 ROM page not mapped, 2 ROM misaligned,
   3 + the address's top byte for the rest) and the native call sites of the slow ones (ra, count; [63] counts the ones past a full table;
   the runtime's .bss has about 2 KiB to spare before .rtcold) */
u32 sfrp_n[20], sfrp_ra[64][2];
static __attribute__((noinline)) void sfrp_note(u32 ra){
  u32 h=(ra>>2)%63u;
  for(u32 i=0;i<63u;i++){ u32 j=(h+i)%63u; if(sfrp_ra[j][0]==ra){ sfrp_ra[j][1]++; return; } if(!sfrp_ra[j][0]){ sfrp_ra[j][0]=ra; sfrp_ra[j][1]=1; return; } }
  sfrp_ra[63][1]++;
}
#endif
u32 sf_rd(u32 a, u32 kind){
#ifdef SF_RD_PROF
  u32 ra=(u32)__builtin_return_address(0);
  if((a>>24)==8){ const u8*p=rom_pg[(a>>12)&0xfffu];
    sfrp_n[!p?1:(kind==4&&(a&3u))||(kind==2&&(a&1u))?2:0]++; if(!p||(kind==4&&(a&3u))||(kind==2&&(a&1u))) sfrp_note(ra); }
  else { sfrp_n[3+((a>>24)<16u?(a>>24):16u)]++; sfrp_note(ra); }
#endif
  if((a>>24)==8){ const u8*p=rom_pg[(a>>12)&0xfffu];
    if(p){ p+=a&4095u; if(kind==4){ if(!(a&3u)) return *(const u32*)p; } else if(kind==2){ if(!(a&1u)) return *(const u16*)p; } else return *p; } }
  return h_memrd(a,kind);
}
/* PS1 stock speed, round 3: the reads native Stunt Fox makes of guest addresses (sfmem.c __sf_ld8/16/32) come here, one entry per size.
   A walking picture makes about 3000 of them, a driving one 4000 to 5000, nearly all of ROM pages that are mapped: the C sf_rd above took
   about 33 instructions with empty delay slots for those (5 to 6 % of a walking picture's time), these take 16 (the load
   goes before the return: in its delay slot the caller's first instruction would still see the old v0).  The rest go on as before:
   ROM (a page not mapped, or a misaligned word) straight to rom_read (sf_rom_rd), anything else to h_memrd.  rom_pg is the fixed table at
   0x8002a000 (4096 words, 0 = not mapped). */
u32 sf_rom_rd(u32 a, u32 size){ return rom_read(a,size); }
extern u32 sf_rd8(u32 a), sf_rd16(u32 a), sf_rd32(u32 a);
#ifndef SF_RD_PROF
__asm__(".set push\n.set noreorder\n.set noat\n.text\n"
        ".globl sf_rd32\n.type sf_rd32,@function\nsf_rd32:\n"
        "  srl $8,$4,24\n  addiu $8,$8,-8\n  bnez $8,1f\n  srl $9,$4,10\n"
        "  andi $9,$9,0x3ffc\n  lui $10,0x8003\n  addu $10,$10,$9\n  lw $10,-0x6000($10)\n  andi $11,$4,0xfff\n"
        "  beqz $10,2f\n  andi $9,$4,3\n  bnez $9,2f\n  addu $10,$10,$11\n  lw $2,0($10)\n  jr $31\n  nop\n"
        "1: j h_memrd\n  addiu $5,$0,4\n"
        "2: j sf_rom_rd\n  addiu $5,$0,4\n"
        ".size sf_rd32,.-sf_rd32\n"
        ".globl sf_rd16\n.type sf_rd16,@function\nsf_rd16:\n"
        "  srl $8,$4,24\n  addiu $8,$8,-8\n  bnez $8,1f\n  srl $9,$4,10\n"
        "  andi $9,$9,0x3ffc\n  lui $10,0x8003\n  addu $10,$10,$9\n  lw $10,-0x6000($10)\n  andi $11,$4,0xfff\n"
        "  beqz $10,2f\n  andi $9,$4,1\n  bnez $9,2f\n  addu $10,$10,$11\n  lhu $2,0($10)\n  jr $31\n  nop\n"
        "1: j h_memrd\n  addiu $5,$0,2\n"
        "2: j sf_rom_rd\n  addiu $5,$0,2\n"
        ".size sf_rd16,.-sf_rd16\n"
        ".globl sf_rd8\n.type sf_rd8,@function\nsf_rd8:\n"
        "  srl $8,$4,24\n  addiu $8,$8,-8\n  bnez $8,1f\n  srl $9,$4,10\n"
        "  andi $9,$9,0x3ffc\n  lui $10,0x8003\n  addu $10,$10,$9\n  lw $10,-0x6000($10)\n  andi $11,$4,0xfff\n"
        "  beqz $10,2f\n  addu $10,$10,$11\n  lbu $2,0($10)\n  jr $31\n  nop\n"
        "1: j h_memrd\n  move $5,$0\n"
        "2: j sf_rom_rd\n  addiu $5,$0,1\n"
        ".size sf_rd8,.-sf_rd8\n"
        ".set pop\n");
#else
u32 sf_rd8(u32 a){ return sf_rd(a,0); }
u32 sf_rd16(u32 a){ return sf_rd(a,2); }
u32 sf_rd32(u32 a){ return sf_rd(a,4); }
#endif
/* A native store below 0x02000000 is a store into the GBA's BIOS area, which the GBA's bus ignores: ignored here as there, and counted with the
   outermost native function (diagnostic).  With eight argument words city_scan's result pointers came in as 0 and it stored to 4. */
u32 sf_bios_wr_n, sf_bios_wr_fn, sf_bios_wr_a;
void sf_wr(u32 a, u32 size, u32 v){
  if(a<0x02000000u){ sf_bios_wr_n++; sf_bios_wr_fn=sf_last_fn; sf_bios_wr_a=a; return; }
  h_memwr(a,size,v);
}
void *sf_resolve(u32 a, u32 *avail){
  if((a>>24)==8||(a>>24)==2||(a>>24)==3||(a>>24)==5||(a>>24)==6||(a>>24)==7) return resolve(a,avail);
  return 0;
}
/* PS1 stock speed (stuntfox/src/model.c, model_draw, native build only): n bytes of ROM, or of a host address, copied into a host buffer;
   0 for anything else, and the caller then reads as before.  A model's points, faces and normals are ROM const, and native code read them
   through sf_rd one value at a time: about 600 calls for a car, 3 % of a walking picture's time.  Each page comes in as sf_rd's would
   (rom_page: one not in RAM is fetched), and a page's part is copied before the next page is fetched. */
static void sf_cpy(u8 *d, const u8 *s, u32 k){
  if(!(((u32)d|(u32)s)&3u)) for(;k>=4u;k-=4u,d+=4,s+=4) *(u32*)d=*(const u32*)s;
  else if(!(((u32)d|(u32)s)&1u)) for(;k>=2u;k-=2u,d+=2,s+=2) *(u16*)d=*(const u16*)s;
  while(k--) *d++=*s++;
}
u32 sf_copy_in(void *dst, u32 a, u32 n){
  u8 *d=dst;
  if(a-0x80000000u<0x200000u){ if(n>0x80200000u-a) return 0; sf_cpy(d,(const u8*)a,n); return 1; }
  if((a>>24)!=8) return 0;
  u32 off=a&0x00ffffffu;
  if(n&&((off+n-1u)>>12)>=ROM_NPG) return 0;
  while(n){ u32 o=off&4095u, k=4096u-o; if(k>n) k=n; sf_cpy(d,rom_page(off>>12)+o,k); d+=k; off+=k; n-=k; }
  return 1;
}
/* PS1 stock speed (sfspan.c, the water span): a ROM range [a, a+n) that crosses one 4 KiB page edge, both pages in RAM at the same time.
   *lo: the host address of a, *hi: the host address of the second page's first byte; returns the length of the first part.  0: not such a
   range, or fetching the second page took the first page's frame twice running (rom_pg[] holds a page's frame only while it is mapped there). */
/* PS1 stock speed (sfspan.c): the host address of a ROM byte whose page is mapped now, else 0.  It never fetches: a check that a page resolved
   before other pages were resolved is still where it was. */
const u8 *sf_mapped(u32 a){
  if((a>>24)!=8) return 0;
  u32 off=a&0x00ffffffu;
  if((off>>12)>=ROM_NPG) return 0;
  const u8 *p=rom_pg[off>>12];
  return p?p+(off&4095u):0;
}
u32 sf_resolve_pair(u32 a, u32 n, const u8 **lo, const u8 **hi){
  if((a>>24)!=8||n>4096u) return 0;
  u32 off=a&0x00ffffffu, pg=off>>12, k=4096u-(off&4095u);
  if(k>=n||pg+1u>=ROM_NPG) return 0;
  for(int t=0;t<2;t++){
    const u8 *p=rom_page(pg), *q=rom_page(pg+1u);
    if(rom_pg[pg]==p){ *lo=p+(off&4095u); *hi=q; return k; }
  }
  return 0;
}
/* A function of a set that takes turns in the slot (natbuild.py OVERLAYS) has its set k in the low bits of its entry: it runs natively
   only while set k is loaded (sf_ov_cur, sfnat_gen.c), and is interpreted from the ROM otherwise. */
void *sf_native_of(u32 a){
  u32 g=a&~1u, lo=0, hi=sfnat_nent;
  if (hi && g < sfnat_ent[0][0])
    return 0;
  while(lo<hi){ u32 m=(lo+hi)>>1; u32 v=sfnat_ent[m][0];
    if(v==g){ u32 p=sfnat_ent[m][1], k=p&3u; if(k&&k!=sf_ov_cur) return 0; return (void*)(p&~3u); }
    if(v<g) lo=m+1; else hi=m; }
  return 0;
}
static inline u32 sf_cur_sp(void){ u32 s; __asm__ volatile("move %0,$29":"=r"(s)); return s; }
/* a native call with guest arguments a[0..SF_NARG-1], from wherever the runtime is (interpreter stack, RT_CC stack, the native stack itself) */
static u64 sf_native_call(u32 fn, const u32 *a, u32 gsp){
  u32 keep_gsp=sf_gsp, sp=sf_cur_sp(), nsp;
  if(sp-SF_NAT_STACK_LO<SF_NAT_STACK_TOP-SF_NAT_STACK_LO) nsp=sp-64;      /* already on the native stack (an interpreted guest call from native code) */
  else nsp=sf_depth?sf_ns_cur:SF_NAT_STACK_TOP;
  if(nsp-SF_NAT_STACK_LO<0x400u||nsp>SF_NAT_STACK_TOP) fatal_screen("NATIVE STACK: ",nsp);
  sf_gsp=gsp; sf_depth++; if(sf_depth>sf_depth_max) sf_depth_max=sf_depth; sf_calls_n++; sf_last_fn=fn;
  u32 t0=sf_depth==1?(*(volatile u32*)0x1F801110)&0xffffu:0;
  u64 r=sf_call_on(nsp&~7u,fn,a);
  if(sf_depth==1){ u32 dl=((*(volatile u32*)0x1F801110)-t0)&0xffffu; sf_prof_lines+=dl; u32 i=0;      /* TEST/diagnostic: hblank lines in native calls from the guest, by function */
    for(;i<16&&sf_prof_f[i]&&sf_prof_f[i]!=fn;i++){}
    if(i<16){ sf_prof_f[i]=fn; sf_prof_l[i]+=dl; sf_prof_n[i]++; } }
  sf_depth--; sf_gsp=keep_gsp;
  return r;
}
#ifdef SF_OV_LO
/* Stock speed, B3 phase 4 (natbuild.py OVERLAYS, place.py): sets of native Stunt Fox code take turns in the slot [SF_OV_LO, +SF_OV_SIZE).
   Set 1 (air) is the one the game needs while merge.c's mode is FLY (flying, space, the hangar), set 2 (ground) otherwise; with a third
   set (SF_OV_ROOM_HOST, station.c's stw.room), set 3 in mode FLY while that byte is not 0 (Fox Station's rooms).
   present() calls this at every picture; with no native code running (sf_depth 0) a set that is not the needed one is replaced from the
   disc.  OVL.BIN (build.sh) starts with a directory sector: "OVL1", n, then for each set its first sector, sector count, byte count and
   word sum; the images follow.  While a set is being read (sf_ov_cur 0), and for good after a set came back wrong twice or the directory
   is wrong, the sets' functions run interpreted (sfnat_gen.c stubs, sf_native_of): slower, never wrong. */
extern const u32 CD_OV_LBA;
u32 sf_ov_loads, sf_ov_bad, sf_ov_dead, sf_ov_dir[4*SF_OV_N];
static void sf_ov_check(void){
  if(sf_depth||!CD_OV_LBA) return;
  u32 want=*(volatile u8*)SF_OV_MODE_HOST==SF_OV_MODE_AIR?1u:2u;
#ifdef SF_OV_ROOM_HOST
  if(want==1u&&*(volatile u8*)SF_OV_ROOM_HOST) want=SF_OV_ROOM_SET;   /* (in mode FLY: inside the station's rooms) */
#endif
  if(want>SF_OV_N||want==sf_ov_cur||(sf_ov_dead>>want&1u)) return;
  u32 *slot=(u32*)SF_OV_LO;
  sf_ov_cur=0;
  if(!sf_ov_dir[1]){
    cd_read(CD_OV_LBA,1,(u8*)slot);
    if(slot[0]!=0x314c564fu||slot[1]!=SF_OV_N){ sf_ov_bad++; sf_ov_dead=~0u; dbg("OVL.BIN: bad directory\n"); return; }
    for(u32 i=0;i<4*SF_OV_N;i++) sf_ov_dir[i]=slot[2+i];
  }
  const u32 *d=sf_ov_dir+4*(want-1);
  if(!d[1]||d[1]*2048u>SF_OV_SIZE||d[2]>d[1]*2048u||(d[2]&3u)){ sf_ov_bad++; sf_ov_dead|=1u<<want; return; }
  for(int t=0;t<2;t++){
    cd_read(CD_OV_LBA+d[0],d[1],(u8*)slot);
    u32 sum=0; for(u32 i=0;i<d[2]/4u;i++) sum+=slot[i];
    if(sum==d[3]){ flush_icache(); sf_ov_cur=want; sf_ov_loads++; return; }
    sf_ov_bad++;
  }
  sf_ov_dead|=1u<<want; dbg("OVL.BIN: set "); dec(want); dbg("read wrong twice: interpreted from now on\n");
}
#if defined(SF_OV_SPACE_HOST) && defined(LD_BLOCK)
/* Stock speed, round 3: the pages that flying and space read, in one go when the game goes up.  Space reads about 30 pages that the
   city never reads (its planets, the station outside, their code), and each came from the disc the first time it was read, a seek of
   about 126 ms: one and a half a second over the first half minute in space.  Flying over the city reads about 260 pages in its first
   twenty seconds, most of them the city's, a hundred of them from the disc (two and a half seeks a second).  The space block SPACE.BIN
   and the flight block FLIGHT.BIN (build.sh SPLIST, FLLIST: what space and flying read, coldest first) are read as the level block is
   (rt.c lv_block), the space block when the game reaches space (merge.c's mode FLY outside the station's rooms with in_space set), the
   flight block when it flies over a city (mode FLY, not in space, not in the rooms), each coming from any other state.  A block's pages
   that are in RAM or the store already count as used and cost nothing; the others make room. */
extern const u32 CD_SP_LBA, CD_FL_LBA;
static u32 sf_sp_was, sf_fl_was;
static void sf_mode_blocks(void){
  if(sf_depth) return;
  u32 air=*(volatile u8*)SF_OV_MODE_HOST==SF_OV_MODE_AIR;
#ifdef SF_OV_ROOM_HOST
  if(*(volatile u8*)SF_OV_ROOM_HOST) air=0;
#endif
  u32 sp=air && *(volatile u8*)SF_OV_SPACE_HOST, fl=air && !sp;
  if(sp && !sf_sp_was && CD_SP_LBA) lv_block(CD_SP_LBA);
  if(fl && !sf_fl_was && CD_FL_LBA) lv_block(CD_FL_LBA);
  sf_sp_was=sp; sf_fl_was=fl;
}
#define SF_MODE_BLOCKS() sf_mode_blocks()
#endif
#endif
#ifndef SF_MODE_BLOCKS
#define SF_MODE_BLOCKS() ((void)0)
#endif
/* __builtin_return_address(0) in native Stunt Fox (natbuild.py): the guest's lr of the entry being run */
void *__sf_guest_lr(void){ return (void*)sf_last_lr; }
/* ip_hle's first question: is t a Stunt Fox function compiled natively?  then run it and return to the guest lr */
extern const u32 sfnat_niw; extern const u32 sfnat_iw[][2];
static int sf_hle(IS*s,u32 t){
  void*f=sf_native_of(t);
  if(!f&&(t>>24)==3&&s->r[14]-0x081b0000u<0x00100000u){      /* Stunt Fox's IWRAM code, called by Stunt Fox (interpreted from the ROM) */
    u32 g=t&~1u; for(u32 i=0;i<sfnat_niw;i++) if(sfnat_iw[i][0]==g){ f=(void*)sfnat_iw[i][1]; break; } }
  if(!f) return 0;
  sf_last_t=t; sf_last_lr=s->r[14]; sf_last_r0=s->r[0];
  u32 a[SF_NARG], sp=s->r[13];
  for(int i=0;i<4;i++) a[i]=s->r[i];
  for(int i=0;i<SF_NARG-4;i++) a[4+i]=ip_rd(sp+4*i,4);
  u64 r=sf_native_call((u32)f,a,sp);
  s->r[0]=(u32)r; s->r[1]=(u32)(r>>32); s->r[2]=s->r[3]=0; s->r[12]=0;
  s->pc=s->r[14];
  return 1;
}
/* native -> guest: t is the guest entry (bit 0: Thumb), a[0..SF_NARG-1] the arguments */
u64 sf_guest_call(u32 t, const u32 *a){
  IS s; for(int i=0;i<16;i++) s.r[i]=0; s.f=0; s.ev=0;
  for(int i=0;i<4;i++) s.r[i]=a[i];
  u32 gsp=(sf_gsp-64u)&~7u;
  for(int i=0;i<SF_NARG-4;i++) ip_wr(gsp+4*i,4,a[4+i]);
  s.r[13]=gsp;
  u32 keep=sf_ns_cur; sf_ns_cur=sf_cur_sp()-256u; sf_gcalls_n++;
  u32 h=ip_lookup(t&~1u);
  if(!h){ sf_gcalls_ip++; interp_target=t&~1u; h=(u32)interp_enter; }     /* not translated: through interp_enter, as RT_MISS does (it returns to lr) */
  ip_call(&s,h);
  sf_ns_cur=keep;
  return (u64)s.r[0]|(u64)s.r[1]<<32;
}
/* a call through __sf_fnmap to a guest address: the arguments are this function's (O32: a0-a3, then the caller's stack words) */
u64 sf_gthunk(u32 a0, u32 a1, u32 a2, u32 a3, u32 a4, u32 a5, u32 a6, u32 a7, u32 a8, u32 a9, u32 a10, u32 a11, u32 a12, u32 a13, u32 a14, u32 a15){
  u32 t=sf_gtarget; u32 a[SF_NARG]={a0, a1, a2, a3, a4, a5, a6, a7, a8, a9, a10, a11, a12, a13, a14, a15};
  return sf_guest_call(t,a);
}
