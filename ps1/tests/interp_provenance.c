/* Synthetic guest instructions exercise the production ARM/Thumb interpreter.
   Include it here so all legal provenance masks can be seeded without a runtime API. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "interp.c"

#define OUTER_PC 0x08000000u
#define INNER_PC 0x08000100u
#define HOST_RETURN 0x80010100u
#define ARM_NOP 0xe1a00000u
#define THUMB_NOP 0x46c0u

typedef struct {
    u32 start, width;
    const u32 *opcodes;
    size_t count;
} Program;

static Program programs[2];
static unsigned swi_count;
#ifdef B3_IP_CACHE
const unsigned char *rom_pg[4096];
static unsigned opcode_fallbacks, lookups, hle_checks;
#endif

static void expect(const char *what, u32 actual, u32 expected)
{
    if (actual != expected) {
        fprintf(stderr, "%s: got %#x, expected %#x\n", what, actual, expected);
        exit(1);
    }
}

u32 ip_rd(u32 addr, u32 width)
{
#ifdef B3_IP_CACHE
    opcode_fallbacks++;
#endif
    for (size_t i = 0; i < sizeof programs / sizeof programs[0]; ++i) {
        const Program *program = &programs[i];
        if (width == program->width && addr >= program->start) {
            u32 offset = addr - program->start;
            if (offset % width == 0 && offset / width < program->count)
                return program->opcodes[offset / width];
        }
    }
    fprintf(stderr, "unexpected guest read at %#x (width %u)\n", addr, width);
    exit(1);
}

void ip_wr(u32 addr, u32 width, u32 value)
{
    fprintf(stderr, "unexpected guest write at %#x (width %u, value %#x)\n",
            addr, width, value);
    exit(1);
}

u32 ip_map(u32 value)
{
    /* Test the observable difference between a folded base and integer data. */
    if (value == 0x02000000u)
        return 0x801b0000u;
    if (value == 0x03000000u)
        return 0x801f0000u;
    return value;
}

u32 ip_res_push(u32 sp, u32 lr) { (void)sp; return lr; }
u32 ip_lookup(u32 target) {
    (void)target;
#ifdef B3_IP_CACHE
    lookups++;
#endif
    return 0;
}
u32 ip_is_host_iw(u32 addr) { (void)addr; return 0; }
u32 ip_hle(IS *state, u32 target) {
    (void)state; (void)target;
#ifdef B3_IP_CACHE
    hle_checks++;
#endif
    return 0;
}

