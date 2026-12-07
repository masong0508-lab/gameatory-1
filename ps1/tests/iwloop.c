/* Run guest code twice from the same start, once with the interpreter alone and once with the native loops of
   guestblock.h (ps1/merged/iwloop.py), and compare the registers, the flags and all of guest memory.

   usage: iwloop IW.BIN RUNS.TXT
   RUNS.TXT: one run a line, hex words: pc flags r0 .. r14, then any of ADDR=VALUE (a 32-bit store before the run,
   guest or host address) and the word romhalf (every other 4 KiB ROM page needs the slow path).

   The PS1 runtime's memory picture is mapped at its own addresses (0x80000000, 2 MiB), so host addresses in guest
   registers are the ones the runtime uses: IWRAM 0x801f0000, EWRAM 0x801b0000, PAL/OAM/VRAM 0x80180000, IO
   0x8017f000.  Anything ip_direct does not reach goes through slow paths here that a native run must not take. */
#define _GNU_SOURCE
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include "interp.h"
#ifndef MAP_FIXED_NOREPLACE
#define MAP_FIXED_NOREPLACE 0x100000   /* Linux 4.17; older headers lack the name (an older kernel treats the address
                                          as a hint, and the check in main skips the test) */
#endif

#define MAP_AT 0x80000000ul
#define MAP_SIZE 0x200000ul
#define EW ((u8*)0x801b0000ul)
#define IW ((u8*)0x801f0000ul)
#define PAL ((u8*)0x80180000ul)
#define OAM ((u8*)0x80180400ul)
#define VRAM ((u8*)0x80181000ul)
static u8 rom[0x10000];
static int rom_half;
static unsigned slow_reads, slow_writes, io[0x100];

static const u8 *ip_direct(u32 ea){
  u32 r=ea>>24;
  if(r==3) return IW+(ea&0x7fffu);
  if(r==2) return EW+(ea&0x3ffffu);
  if(ea-0x80180000u<0x19000u || ea-0x801b0000u<0x48000u) return (const u8*)(unsigned long)ea;
  return 0;
}
static const u8 *ip_rdptr(u32 ea){
  u32 r=ea>>24;
  if(r==8||r==9) return rom_half && (ea>>12&1u) ? 0 : rom+(ea&0xffffu);
  return ip_direct(ea);
}
u32 ip_rd(u32 ea,u32 size){
  const u8 *p=ip_rdptr(ea); u32 v=0;
  if(!p){                                   /* the runtime's h_memrd: a ROM page from the disc, IO, guest VRAM */
    slow_reads++;
    if((ea>>24)==8||(ea>>24)==9) p=rom+(ea&0xffffu);
    else { for(u32 i=0;i<size;i++) v|=(u32)(u8)(io[(ea+i)&0xffu]+ea+i)<<8*i; return v; }
  }
  memcpy(&v,p,size); return v;
}
void ip_wr(u32 ea,u32 size,u32 val){
  u8 *p=(u8*)ip_direct(ea);
  if(p){ memcpy(p,&val,size); return; }
  slow_writes++; io[ea&0xffu]^=(u8)val;     /* IO and the rest: a record the comparison sees */
}
u32 ip_map(u32 v){
  if(v-0x02000000u<=0x40000u) return (u32)(unsigned long)EW+(v-0x02000000u);
  if(v-0x03000000u<0x01000000u) return (u32)(unsigned long)IW+(v&0x7fffu);
  if(v-0x04000000u<=0x400u) return 0x8017f000u+(v-0x04000000u);
  if(v-0x05000000u<=0x400u) return (u32)(unsigned long)PAL+(v-0x05000000u);
  if(v-0x06000000u<=0x18000u) return (u32)(unsigned long)VRAM+(v-0x06000000u);
  if(v-0x07000000u<=0x400u) return (u32)(unsigned long)OAM+(v-0x07000000u);
  return v;
}
u32 ip_is_host_iw(u32 a){ return (a-(u32)(unsigned long)IW<0x8000u)?0x03000000u+(a-(u32)(unsigned long)IW):0; }
u32 ip_lookup(u32 t){ (void)t; return 0; }
u32 ip_hle(IS*s,u32 t){ (void)s; (void)t; return 0; }
void ip_swi(IS*s,u32 n){ (void)s; (void)n; }
u32 ip_res_push(u32 sp,u32 lr){ (void)sp; return lr; }

#define IW_BLOCK_WORD(pc) (*(const volatile u32*)(IW+((pc)&0x7fffu)))
#include "interp.c"
#define IWL_IW IW
#define IWL_WORD(a) (*(const volatile u32*)(IW+((a)&0x7fffu)))
#define IWL_RDPTR(ea) ip_rdptr(ea)
#define IWL_WRPTR(ea) ((u8*)ip_direct(ea))
#define IWL_RD(ea,n) ip_rd(ea,n)
#define IWL_WR(ea,n,v) ip_wr(ea,n,v)
#define IWL_MAP(v) ip_map(v)
#define IW_LOOP_BODY 1
#include "guestblock.h"

