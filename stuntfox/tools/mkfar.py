"""Build-time palette colors for the distant city sectors."""
from mkpal import FOG, TILE_BANK, TILE_IDS, TEX_WATER, WATER, WATER_ID, palette


def far_colours(rom, ctex, dtex):
    """Return 16 x 16 palette indices in x-major order, with 0 for no usable surface."""
    pal = palette(rom)
    texels = 32 * 32
    tile_sums = {}
    colors = bytearray(256)
    for sx in range(16):
        for sz in range(16):
            sr = sg = sb = n = 0
            for x in range(sx * 8, sx * 8 + 8):
                for z in range(sz * 8, sz * 8 + 8):
                    i = x * 128 + z
                    tid = dtex[i]
                    if not 0 <= tid < TILE_IDS:
                        tid = ctex[i]
                    if not 0 <= tid < TILE_IDS:
                        continue
                    if tid == WATER_ID:
                        tid = TEX_WATER
                    if tid not in tile_sums:
                        at = WATER if tid == TEX_WATER else TILE_BANK + tid * texels
                        r = g = b = 0
                        for px in rom[at:at + texels]:
                            pr, pg, pb = pal[px]
                            r += pr
                            g += pg
                            b += pb
                        tile_sums[tid] = (r, g, b)
                    r, g, b = tile_sums[tid]
                    sr += r
                    sg += g
                    sb += b
                    n += texels
            if not n:
                continue

            # The 3:1 surface/fog blend has denominator 4*n. Compare without rounding it.
            tr, tg, tb = (3 * s + n * f for s, f in zip((sr, sg, sb), FOG))
            scale = 4 * n

            def distance(i):
                r, g, b = pal[i]
                return 3 * (scale * r - tr) ** 2 + 4 * (scale * g - tg) ** 2 + 2 * (scale * b - tb) ** 2

            colors[sx * 16 + sz] = min(range(1, 256), key=distance)
    return bytes(colors)