static void test_all_masks(void)
{
    static const struct {
        u32 opcode, width, new_reg, immediate, flags;
    } cases[] = {
        {ARM_NOP,    4, 15, 0,    IF_N | IF_C | IF_V},
        {THUMB_NOP,  2, 15, 0,    IF_N | IF_C | IF_V},
        {0xe3a0e065, 4, 14, 0x65, IF_N | IF_C | IF_V}, /* mov lr,#0x65 */
        {0x2742,     2,  7, 0x42, IF_C | IF_V},        /* movs r7,#0x42 */
    };
    static const u32 mismatches[] = {
        0, 0x7fff, 0x5555, 0x2aaa,
        1u << 0, 1u << 1, 1u << 2, 1u << 3, 1u << 4,
        1u << 5, 1u << 6, 1u << 7, 1u << 8, 1u << 9,
        1u << 10, 1u << 11, 1u << 12, 1u << 13, 1u << 14,
    };

    for (size_t instruction = 0; instruction < sizeof cases / sizeof cases[0]; ++instruction) {
        u32 opcode = cases[instruction].opcode;
        u32 width = cases[instruction].width;
        u32 new_reg = cases[instruction].new_reg;
        u32 immediate = cases[instruction].immediate;
        u32 new_bit = new_reg < 15 ? 1u << new_reg : 0;
        u32 pc = OUTER_PC | (width == 2);
        programs[0] = (Program){OUTER_PC, width, &opcode, 1};

        for (u32 mask = 0; mask < 0x8000u; ++mask) {
            for (size_t change = 0; change < sizeof mismatches / sizeof mismatches[0]; ++change) {
                u32 changed = mismatches[change];
                IS state = {.pc = pc, .ev = 3, .f = IF_N | IF_C | IF_V};
                state.r[15] = 0x12345678u;
                for (u32 reg = 0; reg < 15; ++reg) {
                    ip_kv[reg] = reg + 1;
                    state.r[reg] = reg + 1 + ((changed & (1u << reg)) ? 19 : 0);
                }
                ip_km = mask;

                /* The input pattern supplies the differing bits independently.
                   A MOV immediate establishes its destination after invalidation. */
                u32 expected = (mask & ~changed) | new_bit;
                u32 undefined = interp_step(&state);
                if (ip_km != expected) {
                    fprintf(stderr, "opcode %#x, input mask %#x, mismatches %#x\n",
                            opcode, mask, changed);
                    expect("live provenance mask", ip_km, expected);
                }
                expect("undefined instruction", undefined, 0);
                expect("next guest PC", state.pc, pc + width);
                expect("branch event", state.ev, 0);
                expect("guest flags", state.f, cases[instruction].flags);
                expect("guest r15 scratch", state.r[15], 0x12345678u);
                for (u32 reg = 0; reg < 15; ++reg) {
                    u32 before = reg + 1 + ((changed & (1u << reg)) ? 19 : 0);
                    expect("guest register", state.r[reg], reg == new_reg ? immediate : before);
                    expect("saved immediate", ip_kv[reg], reg == new_reg ? immediate : reg + 1);
                }
            }
        }
    }
}

/* Independent ARM condition definitions, all flag and condition values. */
static u32 reference_cond(u32 cc, u32 f)
{
    int n=!!(f&IF_N), z=!!(f&IF_Z), c=!!(f&IF_C), v=!!(f&IF_V);
    const int truth[] = {z,!z,c,!c,n,!n,v,!v,c&&!z,!c||z,n==v,n!=v,!z&&n==v,z||n!=v,1,0};
    return truth[cc];
}

static void test_conditions_and_lists(void)
{
    for (u32 cc=0; cc<16; ++cc) for (u32 nibble=0; nibble<16; ++nibble) {
        u32 flags=nibble<<28, answer=reference_cond(cc,flags);
        /* Keep low flag bits irrelevant; exercise production ARM MOV. */
        expect("condition result",cond_ok(cc,flags|0x1234),answer);
        u32 op=(cc<<28)|0x03a00042u;
        programs[0]=(Program){OUTER_PC,4,&op,1};
        IS s={.pc=OUTER_PC,.f=flags,.r={[0]=0x99}};
        ip_km=0;
        expect("ARM condition defined",interp_step(&s),0);
        expect("conditional ARM MOV",s.r[0],answer?0x42:0x99);
        expect("ARM flags unchanged",s.f,flags);
        if(cc<14) {
            op=0xd002u|(cc<<8); /* conditional Thumb branch, +4 */
            programs[0]=(Program){OUTER_PC,2,&op,1};
            s.pc=OUTER_PC|1u; s.f=flags; ip_km=0;
            expect("Thumb branch defined",interp_step(&s),0);
            expect("conditional Thumb branch",s.pc,OUTER_PC+(answer?9:3));
            expect("Thumb branch event",s.ev,answer?3:0);
        }
    }
    for (u32 list=0; list<=0xffffu; ++list) {
        u32 count=0;
        for(u32 bit=0;bit<16;++bit) count+=(list>>bit)&1u;
        expect("register list popcount",popcnt16(list),count);
    }
}

