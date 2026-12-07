#!/usr/bin/env python3
"""MIPS-I branch delay slots for clang's output (Milestone B stock speed).

clang's MIPS-I support fills branch delay slots without regard to the R3000's load delay: it moves a load into the slot of a branch although
the instruction at the branch target, at the fall-through, or at a function's return address reads the loaded register at once and gets
the old value (ps1/stage2/ps1rt/HW.md: the save bitmap).  Every build of this port therefore ran with -disable-mips-delay-filler, a nop
in each of 14,000 slots of the native Stunt Fox code.  This module lets the filler run and repairs its output:

  fix(asm)     assembly text from clang -S with the filler on (backward search only, the default: the slot's instruction comes from above
               its branch, so it may stand directly above it again).  A load found in a delay slot goes back above its branch and the slot
               gets a nop; a nop that clang put between a load and a branch that does not read the loaded register goes (the branch's
               slot already separates the load from whatever runs next).  Hand-written assembly (module level, #APP blocks) is not touched.
  check(obj)   llvm-objdump of the linked or relocatable result: no load may sit in a delay slot and no instruction may read a register
               the instruction before it loads (lwl/lwr pairs excepted, as on the R3000).  natbuild.py fails the build otherwise.

usage: delayslot.py check FILE      delayslot.py fix IN.s OUT.s"""
import re
import subprocess
import sys

LOADS = {'lb', 'lbu', 'lh', 'lhu', 'lw', 'lwl', 'lwr', 'mfc0', 'mfc2', 'cfc2'}
BRANCH = {'j', 'jal', 'jr', 'jalr', 'b', 'bal', 'beq', 'bne', 'beqz', 'bnez', 'blez', 'bgtz', 'bltz', 'bgez', 'bltzal', 'bgezal'}
LINKS = {'jal', 'jalr', 'bal', 'bltzal', 'bgezal'}
FIRST_IS_DEST = {'addiu', 'addu', 'addi', 'add', 'subu', 'sub', 'and', 'andi', 'or', 'ori', 'xor', 'xori', 'nor', 'slt', 'slti', 'sltu',
                 'sltiu', 'sll', 'srl', 'sra', 'sllv', 'srlv', 'srav', 'move', 'negu', 'neg', 'not'}
NO_READ = {'lui', 'mflo', 'mfhi', 'nop', 'j', 'jal', 'b', 'bal', 'mfc0', 'mfc2', 'cfc2', 'break', 'syscall'}
INS = re.compile(r'^\s+([a-z][a-z0-9]*)(?:\s+([^#]*?))?\s*(?:#.*)?$')


def regs(ops):
    return re.findall(r'\$(\w+)', ops or '')


def reads(mn, ops):
    """the general registers an instruction reads (unknown mnemonics: all it names, which can only add a nop or a report)"""
    r = regs(ops)
    if mn in NO_READ:
        return set()
    if mn in LOADS or mn in FIRST_IS_DEST:
        return set(r[1:])
    if mn in ('mtc0', 'mtc2', 'ctc2'):
        return set(r[:1])
    if mn == 'jalr':
        return set(r[-1:])
    return set(r)


def loaded(mn, ops):
    r = regs(ops)
    return r[0] if mn in LOADS and r and r[0] not in ('0', 'zero') else None


def hazard(first, second):
    """second reads the register first loads"""
    r = loaded(*first)
    if r is None or r not in reads(*second):
        return False
    return not (first[0] in ('lwl', 'lwr') and second[0] in ('lwl', 'lwr') and regs(second[1])[:1] == [r])


