#!/usr/bin/env python3
"""Specialize the loops around a repeated ARM block from the owner's private IWRAM input.

iwblock.py finds the block of writable IWRAM that the game patches and then runs (one row of pixel pairs; the
game plants a 'bx' at the row's end) and specializes its instructions.  The loops around that block (each pass
sets up a row, enters the block, comes back through the planted 'bx' and counts down) still ran in the
interpreter, at roughly 250 cycles an instruction on the R3000A.

This module writes C for those loops.  Each static loop head that leads into the block is an entry of
iw_try_loop(), which runs the loops, the block and the code after them with the guest registers in C locals,
row after row, until control leaves the instructions it covers.  Guards:

  - the covered static words must equal the image's words each time the function is entered (an overlay or
    a patch makes it decline: the interpreter runs the code);
  - each block instruction checks its live word before it runs (an offset the game patches is read from the
    live word, as in iwblock.py); the planted 'bx rN' or 'b' goes to a covered label, any other word ends
    the native run;
  - an access that is not a plain load or store of RAM or of a resident ROM page (the interpreter would call
    h_memrd/h_memwr) ends the native run before the instruction, so the function calls nothing that can
    reach the disc, the hardware or another interpreter run;
  - a store into a covered static word ends the native run after the instruction;
  - an instruction the generator does not cover (interp.c would remember an immediate, or a form it does not
    translate) ends the native run before it;
  - the interpreter enters only with no immediate provenance (interp.c ip_km 0), and no covered instruction
    creates any, so the shift folding of interp.c never applies inside the native run.

Wherever a native run ends, the interpreter carries on from that instruction with the registers and flags as
the interpreter itself would have them.  The semantics follow interp.c arm_step, including the folding of
pc-relative literal words to host addresses (ip_map).  The generated function is compiled in the runtime
(interp_glue.h defines IW_LOOP_BODY and the IWL_ memory macros); interp.c calls it at the loop heads.  Only the
generator belongs in source control: its output holds the game's code and stays in the build directory.
"""

from dataclasses import dataclass, field
import re
import struct

IW_BASE = 0x03000000
IW_SIZE = 0x8000
CONDITIONS = ('fz', '!fz', 'fc', '!fc', 'fn', '!fn', 'fv', '!fv', 'fc&&!fz', '!fc||fz',
              'fn==fv', 'fn!=fv', '!fz&&fn==fv', 'fz||fn!=fv', '1', '0')
MAX_STATIC = 160
BAIL = '@BAIL@'      # ends the native run before the instruction (nothing of it has happened)
SITE, LABEL = '@SITE@', '@LABEL@'   # a slow access site of the block and its return label (numbered by generate)
AFTER = '@AFTER@'    # ends the native run after the instruction


class ReadsPc(Exception):
    """An instruction of the block reads r15: block instructions have no constant address."""


def ror(value, amount):
    amount &= 31
    return ((value >> amount) | (value << (32 - amount))) & 0xffffffff if amount else value


def is_region_constant(value):
    """True if interp_glue.h ip_map changes the value (a GBA RAM, IO, palette, VRAM or OAM address)."""
    return any((value - base) & 0xffffffff <= size for base, size in
               ((0x02000000, 0x40000), (0x04000000, 0x400), (0x05000000, 0x400), (0x06000000, 0x18000),
                (0x07000000, 0x400))) or (value - 0x03000000) & 0xffffffff < 0x01000000


@dataclass
class Insn:
    """One covered instruction: C statements and how control leaves it."""
    code: str = ''
    kind: str = 'seq'          # seq, branch (to target), exit (a jump the interpreter takes: pc in xpc, ev 3)
    target: int = 0
    cond: int = 14
    literals: list = field(default_factory=list)   # addresses of the pc-relative literal words it loads


def reg(n, pc, extra=8):
    """A register operand read; r15 reads as the instruction's address + extra."""
    if n != 15:
        return f'r{n}'
    if pc is None:
        raise ReadsPc()
    return f'0x{(pc + extra) & 0xffffffff:08x}u'


def shift_imm(kind, value, amount, need_carry):
    """(expression, carry statement) of interp.c sh_imm for a constant type and amount; value is a C name."""
    carry = ''
    if kind == 0:
        if amount == 0:
            return value, ''
        if need_carry:
            carry = f'shc=({value}>>{32 - amount})&1u;'
        return f'({value}<<{amount})', carry
    if kind == 1:
        if amount == 0:
            return '0u', (f'shc={value}>>31;' if need_carry else '')
        if need_carry:
            carry = f'shc=({value}>>{amount - 1})&1u;'
        return f'({value}>>{amount})', carry
    if kind == 2:
        if amount == 0:
            return f'(u32)((s32){value}>>31)', (f'shc={value}>>31;' if need_carry else '')
        if need_carry:
            carry = f'shc=({value}>>{amount - 1})&1u;'
        return f'(u32)((s32){value}>>{amount})', carry
    if amount == 0:                                       # RRX
        return f'(({value}>>1)|(fc<<31))', (f'shc={value}&1u;' if need_carry else '')
    if need_carry:
        carry = f'shc=({value}>>{amount - 1})&1u;'
    return f'(({value}>>{amount})|({value}<<{32 - amount}))', carry