static void test_guest_writes(void)
{
    static const u32 thumb[] = {
        0x2003,     /* movs r0,#3 */
        0x3000,     /* adds r0,#0 */
        0x0601,     /* lsls r1,r0,#24 */
        0x3001,     /* adds r0,#1 */
        0x3801,     /* subs r0,#1 */
        0x0602,     /* lsls r2,r0,#24 */
        0x2002,     /* movs r0,#2 */
        0x0603,     /* lsls r3,r0,#24 */
        0x4770,     /* bx lr */
    };
    static const u32 arm[] = {
        0xe3a00003, /* mov r0,#3 */
        0xe2800000, /* add r0,r0,#0 */
        0xe1a01c00, /* mov r1,r0,lsl #24 */
        0xe2800001, /* add r0,r0,#1 */
        0xe2400001, /* sub r0,r0,#1 */
        0xe1a02c00, /* mov r2,r0,lsl #24 */
        0xe3a00002, /* mov r0,#2 */
        0xe1a03c00, /* mov r3,r0,lsl #24 */
        0xe12fff1e, /* bx lr */
    };

    for (u32 width = 2; width <= 4; width += 2) {
        int is_thumb = width == 2;
        size_t count = is_thumb ? sizeof thumb / sizeof thumb[0] : sizeof arm / sizeof arm[0];
        programs[0] = (Program){OUTER_PC, width, is_thumb ? thumb : arm, count};
        IS state = {.pc = OUTER_PC | is_thumb, .r = {[14] = HOST_RETURN}};
        expect("guest return", interp_run(&state), HOST_RETURN);
        expect("same-value write preserves folding", state.r[1], 0x801f0000u);
        expect("restoring a previous value does not restore folding", state.r[2], 0x03000000u);
        expect("new immediate establishes folding", state.r[3], 0x801b0000u);
    }
}

/* Immediate writes to PC must not index the 15-register provenance array;
   mapped values and condition-failed MOVs do not introduce new provenance. */
static void test_immediate_edges(void)
{
    const u32 ops[]={0xe3a0f004u,0xe3a00402u,0x03a01003u};
    IS s={.pc=OUTER_PC,.r={[0]=0x99,[1]=0x44,[15]=0x12345678}};
    ip_km=1u<<1; ip_kv[1]=0x44;
    programs[0]=(Program){OUTER_PC,4,ops,3};
    expect("MOV PC defined",interp_step(&s),0);
    expect("MOV PC target",s.pc,4);
    expect("MOV PC branch",s.ev,3);
    expect("MOV PC no provenance",ip_km,1u<<1);
    s.pc=OUTER_PC+4;
    expect("mapped MOV defined",interp_step(&s),0);
    expect("mapped MOV value",s.r[0],0x801b0000u);
    expect("mapped MOV no new provenance",ip_km,1u<<1);
    s.pc=OUTER_PC+8; s.f=0;
    expect("predicated MOV defined",interp_step(&s),0);
    expect("predicated MOV value unchanged",s.r[1],0x44);
    expect("predicated MOV keeps old provenance",ip_km,1u<<1);
}

void ip_swi(IS *state, u32 number)
{
    (void)state;
    expect("nested-run SWI number", number, 5);
    ++swi_count;
    IS nested = {.pc = INNER_PC, .r = {[0] = 3, [14] = HOST_RETURN}};
    expect("nested run return", interp_run(&nested), HOST_RETURN);
    expect("nested run starts with its own mask", nested.r[1], 0x03000000u);
    expect("nested run can establish provenance", nested.r[2], 0x801b0000u);
}

