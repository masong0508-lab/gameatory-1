#!/usr/bin/env python3
"""Milestone B stage B2 (PS1): pin Stunt Fox's variables to their GBA addresses (README.md: "B2 data").

usage: pin.py IN.ll OUT.ll FILE.c GBA_SYMS.txt [REPORT]
  GBA_SYMS.txt  natbuild.py's table of the GBA build's RAM objects: "file name address size bind" per line (file is '-' for a global)
Stunt Fox's assembly hooks stay interpreted from the ROM and name its variables by their GBA addresses (literal pools), Payback's RAM keeps
pointers into them, and the lockstep check compares them by address with mGBA: so every variable of the native module sits at the host image
of its GBA address.  Each variable that the GBA build has (same file and name: gcc and clang name and split function statics and scalarised
aggregates alike, "f.v", "v.0") gets the section .data.sfv.ADDR or .bss.sfv.ADDR (place.py puts it there) and goes into @llvm.used, so
that the whole-module optimiser neither drops nor reshapes it (the assembly may read or write it).  A variable the GBA build split
(v.0, v.1, ... next to each other) and clang did not lands on v.0.  Constants stay native (read-only data: the ROM keeps its own copy).
Variables with no GBA twin are listed (REPORT) and stay where the native linker puts them.

A pinned variable is never more aligned than its GBA address, and the per-file optimiser has already run: it raises the alignment of
a definition it may place itself (s16 sf_knock[2] became align 4) and marks the loads and stores through it the same, so every access
that leans on the raised alignment is clamped here too (clamp_accesses).  Left alone, codegen merges the two halfword stores of
"sf_knock[0] = sf_knock[1] = 0" into one sw at a halfword address: an address error on the console and on accurate emulators (Beetle;
a standard kernel stops there), while fast emulators without the check store the word and go on."""
import re
import sys

_DERIVE = re.compile(r'^\s*%([\w.$]+) = (getelementptr|phi|select|bitcast|addrspacecast|inttoptr|ptrtoint|add|or|sub|xor|and)\b(.*)$')
_NAMES = re.compile(r'[@%]([\w.$]+)')


def clamp_accesses(text, lowered):
    """lowered: {variable: alignment of its GBA address} for the variables whose alignment pinning lowered.  Every load, store and
    "ptr align N" call argument whose address may come from one of them (directly, through a constant expression, or through
    getelementptr / phi / select / casts / pointer arithmetic in the same function) gets min(N, that alignment).  Conservative: a value
    that might point into such a variable counts as one.  Returns (text, number of accesses changed)."""
    if not lowered:
        return text, 0
    lines = text.split('\n')
    changed = 0

    def bound(s, derived):
        b = [lowered[r] for r in _NAMES.findall(s) if r in lowered] + [derived[r] for r in _NAMES.findall(s) if r in derived]
        return min(b) if b else None

    i = 0
    while i < len(lines):
        if not lines[i].startswith('define '):
            i += 1
            continue
        j = i + 1
        while j < len(lines) and not lines[j].startswith('}'):
            j += 1
        derived, grew = {}, True
        while grew:                                     # to a fixed point: a phi can name a value defined further down
            grew = False
            for k in range(i + 1, j):
                m = _DERIVE.match(lines[k])
                if m and m.group(1) not in derived:
                    b = bound(m.group(3), derived)
                    if b is not None:
                        derived[m.group(1)] = b
                        grew = True
        for k in range(i + 1, j):
            s = lines[k]
            t = s.lstrip()
            if t.startswith('store ') or re.match(r'%[\w.$]+ = load ', t):
                m = None
                for m in re.finditer(r', align (\d+)', s):
                    pass                                # the access alignment is the last ", align N" (a volatile / atomic load has one)
                if m:
                    p = s.rfind('ptr ', 0, m.start())
                    b = bound(s[p + 4:m.start()], derived) if p >= 0 else None
                    if b is not None and int(m.group(1)) > b:
                        lines[k] = s[:m.start()] + ', align %d' % b + s[m.end():]
                        changed += 1
            elif 'call ' in t or 'invoke ' in t:
                def arg(q):
                    nonlocal changed
                    e, d = q.end(), 0
                    while e < len(s) and not (d == 0 and s[e] in ',)'):
                        d += s[e] in '([{<'
                        d -= s[e] in ')]}>' and d > 0
                        e += 1
                    b = bound(s[q.end():e], derived)
                    if b is not None and int(q.group(1)) > b:
                        changed += 1
                        return 'ptr align %d ' % b
                    return q.group(0)
                lines[k] = re.sub(r'ptr align (\d+) ', arg, s)
        i = j + 1
    return '\n'.join(lines), changed