def data_processing(word, pc):
    op = (word >> 21) & 15
    rn = (word >> 16) & 15
    rd = (word >> 12) & 15
    setflags = (word >> 20) & 1
    immediate = (word >> 25) & 1
    logical = op in (0, 1, 8, 9, 12, 13, 14, 15)
    compare = 8 <= op <= 11
    if compare and not setflags:
        if immediate and op in (8, 10):
            return Insn()                                  # interp.c: no effect
        return None                                        # MSR and MRS forms and the rest of that space
    lines = []
    need_carry = logical and setflags
    b_value = None
    if immediate:
        rotate = ((word >> 8) & 15) * 2
        b_value = ror(word & 255, rotate)
        if op == 13 and rd != 15 and not is_region_constant(b_value):
            return None                                    # interp.c remembers the immediate (ip_km)
        if need_carry:
            lines.append(f'shc={b_value >> 31}u;' if rotate else 'shc=fc;')
        lines.append(f't1={reg(rn, pc)}; t2=0x{b_value:08x}u;')
    else:
        rm = word & 15
        kind = (word >> 5) & 3
        if word & 16:                                      # shift by a register: interp.c reads pc as + 12 here
            rs = (word >> 8) & 15
            lines.append(f'shc=fc; t2=iwl_shreg({kind},{reg(rm, pc, 12)},{reg(rs, pc, 12)},&shc); t1={reg(rn, pc, 12)};')
        else:
            amount = (word >> 7) & 31
            if need_carry:
                lines.append('shc=fc;')
            lines.append(f't3={reg(rm, pc)};')
            b, carry = shift_imm(kind, 't3', amount, need_carry)
            if carry:
                lines.append(carry)
            lines.append(f't1={reg(rn, pc)}; t2={b};')
    if logical:
        lines.append('res=' + {0: 't1&t2', 8: 't1&t2', 1: 't1^t2', 9: 't1^t2', 12: 't1|t2', 13: 't2',
                               14: 't1&~t2', 15: '~t2'}[op] + ';')
        if setflags:
            lines.append('fn=res>>31; fz=res==0; fc=shc;')
    else:
        # interp.c addc(x, y, carry in): SUB/CMP = x + ~y + 1, RSB, ADD/CMN, ADC, SBC, RSC
        x, y, carry_in = {2: ('t1', '~t2', '1u'), 3: ('t2', '~t1', '1u'), 4: ('t1', 't2', '0u'), 5: ('t1', 't2', 'fc'),
                          6: ('t1', '~t2', 'fc'), 7: ('t2', '~t1', 'fc'), 10: ('t1', '~t2', '1u'),
                          11: ('t1', 't2', '0u')}[op]
        if setflags:
            lines.append(f'{{ u32 ax={x}, ay={y}, sx=ax+ay, cx=sx<ax; res=sx+{carry_in}; cx|=res<sx; '
                         f'fv=((ax^res)&(ay^res))>>31; fc=cx; fn=res>>31; fz=res==0; }}')
        else:
            lines.append(f'res={x}+{y}+{carry_in};')
    if compare:
        return Insn(code=' '.join(lines))
    insn = Insn()
    if op == 13 and immediate and is_region_constant(b_value):
        lines.append('res=IWL_MAP(res);')                  # a region base: interp.c folds it (ip_map)
    if rd == 15:
        lines.append('xpc=res&~3u; xev=3;')
        insn.kind = 'exit'
    else:
        lines.append(f'r{rd}=res;')
    insn.code = ' '.join(lines)
    return insn


def load(width, address, signed=False, slow=False):
    """Statements loading width bits from the address in C name address into res, as interp.c ld8/ld16/ld16s/ld32.
    An address with no plain pointer ends the native run before the instruction, or with slow, is read through
    ip_rd as interp.c reads it."""
    if slow:
        # the miss goes to the function's one ip_rd call (slowrd), which comes back to this site's label (SITE/LABEL:
        # numbered by the generator) with the value in res
        a = address
        def site(ea, size, kind):
            return (f'p=IWL_RDPTR({ea}); if(p) res=*(const {kind}*)p; else {{ sa={ea}; sz={size}u; sk={SITE}; goto slowrd; }} '
                    f'S{LABEL}: ;')
        if width == 8:
            return site(a, 1, 'u8') + (' res=(u32)(s32)(s8)res;' if signed else '')
        if width == 16 and signed:
            return (f'if({a}&1u){{ {site(a, 1, "u8")} res=(u32)(s32)(s8)res; }} '
                    f'else {{ {site(a, 2, "u16")} res=(u32)(s32)(s16)res; }}')
        if width == 16:
            return site(f'({a}&~1u)', 2, 'u16') + f' if({a}&1u) res=(res>>8)|(res<<24);'
        return site(f'({a}&~3u)', 4, 'u32') + f' if({a}&3u){{ u32 n=8u*({a}&3u); res=(res>>n)|(res<<(32u-n)); }}'
    if width == 8:
        return f'p=IWL_RDPTR({address}); if(!p) {BAIL} res={"(u32)(s32)*(const s8*)p" if signed else "*p"};'
    if width == 16 and signed:
        return (f'if({address}&1u){{ p=IWL_RDPTR({address}); if(!p) {BAIL} res=(u32)(s32)*(const s8*)p; }} '
                f'else {{ p=IWL_RDPTR({address}); if(!p) {BAIL} res=(u32)(s32)*(const s16*)p; }}')
    if width == 16:
        return (f'p=IWL_RDPTR({address}&~1u); if(!p) {BAIL} res=*(const u16*)p; '
                f'if({address}&1u) res=(res>>8)|(res<<24);')
    return (f'p=IWL_RDPTR({address}&~3u); if(!p) {BAIL} res=*(const u32*)p; '
            f'if({address}&3u){{ u32 n=8u*({address}&3u); res=(res>>n)|(res<<(32u-n)); }}')


