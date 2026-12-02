/* ROM-free exercise of every ARM/Thumb register-list encoding. The expected
   address, order and writeback are computed independently of the interpreter
   iteration strategy. All memory accesses go through a checked fixture. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "interp.c"

#define PC 0x08000000u
#define BASE 0x02000100u
static u32 opcode, width, count, at, values[16], direction;
#ifdef B3_IP_CACHE
const unsigned char *rom_pg[4096];
#endif
static unsigned long cases;
static void check(int ok, const char *what){if(!ok){fprintf(stderr,"case %lu opcode %08x: %s\n",cases,opcode,what);exit(1);}}
u32 ip_rd(u32 addr,u32 size){
    if(addr==PC){check(size==width,"opcode width");return opcode;}
    check(direction && size==4 && addr==at+4*count && count<16,"ordered data read");
    return values[count++];
}
void ip_wr(u32 addr,u32 size,u32 value){
    check(!direction && size==4 && addr==at+4*count && count<16,"ordered data write");
    check(value==values[count++],"stored register value");
}
u32 ip_res_push(u32 sp,u32 lr){return lr;}
u32 ip_map(u32 a){return a;}
u32 ip_lookup(u32 a){return 0;}
void ip_call(IS*s,u32 a){}
void ip_swi(IS*s,u32 a){}
u32 ip_is_host_iw(u32 a){return 0;}
u32 ip_arm_code(u32 a){return 0;}
u32 ip_hle(IS*s,u32 a){return 0;}
static IS initial(int thumb){IS s={.pc=PC|(u32)thumb,.f=IF_C|IF_V};for(u32 i=0;i<16;i++)s.r[i]=0x11220000u+i*0x101u;s.r[13]=BASE;return s;}
static void compare(IS*s, IS*want,u32 expected){
    ip_km=0;count=0;check(interp_step(s)==0,"defined transfer");
    check(count==expected,"number of memory accesses");
    check(!memcmp(s,want,sizeof *s),"registers, flags, PC and event");cases++;
}
static void arm(u32 list,u32 rn,u32 load,u32 pre,u32 up,u32 wb){
    IS s=initial(0);s.r[rn]=BASE;IS want=s;want.pc+=4;
    width=4;direction=load;opcode=0xe8000000u|(pre<<24)|(up<<23)|(wb<<21)|(load<<20)|(rn<<16)|list;
    unsigned ids[16],n=0;for(unsigned i=0;i<16;i++)if(list&(1u<<i))ids[n++]=i;
    u32 span=4*(n?n:16),next=up?BASE+span:BASE-span;
    at=up?BASE+4*pre:BASE-span+4*!pre;
    if(!n){ids[0]=15;n=1;}
    for(unsigned j=0;j<n;j++){
        u32 i=ids[j];
        if(load){values[j]=0x10001003u+4*j;if(i==15){want.pc=values[j]&~3u;want.ev=3;}else want.r[i]=values[j];}
        else values[j]=(i==15)?PC+12:(i==rn&&j&&wb)?next:s.r[i];
    }
    if(wb&&(!load||!(list&(1u<<rn))))want.r[rn]=next;
    compare(&s,&want,n);
}
static void thumb_stack(u32 list,u32 load,u32 extra){
    IS s=initial(1),want=s;want.pc+=2;
    width=2;direction=load;opcode=0xb400u|(load<<11)|(extra<<8)|list;
    unsigned ids[9],n=0;for(unsigned i=0;i<8;i++)if(list&(1u<<i))ids[n++]=i;
    if(extra)ids[n++]=load?15:14;
    at=load?BASE:BASE-4*n;want.r[13]=load?BASE+4*n:at;
    for(unsigned j=0;j<n;j++){
        u32 i=ids[j];if(load){values[j]=0x10001000u+4*j;if(i==15){want.pc=values[j]|1u;want.ev=3;}else want.r[i]=values[j];}else values[j]=s.r[i];
    }
    compare(&s,&want,n);
}
static void thumb_multi(u32 list,u32 rn,u32 load){
    IS s=initial(1);s.r[rn]=BASE;IS want=s;want.pc+=2;
    width=2;direction=load;opcode=0xc000u|(load<<11)|(rn<<8)|list;at=BASE;
    unsigned ids[8],n=0;for(unsigned i=0;i<8;i++)if(list&(1u<<i))ids[n++]=i;
    if(!n){values[0]=load?0x10001000u:PC+6;want.r[rn]=BASE+0x40;if(load){want.pc=values[0]|1u;want.ev=3;}compare(&s,&want,1);return;}
    u32 next=BASE+4*n;
    for(unsigned j=0;j<n;j++){u32 i=ids[j];if(load)want.r[i]=values[j]=0x10001000u+4*j;else values[j]=(i==rn&&j)?next:s.r[i];}
    if(!load||!(list&(1u<<rn)))want.r[rn]=next;
    compare(&s,&want,n);
}
int main(void){
    /* Both a low and high base register, all lists, four directions, both
       load/store and writeback settings. Empty lists retain ARM7TDMI rules. */
    for(u32 list=0;list<=0xffffu;list++)for(u32 mode=0;mode<16;mode++){
        arm(list,3,mode&1,(mode>>1)&1,(mode>>2)&1,(mode>>3)&1);
        arm(list,13,mode&1,(mode>>1)&1,(mode>>2)&1,(mode>>3)&1);
    }
    for(u32 list=0;list<256;list++)for(u32 load=0;load<2;load++){
        thumb_stack(list,load,0);thumb_stack(list,load,1);
        for(u32 rn=0;rn<8;rn++)thumb_multi(list,rn,load);
    }
    printf("%lu ordered transfer cases passed\n",cases);return 0;
}
