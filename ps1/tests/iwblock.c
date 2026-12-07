/* Exercise the production interpreter and the generated synthetic block side by side. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "interp.c"

static u32 code[8192];
static unsigned char data[2048];
static int patch_next;

u32 ip_rd(u32 addr,u32 width)
{
    u32 value=0;
    const unsigned char *from=addr>>24==3 ? (const unsigned char*)code+(addr&32767u) : data+(addr&2047u);
    memcpy(&value,from,width);
    return value;
}

void ip_wr(u32 addr,u32 width,u32 value)
{
    memcpy(data+(addr&2047u),&value,width);
    if(patch_next){
        code[0x88/4]=0xe2826004u; /* replace the next guest instruction */
        patch_next=0;
    }
}

u32 ip_map(u32 value){return value;}
u32 ip_lookup(u32 target){(void)target;return 0;}
u32 ip_is_host_iw(u32 addr){(void)addr;return 0;}
u32 ip_hle(IS *state,u32 target){(void)state;(void)target;return 0;}
void ip_swi(IS *state,u32 number){(void)state;(void)number;}
u32 ip_res_push(u32 sp,u32 lr){(void)sp;return lr;}

#define IW_BLOCK_WORD(pc) (code[((pc)&32767u)/4])
#include "guestblock.h"

static void reset(const u32 *original,int mutation,unsigned flags)
{
    memcpy(code,original,sizeof code);
    if(mutation==1) code[0x98/4]=0xe2833002u;  /* different operation */
    if(mutation==3) code[0x88/4]=0xe5754004u;  /* immediate negative read */
    if(mutation==4){                           /* register copies written over block words: run in the block */
        code[0x84/4]=0xe1a03004u;              /* mov r3,r4 */
        code[0xa0/4]=0xe1a04003u;              /* mov r4,r3 */
        code[0xfc/4]=0xe1a06005u;              /* mov r6,r5 (the last word) */
    }
    if(mutation==5){                           /* copies the block leaves to the interpreter */
        code[0x84/4]=0xe1b03004u;              /* movs r3,r4 (flags) */
        code[0x94/4]=0x01a03004u;              /* moveq r3,r4 (condition) */
        code[0xa4/4]=0xe1a03104u;              /* mov r3,r4,lsl #2 (shift) */
        code[0xb4/4]=0xe1a0300fu;              /* mov r3,pc (r15) */
    }
    patch_next=mutation==2;
    ip_km=0;
    for(unsigned i=0;i<sizeof data;i++) data[i]=(unsigned char)(7*i+flags);
}

static void compare(const u32 *original,int mutation,unsigned flags,unsigned entry)
{
    IS state={0};
    state.pc=0x03000080u+4*entry;
    state.f=flags<<28;
    for(unsigned i=0;i<16;i++) state.r[i]=i*17;
    state.r[5]=0x02000080u;
    state.r[7]=0x02000240u;
    IS reference=state;
    unsigned char expected[sizeof data];
    reset(original,mutation,flags);
    while(reference.pc!=0x03000100u) assert(!interp_step(&reference));
    memcpy(expected,data,sizeof expected);
    reset(original,mutation,flags);
    unsigned used=0,stepped=0;
    while(state.pc!=0x03000100u){
        if(iw_try_block(&state)) used++;
        else { assert(!interp_step(&state)); stepped++; }
    }
    assert(used && !memcmp(&state,&reference,sizeof state));
    if(mutation==0||mutation==4) assert(used==1 && !stepped);
    if(mutation==5) assert(stepped>=(entry<=1?4u:3u));   /* 0x84 is before the later entries */
    assert(!memcmp(data,expected,sizeof data));
}

int main(int argc,char **argv)
{
    assert(argc==2);
    u32 original[8192];
    FILE *input=fopen(argv[1],"rb");
    assert(input && fread(original,1,sizeof original,input)==sizeof original);
    fclose(input);
    for(unsigned entry=0;entry<4;entry++)
        for(unsigned flags=0;flags<16;flags++)
            for(int mutation=0;mutation<6;mutation++)
                compare(original,mutation,flags,entry);
    IS state={.pc=0x03000080};
    ip_km=2;
    assert(!iw_try_block(&state) && state.pc==0x03000080);
    ip_km=0;
    state.pc|=1;
    assert(!iw_try_block(&state) && state.pc==0x03000081);
    return 0;
}