def store(width, address, value, slow=False):
    """Statements storing like interp.c st8/st16/st32; hit is set if the store changed a covered static word.
    With slow, an address with no plain pointer is written through ip_wr as interp.c writes it (and nothing is
    covered, so no hit)."""
    if slow:
        a = address
        def site(ea, size, kind, v):
            return (f'q=IWL_WRPTR({ea}); if(q) *({kind}*)q=({kind})({value}); '
                    f'else {{ sa={ea}; sz={size}u; sv={v}; sk={SITE}; goto slowwr; }} S{LABEL}: ;')
        if width == 8:
            return site(a, 1, 'u8', f'({value})&0xffu')
        if width == 16:
            return site(f'({a}&~1u)', 2, 'u16', f'({value})&0xffffu')
        return site(f'({a}&~3u)', 4, 'u32', value)
    if width == 8:
        return f'q=IWL_WRPTR({address}); if(!q) {BAIL} *q=(u8)({value}); hit=IWL_HIT(q);'
    if width == 16:
        return f'q=IWL_WRPTR({address}&~1u); if(!q) {BAIL} *(u16*)q=(u16)({value}); hit=IWL_HIT(q);'
    return f'q=IWL_WRPTR({address}&~3u); if(!q) {BAIL} *(u32*)q={value}; hit=IWL_HIT(q);'


def single_transfer(word, pc, live_offset=False, slow=False):
    if word & 0x02000010 == 0x02000010:
        return None                                        # undefined
    rn = (word >> 16) & 15
    rd = (word >> 12) & 15
    is_load = word & (1 << 20)
    byte = word & (1 << 22)
    up = word & (1 << 23)
    pre = word & (1 << 24)
    writeback = not pre or word & (1 << 21)
    if rn == 15 and writeback:
        return None
    lines = [f't1={reg(rn, pc)};']
    if word & (1 << 25):
        offset, _ = shift_imm((word >> 5) & 3, 't3', (word >> 7) & 31, False)
        lines.append(f't3={reg(word & 15, pc)}; t2=t1{"+" if up else "-"}{offset};')
    elif live_offset:
        lines.append('t2=(iw&0x800000u)?t1+(iw&4095u):t1-(iw&4095u);')
    else:
        lines.append(f't2=t1{"+" if up else "-"}{word & 4095}u;')
    lines.append(f't3={"t2" if pre else "t1"};')
    insn = Insn()
    if is_load:
        lines.append(load(8 if byte else 32, 't3', slow=slow))
        if rn == 15 and not word & (1 << 25) and pre and not byte:
            lines.append('res=IWL_MAP(res);')              # a literal pool word (interp.c)
            insn.literals.append((pc + 8 + ((word & 4095) if up else -(word & 4095))) & 0xffffffff)
        if writeback:
            lines.append(f'r{rn}=t2;')
        if rd == 15:
            lines.append('xpc=res&~3u; xev=3;')
            insn.kind = 'exit'
        else:
            lines.append(f'r{rd}=res;')
    else:
        lines.append(f't1={reg(rd, pc, 12)};')
        lines.append(store(8 if byte else 32, 't3', 't1', slow=slow))
        if writeback:
            lines.append(f'r{rn}=t2;')
        if not slow:
            lines.append(f'if(hit) {AFTER}')
    insn.code = ' '.join(lines)
    return insn