static u8 image[0x8000], ref_mem[MAP_SIZE];
static unsigned char ref_io[sizeof io];

static void reset(unsigned seed,char *patches){
  memset((void*)MAP_AT,0,MAP_SIZE); memset(io,0,sizeof io); slow_reads=slow_writes=0;
  memcpy(IW,image,sizeof image);
  u32 x=seed*2654435761u+12345u;
  for(u8 *p=EW;p<EW+0x40000u;p++){ x=x*1103515245u+12345u; *p=(u8)(x>>16); }
  for(u8 *p=PAL;p<PAL+0x19000u;p++){ x=x*1103515245u+12345u; *p=(u8)(x>>16); }
  for(unsigned i=0;i<sizeof rom;i++){ x=x*1103515245u+12345u; rom[i]=(u8)(x>>16); }
  rom_half=0;
  for(char *t=strtok(patches," \t\n");t;t=strtok(0," \t\n")){
    if(!strcmp(t,"romhalf")){ rom_half=1; continue; }
    char *eq=strchr(t,'='); if(!eq){ fprintf(stderr,"bad token %s\n",t); exit(2); }
    u32 a=(u32)strtoul(t,0,16), v=(u32)strtoul(eq+1,0,16);
    u8 *p=(u8*)ip_direct(a); if(!p){ fprintf(stderr,"patch outside RAM: %08x\n",a); exit(2); }
    memcpy(p,&v,4);
  }
}

int main(int argc,char **argv){
  if(argc!=3){ fprintf(stderr,"usage: iwloop IW.BIN RUNS.TXT\n"); return 2; }
  void *m=mmap((void*)MAP_AT,MAP_SIZE,PROT_READ|PROT_WRITE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED_NOREPLACE,-1,0);
  if(m!=(void*)MAP_AT){ printf("SKIP: cannot map the runtime's addresses\n"); return 0; }
  FILE *f=fopen(argv[1],"rb"); if(!f||fread(image,1,sizeof image,f)!=sizeof image){ fprintf(stderr,"bad image\n"); return 2; } fclose(f);
  f=fopen(argv[2],"r"); if(!f){ fprintf(stderr,"no runs\n"); return 2; }
  char line[4096], copy[4096]; unsigned n=0, bad=0, native=0;
  while(fgets(line,sizeof line,f)){
    if(line[0]=='#'||line[0]=='\n') continue;
    IS start={0}; char *rest=line; u32 w[17];
    for(int i=0;i<17;i++) w[i]=(u32)strtoul(rest,&rest,16);
    start.pc=w[0]; start.f=w[1]; for(int i=0;i<15;i++) start.r[i]=w[2+i];
    IS a=start, b=start;
    strcpy(copy,rest); reset(n,copy);
    iw_loop_on=0; u32 sr=ip_stat_steps; u32 ha=interp_run(&a); sr=ip_stat_steps-sr;
    memcpy(ref_mem,(void*)MAP_AT,MAP_SIZE); memcpy(ref_io,io,sizeof io); unsigned rr=slow_reads, rw=slow_writes;
    strcpy(copy,rest); reset(n,copy);
    iw_loop_on=1; u32 r0=iw_loop_runs, b0=iw_loop_bails, w0=iw_loop_rows, sn=ip_stat_steps, nb=iw_block_steps;
    u32 hb=interp_run(&b); sn=ip_stat_steps-sn-(iw_block_steps-nb);      /* (the native block adds its steps to ip_stat_steps) */
    int same=ha==hb && !memcmp(a.r,b.r,15*4) && a.f==b.f && !memcmp(ref_mem,(void*)MAP_AT,MAP_SIZE) && !memcmp(ref_io,io,sizeof io)
             && rr==slow_reads && rw==slow_writes;
    printf("run %u: %s  end %08x  interpreted steps %u -> %u  native runs %u (bails %u) rows %u\n",n,same?"same":"DIFFERENT",hb,
           sr,sn,iw_loop_runs-r0,iw_loop_bails-b0,iw_loop_rows-w0);
    if(!same){
      bad++;
      for(int i=0;i<15;i++) if(a.r[i]!=b.r[i]) printf("  r%d %08x != %08x\n",i,a.r[i],b.r[i]);
      if(a.f!=b.f) printf("  flags %08x != %08x\n",a.f,b.f);
      for(unsigned long o=0,k=0;o<MAP_SIZE&&k<8;o++) if(ref_mem[o]!=((u8*)MAP_AT)[o]){ printf("  memory %08lx %02x != %02x\n",MAP_AT+o,ref_mem[o],((u8*)MAP_AT)[o]); k++; }
    }
    if(iw_loop_runs!=r0) native++;
    n++;
  }
  printf("%u runs, %u different, %u used the native loops\n",n,bad,native);
  return bad?1:0;
}
