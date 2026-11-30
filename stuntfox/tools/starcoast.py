"""An original coastal district for the standalone game's 128 x 128 world window."""
from paybackmod.blocks import column, rec
from paybackmod.newcity import GRASS, ROOFS, SIDEWALK, WINDOWS, building


def grid():
    """Return original column records in x-major order and the record for open sea."""
    n = 128

    def surface(tile, lane=0, bank=0):
        return column(rec(shape=1, flags=0x60, tex=tile, attr=0x90 | bank, b3=lane))

    plaza = surface(0x28)
    grass = surface(GRASS)
    kerb = surface(SIDEWALK, 0x20)
    water = surface(0x11, bank=3)
    lanes = bytearray(n * n)
    cells = [plaza] * (n * n)

    # A headland shelters the working harbour south of the stadium. The sea is
    # continuous all along the eastern edge, including the long quayside road.
    shore = ((0, 106), (20, 115), (43, 120), (61, 106), (84, 103), (110, 115), (128, 109))
    for (za, xa), (zb, xb) in zip(shore, shore[1:]):
        for z in range(za, zb):
            bank = xa + (xb - xa) * (z - za) // (zb - za)
            for x in range(bank, n):
                cells[x * n + z] = water
            for x in range(4, 8):
                cells[x * n + z] = grass

    # Two-lane roads meet at right angles. The inner cross streets stop one
    # block short of the quay so its street and warehouse frontage run unbroken.
    west, market, inner, quay = 12, 32, 84, 96
    north, gates, gardens, square, south = 10, 36, 58, 84, 112
    for x in (west, market, inner, quay):
        for z in range(north, south + 2):
            lanes[x * n + z] |= 1
            lanes[(x + 1) * n + z] |= 4
    for z, end in ((north, quay), (gates, quay), (gardens, inner), (square, inner), (south, quay)):
        for x in range(west, end + 2):
            lanes[x * n + z] |= 2
            lanes[x * n + z + 1] |= 8

    # Buildings share a street wall, with varied rooflines along it and open
    # courtyards behind. The inner streets have taller blocks than the docks.
    for left, right in ((west, market), (market, inner), (inner, quay)):
        streets = (north, gates, south) if right == quay else (north, gates, gardens, square, south)
        for front, back in zip(streets, streets[1:]):
            x0, x1 = left + 3, right - 2
            z0, z1 = front + 3, back - 2
            for x in range(x0, x1 + 1):
                for z in range(z0, z1 + 1):
                    if min(x - x0, x1 - x) >= 3 and min(z - z0, z1 - z) >= 3:
                        if right != quay:
                            cells[x * n + z] = grass
                        continue
                    bay = (x - x0) // 6 if min(z - z0, z1 - z) < 3 else (z - z0) // 8
                    style = (bay + left + front) % len(ROOFS)
                    height = 2 + style % 3 if right == quay else 3 + style % 5
                    cells[x * n + z] = building(0x100 + 0x40 * height, ROOFS[style], WINDOWS[style % len(WINDOWS)])

    lane_columns = {bits: surface(0x2b, bits) for bits in sorted(set(lanes)) if bits}
    for i, bits in enumerate(lanes):
        if bits:
            cells[i] = lane_columns[bits]
            # The street grid sits inside the outer boundary on every side.
            for j in (i - n, i + n, i - 1, i + 1):
                if not lanes[j]:
                    cells[j] = kerb
    return cells, water