def halfword_transfer(word, pc, slow=False):
    rn = (word >> 16) & 15
    rd = (word >> 12) & 15
    is_load = word & (1 << 20)
    up = word & (1 << 23)
    pre = word & (1 << 24)
    writeback = not pre or word & (1 << 21)
    if word & (1 << 22):
        offset = f'{((word >> 4) & 0xf0) | (word & 15)}u'
    elif word & 15 == 15:
        return None
    else:
        offset = f'r{word & 15}'
    if rn == 15 and writeback:
        return None
    lines = [f't1={reg(rn, pc)}; t2=t1{"+" if up else "-"}{offset}; t3={"t2" if pre else "t1"};']
    insn = Insn()
    if is_load:
        kind = (word >> 5) & 3
        lines.append(load(8, 't3', signed=True, slow=slow) if kind == 2 else load(16, 't3', signed=kind == 3, slow=slow))
        if writeback:
            lines.append(f'r{rn}=t2;')
        if rd == 15:
            lines.append('xpc=res&~3u; xev=3;')
            insn.kind = 'exit'
        else:
            lines.append(f'r{rd}=res;')
    else:
        lines.append(f't1={reg(rd, pc, 12)};')
        lines.append(store(16, 't3', 't1', slow=slow))
        if writeback:
            lines.append(f'r{rn}=t2;')
        if not slow:
            lines.append(f'if(hit) {AFTER}')
    insn.code = ' '.join(lines)
    return insn


def block_transfer(word, pc):
    """LDM/STM of 1..16 registers; an unaligned base or words that are not one contiguous RAM run are left to interp.c."""
    rn = (word >> 16) & 15
    registers = [i for i in range(16) if word >> i & 1]
    if rn == 15 or not registers:
        return None
    n = len(registers)
    up = word & (1 << 23)
    pre = word & (1 << 24)
    writeback = word & (1 << 21)
    lines = [f't1=r{rn};']
    if up:
        lines.append(f't2={"t1+4u" if pre else "t1"}; t3=t1+{4 * n}u;')
    else:
        lines.append(f't2=t1-{4 * n - (0 if pre else 4)}u; t3=t1-{4 * n}u;')
    insn = Insn()
    if word & (1 << 20):
        lines.append(f'p=IWL_RDPTR(t2); if(!p || (t2&3u) || IWL_RDPTR(t2+{4 * n - 4}u)!=p+{4 * n - 4}) {BAIL}')
        for k, i in enumerate(registers):
            lines.append(f'{"res" if i == 15 else f"r{i}"}=((const u32*)p)[{k}];')
        if writeback and rn not in registers:
            lines.append(f'r{rn}=t3;')
        if 15 in registers:
            lines.append('xpc=res&~3u; xev=3;')
            insn.kind = 'exit'
    else:
        lines.append(f'q=IWL_WRPTR(t2); if(!q || (t2&3u) || IWL_WRPTR(t2+{4 * n - 4}u)!=q+{4 * n - 4}) {BAIL}')
        first = True
        for k, i in enumerate(registers):
            value = reg(15, pc, 12) if i == 15 else ('t3' if i == rn and not first and writeback else f'r{i}')
            lines.append(f'((u32*)q)[{k}]={value};')
            first = False
        lines.append(f'hit=IWL_HITN(q,{4 * n}u);')
        if writeback:
            lines.append(f'r{rn}=t3;')
        lines.append(f'if(hit) {AFTER}')
    insn.code = ' '.join(lines)
    return insn


def decode(word, pc, live_offset=False, slow=False):
    """The covered form of the word at pc, or None if the interpreter has to run it.
    pc None: an instruction of the block (no constant address); live_offset: its immediate load/store offset
    is read from the live word (iw); slow: loads and stores with no plain pointer go through ip_rd/ip_wr."""
    cond = word >> 28
    if cond == 15:
        return Insn()                                      # never runs (interp.c cond_ok)
    group = (word >> 25) & 7
    insn = None
    try:
        if group in (0, 1):
            if group == 0 and word & 0x0ffffff0 == 0x012fff10:
                insn = Insn(code=f'xpc={reg(word & 15, pc)}; xev=3;', kind='exit')
            elif group == 0 and word & 0x0fc000f0 == 0x00000090:
                rd, rn, rs, rm = (word >> 16) & 15, (word >> 12) & 15, (word >> 8) & 15, word & 15
                accumulate = word & (1 << 21)
                if 15 not in (rd, rs, rm) and not (accumulate and rn == 15):
                    code = f'res=r{rm}*r{rs};' + (f' res+=r{rn};' if accumulate else '')
                    if word & (1 << 20):
                        code += ' fn=res>>31; fz=res==0;'
                    insn = Insn(code=code + f' r{rd}=res;')
            elif group == 0 and word & 0x90 == 0x90:
                if word & 0x60:
                    insn = halfword_transfer(word, pc, slow)
            else:
                insn = data_processing(word, pc)
        elif group in (2, 3):
            immediate_offset = not word & (1 << 25) and (word >> 16) & 15 != 15
            insn = single_transfer(word, pc, live_offset and immediate_offset, slow)
        elif group == 4:
            insn = block_transfer(word, pc)
        elif group == 5 and not word & (1 << 24):
            if pc is None:
                return None
            offset = word & 0xffffff
            if offset & 0x800000:
                offset -= 1 << 24
            insn = Insn(kind='branch', target=(pc + 8 + 4 * offset) & 0xffffffff)
    except ReadsPc:
        return None
    if insn is None:
        return None
    insn.cond = cond
    return insn