def fix(text):
    out, st = [], dict(slots=0, filled=0, loads_moved=0, nops_added=0, nops_dropped=0)
    lines = text.split('\n')
    infn = app = False
    last = None                 # the last instruction written in this function: (index in out, mnemonic, operands)
    before = None               # the one before it
    k = 0
    while k < len(lines):
        line = lines[k]
        k += 1
        s = line.strip()
        if s.startswith('.ent'):
            infn, last, before = True, None, None
        elif s.startswith('.end'):
            infn = False
        elif s.startswith('#APP'):
            app = True
        elif s.startswith('#NO_APP'):
            app, last, before = False, None, None
        m = INS.match(line) if infn and not app and not s.startswith(('.', '#')) and not s.endswith(':') else None
        if not m:                                       # (a label: the instruction above it still falls through to the one below)
            out.append(line)
            continue
        cur = (m.group(1), m.group(2) or '')
        if cur[0] in BRANCH:
            st['slots'] += 1
            sm = INS.match(lines[k]) if k < len(lines) else None
            if not sm or lines[k].strip().startswith(('.', '#')) or lines[k].strip().endswith(':'):
                raise SystemExit('delayslot: no instruction after the branch at line %d: %r' % (k, lines[k] if k < len(lines) else ''))
            slot = (sm.group(1), sm.group(2) or '')
            k += 1
            if slot[0] != 'nop':
                st['filled'] += 1
            # a nop clang put between a load and this branch: the branch does not read the register, its slot keeps the distance
            if last and before and last[1] == 'nop' and loaded(before[1], before[2]) and not hazard(before[1:], cur) \
                    and last[0] == len(out) - 1 and before[0] == len(out) - 2:
                out.pop()
                st['nops_dropped'] += 1
                last = before
            if slot[0] in LOADS:
                if cur[0] in LINKS and ('ra' in reads(*slot) or '31' in reads(*slot) or loaded(*slot) in ('ra', '31')):
                    raise SystemExit('delayslot: a load in the slot of a linking branch names $ra at line %d' % k)
                if last and hazard(last[1:], slot):
                    out.append('\tnop')
                    st['nops_added'] += 1
                out.append(lines[k - 1])
                if hazard(slot, cur):
                    out.append('\tnop')
                    st['nops_added'] += 1
                out.append(line)
                out.append('\tnop')
                st['loads_moved'] += 1
                st['filled'] -= 1
            else:
                out.append(line)
                out.append(lines[k - 1])
            last, before = None, None                   # (what follows a slot starts afresh: the slot holds no load any more)
            continue
        out.append(line)
        before = last
        last = (len(out) - 1, cur[0], cur[1])
    return '\n'.join(out), st


def check(path, objdump='llvm-objdump'):
    txt = subprocess.run([objdump, '-d', '--no-show-raw-insn', path], capture_output=True, text=True, check=True).stdout
    prev, n, nops, slots, filled, bad = None, 0, 0, 0, 0, []
    sec = ''
    for line in txt.splitlines():
        m = re.match(r'^Disassembly of section (\S+):', line)
        if m:
            sec, prev = m.group(1), None
            continue
        # (an instruction llvm-objdump cannot name, such as the rfe in an exception handler's return slot, still fills the slot it sits in)
        m = re.match(r'^\s*([0-9a-f]+):\s+([a-z][a-z0-9]*|<unknown>)\s*(.*)$', line)
        if not m:
            continue
        cur = (m.group(2), re.sub(r'<[^>]*>', '', m.group(3)))
        n += 1
        nops += cur[0] == 'nop'
        if prev:
            if hazard(prev, cur):
                bad.append('%s+0x%s: %s %s reads the register that %s %s loads' % (sec, m.group(1), cur[0], cur[1].strip(), prev[0], prev[1].strip()))
            if prev[0] in BRANCH:
                slots += 1
                filled += cur[0] != 'nop'
                if cur[0] in LOADS:
                    bad.append('%s+0x%s: %s %s in the delay slot of %s' % (sec, m.group(1), cur[0], cur[1].strip(), prev[0]))
        prev = cur
    return dict(instructions=n, nops=nops, slots=slots, filled=filled), bad


if __name__ == '__main__':
    if sys.argv[1] == 'fix':
        t, st = fix(open(sys.argv[2]).read())
        open(sys.argv[3], 'w').write(t)
        print(st)
    else:
        st, bad = check(sys.argv[2])
        print(st)
        print('\n'.join(bad[:40]))
        sys.exit(1 if bad else 0)
