"""Pack exposed shoreline faces alongside each world's existing box textures."""
import struct


def edge_heights(cell, side):
    """Heights at both ends of the dry edge, ordered by increasing x or z."""
    _, lo, hi, shape, _ = cell
    corners = {2: (lo, lo, hi, hi), 3: (lo, hi, hi, lo),
               4: (hi, hi, lo, lo), 5: (hi, lo, lo, hi)}.get(shape)
    if corners is None:
        return hi, hi
    a, b = ((0, 1), (1, 2), (3, 2), (0, 3))[side]
    return corners[a], corners[b]


def pack(cells, ramps, n, tile_for):
    offsets, faces = [], []
    for x, z, right, bottom, key in ramps:
        offsets.append(len(faces))
        water = key[0]
        if cells[x*n+z][3] != 6 or key[0] != key[1] or water >= 0 or key[2] & 128:
            continue
        edges = [(x, z-1, 1, 0, right-x), (right, z, 0, 1, bottom-z),
                 (x, bottom, 1, 0, right-x), (x-1, z, 0, 1, bottom-z)]
        for side, (x0, z0, dx, dz, length) in enumerate(edges):
            for k in range(length):
                xx, zz = x0+k*dx, z0+k*dz
                if not (0 <= xx < n and 0 <= zz < n):
                    continue                    # open sea at the map edge
                i = xx*n + zz
                a, b = edge_heights(cells[i], side ^ 2)
                a, b = min(a, 0), min(b, 0)     # boxes already draw above street level
                if max(a, b) <= water:
                    continue
                tile = tile_for(i, side ^ 2, water, max(a, b))
                if k and len(faces) > offsets[-1]:
                    tag, count, h0, h1, old_tile = faces[-1]
                    if tag & 3 == side and (tag >> 2) + count == k and h0 == h1 == a == b and old_tile == tile:
                        faces[-1] = tag, count + 1, a, b, tile
                        continue
                faces.append((side | k << 2, 1, a, b, tile))
    offsets.append(len(faces))
    return (struct.pack('<%dH' % len(offsets), *offsets) +
            b''.join(struct.pack('<BBhhH', *f) for f in faces))