def word_at(data, address):
    return struct.unpack_from('<I', data, address - IW_BASE)[0]


def in_image(address):
    return IW_BASE <= address < IW_BASE + IW_SIZE and not address & 3


def branches_to(data, address, target):
    """True if the instruction at address is an unconditional 'b target'."""
    if not in_image(address):
        return False
    insn = decode(word_at(data, address), address)
    return insn is not None and insn.kind == 'branch' and insn.cond == 14 and insn.target == target


def reaches_block(data, head, start, end):
    """True if the straight path from head (conditional instructions fall through) reaches 'b start' with every
    instruction covered."""
    address = head
    for _ in range(64):
        if not in_image(address) or start <= address < end:
            return False
        insn = decode(word_at(data, address), address)
        if insn is None or insn.kind == 'exit' and insn.cond == 14:
            return False
        if insn.kind == 'branch' and insn.cond == 14:
            if insn.target == start:
                return True
            address = insn.target
            continue
        address += 4
    return False


def loop_heads(data, start, end):
    """The static loop heads that lead into the block: for each 'b start' outside it, the target of the first
    backward branch after it, if the path from there reaches the block."""
    heads = []
    for address in range(IW_BASE, IW_BASE + IW_SIZE, 4):
        if start <= address < end or not branches_to(data, address, start):
            continue
        for later in range(address + 4, min(address + 4 * 48, IW_BASE + IW_SIZE), 4):
            nxt = decode(word_at(data, later), later)
            if nxt is None or nxt.kind == 'exit' and nxt.cond == 14:
                break
            if nxt.kind == 'branch' and nxt.target <= address and not start <= nxt.target < end:
                if nxt.target not in heads and reaches_block(data, nxt.target, start, end):
                    heads.append(nxt.target)
                break
    return sorted(heads)


def cover(data, start, end, heads):
    """The static instructions the native run executes: everything reachable from the loop heads (and from the
    instruction after each of their 'b start', where the planted branch comes back), never below the lowest
    head; then the code after the block's end, as far as it falls through.  None: the run ends there."""
    floor = min(heads)
    covered = {}
    work = list(heads)
    while work:
        address = work.pop()
        while in_image(address) and address >= floor and address not in covered and not start <= address < end:
            insn = decode(word_at(data, address), address)
            covered[address] = insn
            if insn is None or len(covered) > MAX_STATIC:
                break
            if insn.kind == 'branch':
                if not start <= insn.target < end:
                    work.append(insn.target)
                if insn.cond == 14:
                    if insn.target == start:
                        work.append(address + 4)
                    break
            elif insn.kind == 'exit' and insn.cond == 14:
                break
            address += 4
    address = end
    while in_image(address) and address not in covered and len(covered) <= MAX_STATIC:
        insn = decode(word_at(data, address), address)
        covered[address] = insn
        if insn is None or insn.kind in ('branch', 'exit') and insn.cond == 14:
            break
        address += 4
    if end not in covered:
        covered[end] = None
    return covered


