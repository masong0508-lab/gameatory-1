"""Build-time palette colors for the distant city sectors."""
from mkpal import FOG, NIGHT_AIR, TILE_IDS, TEX_WATER, WATER_ID, palette, tile_pixels


def far_colours(rom, ctex, dtex, night=False):
    """Return 16 x 16 palette indices in x-major order, with 0 for no usable surface.

    night: for a level Payback shows in its night palette (mkpal.NIGHT_MAPS). Every index is shown in
    that palette there, the tiles' too, so the average is of their night colours, the haze is the night
    air's, and the index is the one whose night colour is nearest (chosen in the day palette, the far
    city stayed a daytime grey under the night sky)."""
    pal = palette(rom, night)
    fog = pal[NIGHT_AIR] if night else FOG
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
                        r = g = b = 0
                        for px in tile_pixels(rom, tid):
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
            tr, tg, tb = (3 * s + n * f for s, f in zip((sr, sg, sb), fog))
            scale = 4 * n

            def distance(i):
                r, g, b = pal[i]
                return 3 * (scale * r - tr) ** 2 + 4 * (scale * g - tg) ** 2 + 2 * (scale * b - tb) ** 2

            colors[sx * 16 + sz] = min(range(1, 256), key=distance)
    return bytes(colors)