def main():
    src, dst, cfile, syms = sys.argv[1:5]
    rep = sys.argv[5] if len(sys.argv) > 5 else None
    loc, glo = {}, {}
    with open(syms) as fh:
        for line in fh:
            f, n, a, sz, b = line.split()
            (glo if f == '-' else loc.setdefault(f, {}))[n] = (int(a, 16), int(sz), b)
    mine = loc.get(cfile, {})
    with open(src) as fh:
        text = fh.read()
    out, used, miss, pinned, lowered = [], [], [], 0, {}
    gre = re.compile(r'^@([\w.$]+) = ((?:[\w]+ )*?)(global|constant) (.*?)(, align (\d+))?$')
    for line in text.split('\n'):
        m = gre.match(line)
        if m and m.group(3) == 'global' and 'external' not in m.group(2):
            n = m.group(1)
            hit = mine.get(n) or (glo.get(n) if 'internal' not in m.group(2) and 'private' not in m.group(2) else None)
            if hit:
                a, sz, b = hit
                kind = b                # the GBA section: .data's variables keep their place in the initial image, the rest are zero
                if kind == 'bss' and not ('zeroinitializer' in m.group(4) or re.match(r'\S+ (null|0|false)$', m.group(4).split(', section')[0])):
                    raise SystemExit('pin.py: %s %s: initialised natively, zero on the GBA' % (cfile, n))
                sec = '.%s.sfv.%08x' % (kind, a)
                al = a & -a if a else 4096          # never more aligned than the GBA address (lld would move it)
                line, k = re.subn(r', section "[^"]*"', ', section "%s"' % sec, line)
                if not k:
                    am = re.search(r', align \d+', line)
                    line = line[:am.start()] + ', section "%s"' % sec + line[am.start():] if am else line + ', section "%s"' % sec
                was = re.search(r', align (\d+)', line)
                if was and int(was.group(1)) > al:
                    lowered[n] = al
                line = re.sub(r', align (\d+)', lambda q: ', align %d' % min(int(q.group(1)), al), line)
                line = line.replace(' unnamed_addr ', ' ').replace(' local_unnamed_addr ', ' ')
                used.append(n)
                pinned += 1
            else:
                miss.append(n)
        out.append(line)
    text, clamped = clamp_accesses('\n'.join(out), lowered)
    if used:
        arr = ', '.join('ptr @%s' % n for n in used)
        um = re.search(r'^@llvm\.used = appending global \[(\d+) x ptr\] \[(.*)\], section "llvm.metadata"$', text, re.M)
        if um:
            k = int(um.group(1)) + len(used)
            text = text[:um.start()] + '@llvm.used = appending global [%d x ptr] [%s, %s], section "llvm.metadata"' % (k, um.group(2), arr) + text[um.end():]
        else:
            text += '\n@llvm.used = appending global [%d x ptr] [%s], section "llvm.metadata"\n' % (len(used), arr)
    with open(dst, 'w') as f:
        f.write(text)
    if rep:
        with open(rep, 'a') as f:
            f.write('%s pinned %d unpinned %s alignment lowered %d accesses clamped %d\n' % (cfile, pinned, ' '.join(miss) or '-', len(lowered), clamped))


if __name__ == '__main__':
    main()