def return_labels(data, start, covered, heads):
    """Covered addresses a planted branch may come back to: those a word of the image holds (the literal the
    game loads as the return address) and those after a loop's 'b start'."""
    words = set(struct.unpack('<%dI' % (len(data) // 4), data))
    return sorted(a for a, insn in covered.items()
                  if insn is not None and a not in heads and (a in words or branches_to(data, a - 4, start)))


def resolve(code, here, after):
    return code.replace(BAIL, f'{{ xpc={here}; xev=0; goto out; }}').replace(AFTER, f'{{ xpc={after}; xev=0; goto out; }}')


def generate(data, start, end, period, loops=False):
    """C for the native block [start, end) of the given period (IW_LOOP_AVAILABLE 0 if it cannot be covered).
    loops: also the static loops around it (larger code; IW_LOOP_AVAILABLE 0 if none qualifies)."""
    heads, covered = [], {}
    if loops:
        heads = loop_heads(data, start, end)
        covered = cover(data, start, end, heads) if heads else {}
        if not heads or len(covered) > MAX_STATIC:
            return '#define IW_LOOP_AVAILABLE 0\n'
    slow = not loops
    template = []
    for i in range(period):
        word = word_at(data, start + 4 * i)
        insn = decode(word, None, live_offset=True, slow=slow)
        mask = 0xffffffff
        if insn is not None and ((word >> 25) & 7) == 2 and (word >> 16) & 15 != 15:
            mask = ~((1 << 23) | 4095) & 0xffffffff        # the offset is read from the live word
        if insn is not None and insn.kind != 'seq':
            insn = None
        template.append((word & mask, mask, insn))
    if all(insn is None for _, _, insn in template):
        return '#define IW_LOOP_AVAILABLE 0\n'
    static = sorted(a for a, insn in covered.items() if insn is not None)
    labels = return_labels(data, start, covered, heads) if loops else []

    body = []        # (address, None) marks where an address's label goes, (None, line) a line
    used = set(heads) | set(labels) | ({end} if loops else set())
    for address in sorted(covered):
        insn = covered[address]
        body.append((address, None))
        here, after = f'0x{address:08x}u', f'0x{address + 4:08x}u'
        if insn is None:
            body.append((None, f'  xpc={here}; xev=0; goto out;'))
            continue
        code = insn.code
        if insn.kind == 'branch':
            if start <= insn.target < end:
                code += f' dpc=0x{insn.target:08x}u; goto block;'
            elif covered.get(insn.target) is not None:
                code += f' goto L_{insn.target:08x};'
                used.add(insn.target)
            else:
                code += f' xpc=0x{insn.target:08x}u; xev=3; goto out;'
        elif insn.kind == 'exit':
            code += ' goto out;'
        code = resolve(code, here, after)
        body.append((None, f'  if({CONDITIONS[insn.cond]}){{ {code} }}' if insn.cond != 14 else f'  {code}'))
        if insn.kind in ('branch', 'exit') and insn.cond == 14:
            continue
        nxt = address + 4
        if start <= nxt < end:
            body.append((None, f'  dpc=0x{nxt:08x}u; goto block;'))
        elif nxt not in covered:
            body.append((None, f'  xpc=0x{nxt:08x}u; xev=0; goto out;'))

    # the guest registers and flags the function keeps in C locals: all of them with the loops; for the block alone,
    # those its instructions use (entry and exit cost a RAM load and store each; a planted copy or branch reaches
    # the others in s->r)
    if loops:
        regs, flags = list(range(15)), 'nzcv'
    else:
        text = ' '.join(insn.code + ' ' + CONDITIONS[insn.cond] for _, _, insn in template if insn is not None)
        regs = sorted({int(n) for n in re.findall(r'\br(\d+)\b', text)})
        flags = ''.join(f for f in 'nzcv' if re.search(r'\bf' + f + r'\b', text))
    bit = {'n': 31, 'z': 30, 'c': 29, 'v': 28}
    fmask = sum(1 << bit[f] for f in flags)
    at_end = f'goto L_{end:08x};' if loops else f'{{ xpc=0x{end:08x}u; xev=0; goto out; }}'

    out = []
    w = out.append
    w('/* the native IWRAM block' + (' and the loops around it' if loops else '') +
      ' (ps1/merged/iwloop.py): private generated code for the matching image */')
    w('#define IW_LOOP_AVAILABLE 1')
    w(f'#define IW_LOOP_STATIC {1 if loops else 0}      /* 1: static code is covered (interp_glue.h checks the entries at boot) */')
    entry = f'((pc)-0x{start:08x}u<0x{end - start:x}u && !((pc)&3u))'
    w('#define IW_LOOP_ENTRY(pc) (' + '||'.join([entry] + [f'(pc)==0x{h:08x}u' for h in heads]) + ')')
    w('#ifdef IW_LOOP_BODY')
    w('u32 iw_loop_on=1, iw_loop_runs, iw_loop_bails, iw_loop_rows, iw_block_hits, iw_block_steps;')
    if loops:
        lo, hi = static[0], static[-1] + 4
        bitmap = bytearray((((hi - lo) >> 2) + 7) // 8)
        for address in static:
            o = (address - lo) >> 2
            bitmap[o >> 3] |= 1 << (o & 7)
        runs = []
        for address in static:
            if runs and runs[-1][0] + 4 * runs[-1][1] == address:
                runs[-1][1] += 1
            else:
                runs.append([address, 1])
        w(f'static const u32 iwl_words[{len(static)}]={{' + ','.join(f'0x{word_at(data, a):08x}u' for a in static) + '};')
        w(f'static const unsigned short iwl_runs[{len(runs)}][2]={{' +
          ','.join(f'{{0x{a - IW_BASE:04x},{n}}}' for a, n in runs) + '};')
        w(f'static const unsigned char iwl_bits[{len(bitmap)}]={{' + ','.join(str(b) for b in bitmap) + '};')
        w(f'#define IWL_HLO ((u32)(unsigned long)IWL_IW+0x{lo - IW_BASE:04x}u)')
        w(f'#define IWL_SPAN 0x{hi - lo:04x}u')
        w('/* a store at host pointer q changed a covered static word (IWL_HITN: n bytes from q may have) */')
        w('#define IWL_HIT(q) ((u32)(unsigned long)(q)-IWL_HLO<IWL_SPAN && (iwl_bits[((u32)(unsigned long)(q)-IWL_HLO)>>5]>>((((u32)(unsigned long)(q)-IWL_HLO)>>2)&7u)&1u))')
        w('#define IWL_HITN(q,n) ((u32)(unsigned long)(q)<IWL_HLO+IWL_SPAN && (u32)(unsigned long)(q)+(n)>IWL_HLO)')
        w('/* 1 if g is a covered static address or in the block: the interpreter must not leave for translated or native')
        w('   code at such an address (interp_glue.h checks the hash, the cold table and the native entries at boot) */')
        w(f'int iw_loop_covers(u32 g){{ u32 o=g-0x{lo:08x}u;')
        w(f'  if(g-0x{start:08x}u<0x{end - start:x}u) return 1;')
        w('  return o<IWL_SPAN && !(o&3u) && (iwl_bits[o>>5]>>((o>>2)&7u)&1u); }')
    else:
        w('#define IWL_HITN(q,n) 0')
    w('static inline __attribute__((always_inline)) u32 iwl_shreg(u32 type,u32 v,u32 amt,u32 *c){ amt&=0xff; if(amt==0) return v;')
    w('  switch(type){')
    w('  case 0: if(amt<32){ *c=(v>>(32-amt))&1; return v<<amt; } if(amt==32){ *c=v&1; return 0; } *c=0; return 0;')
    w('  case 1: if(amt<32){ *c=(v>>(amt-1))&1; return v>>amt; } if(amt==32){ *c=v>>31; return 0; } *c=0; return 0;')
    w('  case 2: if(amt<32){ *c=(v>>(amt-1))&1; return (u32)((s32)v>>amt); } *c=v>>31; return (u32)((s32)v>>31);')
    w('  default: amt&=31; if(amt==0){ *c=v>>31; return v; } *c=(v>>(amt-1))&1; return (v>>amt)|(v<<(32-amt)); } }')
    w('/* a template word, made where it is compared (kept out of registers: the block needs them for the guest\'s) */')
    w('static inline __attribute__((always_inline)) u32 iwl_k(u32 c){ __asm__ __volatile__("" : "+r"(c)); return c; }')
    w('#define IWL_PCB(wp) (0x03000000u+(u32)((const u8*)(wp)-(const u8*)IWL_IW))')
    w('/* entered by the interpreter at a block word' + (' or a loop head' if loops else '') +
      ' with no immediate provenance (interp.c ip_km 0).  0: nothing ran')
    w('   (' + ('the covered code differs from the image, or ' if loops else '') +
      'the native block is off); 1: s holds the state at the instruction where the native run')
    w('   ended (ev 0: the interpreter runs that instruction next) or at the target of the jump that ended it (ev 3) */')
    w('int iw_try_loop(IS *s){')
    w('  u32 pc=s->pc;')
    w('  if(!iw_loop_on) return 0;')
    if loops:
        w(f'  {{ const u32 *x=iwl_words; for(u32 i=0;i<{len(runs)}u;i++){{ u32 a=iwl_runs[i][0], n=iwl_runs[i][1]; '
          'for(;n;n--,a+=4,x++) if(IWL_WORD(0x03000000u+a)!=*x) return 0; } }')
    if regs:
        w('  u32 ' + ','.join(f'r{i}=s->r[{i}]' for i in regs) + ';')
    if flags:
        w('  u32 ' + ', '.join(f'f{f}=(s->f>>{bit[f]})&1u' for f in flags) + ';')
    w('  u32 t1,t2,t3,res,shc,iw,dpc,ent,xpc,xev,hit,n=0,sa,sz,sv,sk; const u8 *p; u8 *q; const volatile u32 *wp;')
    if loops:
        w('  switch(pc){')
        for h in heads:
            w(f'  case 0x{h:08x}u: goto L_{h:08x};')
        w('  }')
    w('  dpc=pc; goto block;')
    for label, line in body:
        if line is None:
            if label in used:
                w(f'L_{label:08x}:')
        else:
            w(line)
    # the block: one period of template instructions, pass after pass, from any entry word; steps are counted where
    # the run leaves the block (n += words passed since ent)
    w('block:')
    w(f'  if(dpc==0x{end:08x}u) {at_end}')
    w(f'  if(dpc-0x{start:08x}u>=0x{end - start:x}u || (dpc&3u)){{ xpc=dpc; xev=0; goto out; }}')
    w(f'  ent=dpc; {{ u32 k=(dpc-0x{start:08x}u)>>2; wp=(const volatile u32*)((const u8*)IWL_IW+0x{start - IW_BASE:x}u+4u*(k-k%{period}u)); '
      f'switch(k%{period}u){{')
    w('  ' + ' '.join(f'case {i}: goto B{i};' for i in range(period)) + ' } }')
    w('  for(;;){')
    reads, writes = [], []
    def number(code):
        parts = re.split('(@SITE@|@LABEL@)', code)
        for k, part in enumerate(parts):
            if part == SITE:
                (writes if 'goto slowwr' in parts[k + 1][:40] else reads).append(len(reads) + len(writes) + 1)
                parts[k] = str(len(reads) + len(writes))
            elif part == LABEL:
                parts[k] = str(len(reads) + len(writes))
        return ''.join(parts)
    for i, (expected, mask, insn) in enumerate(template):
        test = f'iw!=iwl_k(0x{expected:08x}u)' if mask == 0xffffffff else f'(iw&iwl_k(0x{mask:08x}u))!=iwl_k(0x{expected:08x}u)'
        w(f'B{i}: iw=wp[{i}]; if({test}){{ dpc=IWL_PCB(wp)+{4 * i}u; goto dynx; }}')
        if insn is None:
            w(f'    dpc=IWL_PCB(wp)+{4 * i}u; goto dynx;')
            continue
        code = number(insn.code.replace(BAIL, f'{{ dpc=IWL_PCB(wp)+{4 * i}u; goto bail; }}').replace(
            AFTER, f'{{ dpc=IWL_PCB(wp)+{4 * i + 4}u; goto bail; }}'))
        w(f'    if({CONDITIONS[insn.cond]}){{ {code} }}' if insn.cond != 14 else f'    {code}')
    w(f'    wp+={period}; if(wp>=(const volatile u32*)((const u8*)IWL_IW+0x{end - IW_BASE:x}u)){{ n+=(0x{end:08x}u-ent)>>2; {at_end} }}')
    w('  }')
    # a live word that is not the template: a planted register copy (mov rd, rm) runs here; a planted branch goes
    # back into the covered loops (with them) or ends the run at its target; anything else is the interpreter's
    def get(dst, field):
        return ' '.join(f'case {i}: {dst}=r{i}; break;' for i in regs) + f' default: {dst}=s->r[{field}];'
    def put(src, field):
        return ' '.join(f'case {i}: r{i}={src}; break;' for i in regs) + f' default: s->r[{field}]={src};'
    w('dynx:')
    w('  n+=(dpc-ent)>>2;')
    w('  if((iw&0xffff0ff0u)==0xe1a00000u && ((iw>>12)&15u)!=15u && (iw&15u)!=15u){')
    w('    switch(iw&15u){ ' + get('t1', 'iw&15u') + ' }')
    w('    switch((iw>>12)&15u){ ' + put('t1', '(iw>>12)&15u') + ' }')
    w('    n++; dpc+=4u; goto block;')
    w('  }')
    w('  if((iw&0xfffffff0u)==0xe12fff10u && (iw&15u)!=15u){')
    w('    switch(iw&15u){ ' + get('t1', 'iw&15u') + ' }')
    w('  } else if((iw&0xff000000u)==0xea000000u) t1=dpc+8u+(u32)((s32)(iw<<8)>>6);')
    w('  else goto other;')
    w('  if(t1-(u32)(unsigned long)IWL_IW<0x8000u) t1=0x03000000u+(t1-(u32)(unsigned long)IWL_IW);')
    w('  iw_loop_rows++; n++;')
    if loops:
        w('  switch(t1){')
        for label in labels:
            w(f'  case 0x{label:08x}u: goto L_{label:08x};')
        w('  }')
        w(f'  if(t1-0x{start:08x}u<0x{end - start:x}u && !(t1&3u)){{ dpc=t1; goto block; }}')
        w('  n--; goto other;      /* (the interpreter takes that branch) */')
    else:
        w('  xpc=t1; xev=3; goto out;')
    if reads:
        w('slowrd:   /* a load with no plain pointer: ip_rd, as interp.c reads it */')
        w('  res=IWL_RD(sa,sz); switch(sk){ ' + ' '.join(f'case {k}: goto S{k};' for k in reads) + ' }')
    if writes:
        w('slowwr:   /* a store with no plain pointer: ip_wr */')
        w('  IWL_WR(sa,sz,sv); switch(sk){ ' + ' '.join(f'case {k}: goto S{k};' for k in writes) + ' }')
    w('bail:')
    w('  n+=(dpc-ent)>>2;')
    w('other:')
    w('  xpc=dpc; xev=0;')
    w('out:     /* (a run that ends where it began, ev 0, leaves the instruction there to the interpreter: interp.c) */')
    if regs:
        w('  ' + ' '.join(f's->r[{i}]=r{i};' for i in regs))
    if flags:
        w(f'  s->f=(s->f&0x{0xffffffff & ~fmask:08x}u)|' + '|'.join(f'(f{f}<<{bit[f]})' for f in flags) + ';')
    w('  s->pc=xpc; s->ev=xev;')
    w('  iw_loop_runs++; if(!xev) iw_loop_bails++;')
    w('  if(n){ ip_stat_steps+=n; iw_block_steps+=n; iw_block_hits++; }')
    w('  return 1;')
    w('}')
    w('#else')
    w('int iw_try_loop(IS *s);')
    w('#endif')
    return '\n'.join(out) + '\n'


def summary(data, start, end, period, loops=False):
    """A line for the build log: what the generator covers (addresses only)."""
    if not loops:
        return 'iwloop: native block 0x%08x..0x%08x period %d' % (start, end, period)
    heads = loop_heads(data, start, end)
    if not heads:
        return 'iwloop: no loop leads into the block'
    covered = cover(data, start, end, heads)
    static = [a for a, insn in covered.items() if insn is not None]
    labels = return_labels(data, start, covered, heads)
    return ('iwloop: heads %s, %d static instructions covered (%d end the run), return labels %s, block 0x%08x..0x%08x period %d'
            % (' '.join('0x%08x' % h for h in heads), len(static), len(covered) - len(static),
               ' '.join('0x%08x' % a for a in labels), start, end, period))
