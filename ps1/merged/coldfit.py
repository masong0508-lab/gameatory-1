#!/usr/bin/env python3
"""Milestone B stock speed: fit the disc's cold table to the cold groups the merged-native runtime can load.

usage: coldfit.py OUT/PRDIR SFNAT/sfnat_place.h        (prints the extra C flags for the runtime on one line)

A play-profile layout (t2m.py COLD_WEIGHTS) puts more of Payback on the disc than the 16 KiB groups below native Stunt Fox hold.  The
runtime interprets a function whose group it cannot load (rt.c cold_find, SF_COLD_LIMIT), with or without a row in the cold table, so
  - the rows of such functions leave coldtab_P.bin (the full table stays beside it as coldtab_P.full.bin; a second run on the same
    translation starts from that, coldtab_P.fit tells the two apart):
    the table keeps its place in front of the resident ROM pages, whose end fixes the page cache and the native code after it;
  - the five words of the cell fix (rt.c b2_coldfix: CUBE_BeginModify's "is this cell already a copy" test) are searched in cold_P.bin and
    must lie once, and below the limit: -DB2_CELLFIX_OFF tells the runtime where.
Everything read and written here derives from the player's ROM: private, never committed."""
import hashlib
import os
import pickle
import re
import struct
import sys

CELLFIX = struct.pack('<5I', 0x3c1007ff, 0x3610ffff, 0x02405821, 0x0212082b, 0x1020014b)
MAX_TABLE = 16372          # coldtab at 0x8011c000, then 61 resident pages: the page cache starts at 0x8015d000 (place.py's R2 follows it)


def table_rows(t):
    n = struct.unpack_from('<I', t, 0)[0]
    return [struct.unpack_from('<IIII', t, 4 + 16 * i) for i in range(n)]


def main():
    prd, place = sys.argv[1:3]
    h = open(place).read()
    d = dict(re.findall(r'^#define (SF_NAT_\w+) (0x[0-9a-f]+|\d+)u$', h, re.M))
    limit = int(d['SF_NAT_EXT_LO'], 16) if int(d.get('SF_NAT_EXT_N', '0'), 0) else int(d['SF_NAT_LO'], 16)
    start = int(pickle.load(open(os.path.join(prd, 'meta_P.pkl'), 'rb'))['cold']['start'])
    cold = open(os.path.join(prd, 'cold_P.bin'), 'rb').read()
    tab, full, mark = os.path.join(prd, 'coldtab_P.bin'), os.path.join(prd, 'coldtab_P.full.bin'), os.path.join(prd, 'coldtab_P.fit')
    # coldtab_P.bin is either the translator's table or the fitted one this script wrote last time (coldtab_P.fit holds that one's hash).
    # A new translation in a tree that still has an older full table beside it must not be fitted from that older table: its rows
    # point into another cold image and the first cold call runs wild.
    raw = open(tab, 'rb').read()
    if os.path.exists(full) and os.path.exists(mark):
        fitted = open(mark).read().strip() == hashlib.sha256(raw).hexdigest()
    elif os.path.exists(full):          # a tree from before the mark: fitted if every row of the table is a row of the full one
        fitted = set(table_rows(raw)) <= set(table_rows(open(full, 'rb').read()))
    else:
        fitted = False
    if not fitted:
        with open(tab, 'rb') as f, open(full, 'wb') as g:
            g.write(f.read())
    t = open(full, 'rb').read()
    rows = table_rows(t)
    n = len(rows)
    keep = [r for r in rows if start + (((r[3] - 1 - start) >> 14) + 1) * 16384 <= limit]
    out = struct.pack('<I', len(keep)) + b''.join(struct.pack('<IIII', *r) for r in keep)
    if len(out) > MAX_TABLE:
        raise SystemExit('coldfit: %d rows (%d bytes) do not fit in front of the resident pages (%d bytes)' % (len(keep), len(out), MAX_TABLE))
    with open(tab, 'wb') as f:
        f.write(out)
    with open(mark, 'w') as f:
        f.write(hashlib.sha256(out).hexdigest() + '\n')
    at = [m.start() for m in re.finditer(re.escape(CELLFIX), cold) if m.start() % 4 == 0]
    if len(at) != 1:
        raise SystemExit('coldfit: the cell fix pattern lies %d times in the cold image' % len(at))
    if start + at[0] + 20 > limit:
        raise SystemExit('coldfit: the cell fix (cold offset 0x%x) is above the loadable groups (limit 0x%08x): pin its group (COLD_PIN)' % (at[0], limit))
    sys.stderr.write('coldfit: %d of %d rows loadable below 0x%08x (%d groups), cell fix at cold offset 0x%x\n'
                     % (len(keep), n, limit, (limit - start) >> 14, at[0]))
    print('-DB2_CELLFIX_OFF=0x%xu' % at[0])


if __name__ == '__main__':
    main()
