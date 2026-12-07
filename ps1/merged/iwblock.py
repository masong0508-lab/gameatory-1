#!/usr/bin/env python3
"""Specialize a repeated ARM block from the owner's private IWRAM input.

Each operation checks the current instruction immediately before execution.
Unsupported instructions and live immediate-provenance state use interp.c.
Only the generator belongs in source control.

usage: iwblock.py [--native|--loops] IW.BIN GUESTBLOCK.H
  --native: the block runs in the runtime with the guest registers in C locals (iwloop.py) instead of interp.c
  --loops:  so do the static loops around it (larger code)
"""

from dataclasses import dataclass
from pathlib import Path
import struct
import sys


@dataclass(frozen=True)
class Operation:
    mask: int
    expected: int
    statement: str


def shifted_register(word):
    register = word & 15
    shift = (word >> 5) & 3
    amount = (word >> 7) & 31
    if register == 15 or word & 16:
        return None
    if shift == 0:
        return f'(r[{register}]<<{amount})' if amount else f'r[{register}]'
    if shift == 2 and amount:
        return f'((u32)((int)r[{register}]>>{amount}))'
    return None


def decode(word):
    """The supported subset never writes flags, branches, or introduces a folded immediate."""
    condition = word >> 28
    base = (word >> 16) & 15
    dest = (word >> 12) & 15
    operand = word & 15
    if condition not in (0, 1, 14) or 15 in (base, dest):
        return None
    mask = 0xffffffff
    width = 0
    register_offset = False
    if word & 0x0e0000f0 == 0xb0:
        width = 16
        if word & (1 << 22):
            offset = str(((word >> 4) & 240) | operand) + 'u'
        elif operand != 15:
            register_offset = True
            offset = f'r[{operand}]'
        else:
            return None
    elif ((word >> 26) & 3) == 1 and word & (1 << 22):
        width = 8
        if word & (1 << 25):
            register_offset = True
            offset = shifted_register(word)
            if offset is None:
                return None
        else:
            # A patched immediate-byte address is read from the live word.
            mask &= ~((1 << 23) | 4095)
            offset = '(iw&4095u)'
    elif ((word >> 26) & 3) == 0 and not word & (1 << 20):
        operator = {0: '&', 1: '^', 2: '-', 4: '+'}.get((word >> 21) & 15)
        if operator is None:
            return None
        if word & (1 << 25):
            immediate = word & 255
            rotate = ((word >> 8) & 15) * 2
            value = str(((immediate >> rotate) | (immediate << (32 - rotate))) & 0xffffffff) + 'u'
        else:
            value = shifted_register(word)
            if value is None:
                return None
        statement = f'r[{dest}]=r[{base}]{operator}{value};'
    else:
        return None

    if width:
        preindex = bool(word & (1 << 24))
        writeback = not preindex or bool(word & (1 << 21))
        load_overwrites_offset = register_offset and operand == dest and word & (1 << 20)
        if writeback and (base == dest or load_overwrites_offset):
            return None
        if mask != 0xffffffff:
            delta = f'((iw&0x800000u)?{offset}:-{offset})'
        else:
            delta = offset if word & (1 << 23) else '-' + offset
        new_base = f'(r[{base}]+{delta})'
        address = new_base if preindex else f'r[{base}]'
        if word & (1 << 20):
            statement = f'r[{dest}]=ld{width}({address});'
        else:
            statement = f'st{width}({address},r[{dest}]);'
        if writeback:
            statement += f'r[{base}]={new_base};'
    if condition != 14:
        predicate = '(s->f&IF_Z)' if condition == 0 else '!(s->f&IF_Z)'
        statement = f'if({predicate}){{{statement}}}'
    return Operation(mask, word & mask, statement)


def longest_run(operations):
    best = None
    for period in range(3, 25):
        matched = 0
        for i in range(period, len(operations)):
            op = operations[i]
            if op is None or op != operations[i - period]:
                matched = 0
                continue
            matched += 1
            if matched < 3 * period or matched % period:
                continue
            length = matched + period
            if best and length <= best[1] - best[0]:
                continue
            start, end = i + 1 - length, i + 1
            group = operations[start:start + period]
            if len(set(group)) >= 3 and any('=ld' in o.statement for o in group) and any('st' in o.statement for o in group):
                best = start, end, period
    return best


def generate(data):
    if len(data) != 32768:
        raise ValueError('expected a 32 KiB IWRAM image')
    operations = [decode(word) for (word,) in struct.iter_unpack('<I', data)]
    run = longest_run(operations)
    if not run:
        return '#define IW_BLOCK_AVAILABLE 0\n'
    start, end, count = run
    lines = [
        '/* Private generated code for the matching image. */',
        '#define IW_BLOCK_AVAILABLE 1',
        f'#define IW_BLOCK_START 0x{0x03000000 + start * 4:08x}u',
        f'#define IW_BLOCK_END 0x{0x03000000 + end * 4:08x}u',
        'u32 iw_block_hits,iw_block_steps;',
        'static __attribute__((noinline,section(".sf.text.iwblock"))) int iw_try_block(IS *s){',
        '  u32 pc=s->pc, *r=s->r, iw;',
        '  if(pc-IW_BLOCK_START>=IW_BLOCK_END-IW_BLOCK_START || (pc&3u) || ip_km) return 0;',
        '  u32 first=pc;',
        f'  switch(((pc-IW_BLOCK_START)>>2)%{count}u){{',
    ]
    lines.extend(f'  case {i}: goto op{i};' for i in range(1, count))
    lines.extend(['  }', '  do{'])
    for i, op in enumerate(operations[start:start + count]):
        if i:
            lines.append(f'op{i}:')
        lines.extend([
            f'    iw=IW_BLOCK_WORD(pc); if((iw&0x{op.mask:08x}u)!=0x{op.expected:08x}u) goto stop;',
            '    pc+=4; s->pc=pc; ' + op.statement,
        ])
    lines.extend([
        '  }while(pc<IW_BLOCK_END);',
        'stop:',
        '  if(pc==first) return 0;',
        '  u32 steps=(pc-first)>>2; ip_stat_steps+=steps; iw_block_steps+=steps; iw_block_hits++; s->ev=0; return 1;',
        '}',
    ])
    return '\n'.join(lines) + '\n'


def loop_block(data):
    """(start, end, period) of the image's block in guest addresses, or None"""
    run = longest_run([decode(word) for (word,) in struct.iter_unpack('<I', data)])
    return (0x03000000 + run[0] * 4, 0x03000000 + run[1] * 4, run[2]) if run else None


def header(data, native=None):
    """guestblock.h: the block for interp.c (iw_try_block); with native ('block' or 'loops') the block runs in the
    runtime instead (iwloop.py: iw_try_loop, compiled where interp_glue.h includes the header again with
    IW_LOOP_BODY defined), and with 'loops' so do the static loops around it."""
    if not native:
        return generate(data)
    import iwloop
    found = loop_block(data)
    body = iwloop.generate(data, *found, loops=native == 'loops') if found else '#define IW_LOOP_AVAILABLE 0\n'
    return '#ifndef IW_LOOP_BODY\n#define IW_BLOCK_AVAILABLE 0\n#endif\n' + body


if __name__ == '__main__':
    native = {'--native': 'block', '--loops': 'loops'}.get(sys.argv[1])
    image, out = sys.argv[1 + bool(native):3 + bool(native)]
    data = Path(image).read_bytes()
    Path(out).write_text(header(data, native))
    if native and loop_block(data):
        import iwloop
        print(iwloop.summary(data, *loop_block(data), loops=native == 'loops'))
