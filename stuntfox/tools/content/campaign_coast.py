"""The authored STAR COAST warehouse quay, joined to map 6's existing northern road."""
import struct

import minimap
import mkarena
import starcoast


LEVEL = 6
N = 128


def add(rom, orig, vocab):
    old = rom.painted.get(LEVEL) or rom.grid(LEVEL)
    rom.mission_source_grids.setdefault(LEVEL, old)
    ids = list(old)
    sea = old[55 * N + 29]  # open water between the old shore and the new quay
    coast, water = starcoast.grid()
    translated = {}

    # Rotate the authored waterfront a quarter turn. Leave offshore islets,
    # their crates, and the original bank alone, even under the new apron.
    for sx in range(83, 121):
        for sz in range(35, 115):
            column = coast[sx * N + sz]
            i = (129 - sz) * N + sx - 82
            if column == water or old[i] != sea:
                continue
            if column not in translated:
                top = struct.unpack_from('<H', column, 6)[0]
                if top > mkarena.STREET:
                    # The standalone reads the elevation from the first record.
                    # Payback needs a solid upper layer with blocking wall faces.
                    side = struct.unpack_from('<H', column, 12)[0] & 0x3ff
                    native = mkarena.col_building(top, column[10], side)
                else:
                    native = mkarena.col_ground(column[10])
                found = vocab.ix.lookup(native)
                translated[column] = found if found is not None else rom.add_column(native)
            ids[i] = translated[column]

    # Close the cut ends of the standalone streets into a two-lane waterfront
    # circuit. Native road stamps include kerbs, traffic directions and turns.
    def straight(axis, across, start, end):
        for t in range(start, end):
            for offset, column_id in enumerate(vocab.straight[axis]):
                x, z = (t, across + offset) if axis == 'x' else (across + offset, t)
                ids[x * N + z] = column_id

    for z in (1, 13):
        straight('x', z, 15, 95)
    for x in (15, 91):
        straight('y', x, 1, 17)
    straight('y', 57, 13, 45)  # causeway to the existing two-lane road at z42/43

    for x, z, arms in ((15, 1, 'ES'), (91, 1, 'SW'), (15, 13, 'NE'), (91, 13, 'NW'),
                       (57, 13, 'ESW'), (57, 41, 'NEW')):
        stamp = vocab.stamp(arms)
        for dx in range(4):
            for dz in range(4):
                ids[(x + dx) * N + z + dz] = stamp[dx * 4 + dz]

    if ids == old:
        return
    # Preserve the original minimap artwork outside the changed roads and
    # their shadows. Keep the printed compass where it overlaps the new map.
    compass = minimap.compass(orig, LEVEL)

    def picture(grid):
        return minimap.pixels([rom.column(c)[3] & 15 for c in grid], compass)

    before, after = picture(old), picture(ids)
    pix = minimap.read(rom.d, LEVEL)
    for z in range(minimap.PX):
        for x in range(minimap.PX):
            if before[z][x] != after[z][x]:
                pix[z][x] = after[z][x]
    minimap.write(rom, LEVEL, minimap.pack(pix))
    rom.set_grid(LEVEL, ids)
    rom.painted[LEVEL] = ids
