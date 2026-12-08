"""The tiles on the walls round a floor below the street (a sunk road, the ramps down to an underpass, a yard):
for each side of such a ramp, the face Payback gives the column beside it toward the ramp. Payback draws those
walls as the sides of the columns round the hole; ours were flat grey (citydraw.c sunk_wall draws these).

Packed after the deck block (0x5544) of the box tiles' section: 0x5355, the number of sets, a set for each ramp (a
byte, 0xff for none; padded to two bytes), then each set's four tiles (-z, +x, +z, -x; 0xffff for a flat wall)."""
import struct
from collections import Counter

import shorebank

MARK = 0x5355
NONE = 0xff


def corners(key):
    """Heights at the ramp's corners x0z0, x1z0, x1z1, x0z1 (as citydraw.c draw_ramp)"""
    lo, hi, d, _ = key
    h = [lo, lo, lo, lo]
    k = d & 7
    up = {2: (3, 2), 3: (1, 2), 4: (0, 1)}.get(k, (0, 3))
    for c in up:
        h[c] = hi
    return h


def below_street(key, water_mat):
    """A ramp whose walls are sunk_side's: below the street, not a deck's top, not a pool (draw_shore's)"""
    lo, hi, d, mat = key
    return hi <= 0 and lo < 0 and not d & 0x80 and not (mat == water_mat and lo == hi)


def side_tiles(cells, ramp, n, tile_for):
    """The four sides' tiles: the one most cells along the side have where a wall stands, None where none.
    tile_for(i, face, low, high): the tile on the face (-z, +x, +z, -x) of column i between heights low and
    high (units), or None."""
    x, z, right, bottom, key = ramp
    h = corners(key)
    ends = ((0, 1), (1, 2), (3, 2), (0, 3))
    edges = [(x, z - 1, 1, 0, right - x), (right, z, 0, 1, bottom - z),
             (x, bottom, 1, 0, right - x), (x - 1, z, 0, 1, bottom - z)]
    out = []
    for side, (x0, z0, dx, dz, length) in enumerate(edges):
        a, b = h[ends[side][0]], h[ends[side][1]]
        low, floor = min(a, b), (a + b) // 2
        seen = Counter()
        for k in range(length):
            xx, zz = x0 + k * dx, z0 + k * dz
            if not (0 <= xx < n and 0 <= zz < n):
                continue
            i = xx * n + zz
            g = max(shorebank.edge_heights(cells[i], side ^ 2))
            if g <= low + 64:
                continue                        # level with the floor: no wall (citydraw.c sunk_wall)
            t = tile_for(i, side ^ 2, floor, min(g, 0))
            if t is not None:
                seen[t] += 1
        out.append(seen.most_common(1)[0][0] if seen else None)
    return out


def pack(cells, ramps, n, tile_for, water_mat):
    """The block for the world's data; a side with no tile of its own takes the one most of the ramp's other
    sides have (a wall stands there all the same), and a ramp with none at all keeps its flat walls."""
    sets, index = [], []
    for r in ramps:
        if not below_street(r[4], water_mat):
            index.append(NONE)
            continue
        t = side_tiles(cells, r, n, tile_for)
        have = Counter(v for v in t if v is not None)
        if not have:
            index.append(NONE)
            continue
        fill = have.most_common(1)[0][0]
        s = tuple(v if v is not None else fill for v in t)
        if s not in sets:
            sets.append(s)
        index.append(sets.index(s))
    assert len(sets) < NONE, 'more sets of sunk wall tiles than a byte holds: %d' % len(sets)
    if len(index) & 1:
        index.append(NONE)
    return (struct.pack('<2H', MARK, len(sets)) + bytes(index) +
            b''.join(struct.pack('<4H', *s) for s in sets))