static void test_nested_run(void)
{
    static const u32 outer[] = {
        0x2003, /* movs r0,#3 */
        0x2402, /* movs r4,#2 */
        0xdf05, /* swi 5 */
        0x0601, /* lsls r1,r0,#24 */
        0x0602, /* lsls r2,r0,#24 */
        0x061e, /* lsls r6,r3,#24 */
        0x0625, /* lsls r5,r4,#24 */
        0x4770, /* bx lr */
    };
    static const u32 inner[] = {
        0xe1a01c00, /* mov r1,r0,lsl #24 */
        0xe3a00002, /* mov r0,#2 */
        0xe1a02c00, /* mov r2,r0,lsl #24 */
        0xe3a03002, /* mov r3,#2 */
        0xe12fff1e, /* bx lr */
    };

    programs[0] = (Program){OUTER_PC, 2, outer, sizeof outer / sizeof outer[0]};
    programs[1] = (Program){INNER_PC, 4, inner, sizeof inner / sizeof inner[0]};
    IS state = {.pc = OUTER_PC | 1, .r = {[3] = 2, [14] = HOST_RETURN}};
    expect("outer run return", interp_run(&state), HOST_RETURN);
    expect("nested execution occurred", swi_count, 1);
    expect("outer provenance restored", state.r[1], 0x801f0000u);
    expect("outer saved value restored across steps", state.r[2], 0x801f0000u);
    expect("nested provenance stays local", state.r[6], 0x02000000u);
    expect("unrelated outer register still folds", state.r[5], 0x801b0000u);

    /* A nested call starting with an empty mask may create its own
       provenance; neither it nor a top-level return may leak that mask. */
    static const u32 empty_outer[] = {0xdf05, 0x0601, 0x4770};
    programs[0]=(Program){OUTER_PC,2,empty_outer,3};
    state=(IS){.pc=OUTER_PC|1,.r={[0]=2,[14]=HOST_RETURN}};
    ip_km=0;
    expect("empty outer run return",interp_run(&state),HOST_RETURN);
    expect("empty outer run has no folded immediate",state.r[1],0x02000000u);
    expect("empty top-level mask restored",ip_km,0);
    expect("second nested execution",swi_count,2);
}

#ifdef B3_IP_CACHE
static void test_rom_dispatch(void)
{
    /* MOVS r0,#5; SUBS r0,#1; BNE loop; BX lr. */
    static const unsigned short rom[] = {0x2005, 0x3801, 0xd1fd, 0x4770};
    static const u32 fallback[] = {0x2005, 0x3801, 0xd1fd, 0x4770};
    IS s = {.pc = OUTER_PC | 1, .r = {[14] = HOST_RETURN}};
    rom_pg[0] = (const unsigned char *)rom;
    expect("resident ROM return", interp_run(&s), HOST_RETURN);
    expect("ROM loop completion", s.r[0], 0);
    expect("direct instruction fetches", opcode_fallbacks, 0);
    expect("one ROM lookup across four branches", lookups, 1);
    expect("one HLE check across four branches", hle_checks, 1);

    /* Once the page leaves RAM the old host pointer must no longer be read. */
    rom_pg[0] = 0;
    programs[0] = (Program){OUTER_PC, 2, fallback, 4};
    s.pc = OUTER_PC | 1;
    expect("evicted ROM return", interp_run(&s), HOST_RETURN);
    expect("evicted instructions take the ordinary read path", opcode_fallbacks, 12);
    expect("ROM dispatch decision survived eviction", lookups, 1);

    /* A RAM branch can later name a different overlay. Check every iteration. */
    programs[0].start = 0x03000000u;
    s.pc = programs[0].start | 1;
    expect("mutable RAM return", interp_run(&s), HOST_RETURN);
    expect("RAM lookups", lookups, 5);
    expect("RAM HLE checks", hle_checks, 5);
}
#endif

int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (strcmp(argv[1], "masks") == 0)
        test_all_masks();
    else if (strcmp(argv[1], "conditions") == 0)
        test_conditions_and_lists();
    else if (strcmp(argv[1], "writes") == 0) {
        test_guest_writes();
        test_immediate_edges();
    }
    else if (strcmp(argv[1], "nested") == 0)
        test_nested_run();
#ifdef B3_IP_CACHE
    else if (strcmp(argv[1], "dispatch") == 0)
        test_rom_dispatch();
#endif
    else
        return 2;
    return 0;
}
