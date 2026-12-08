"""Colour tables for Stunt Fox inside Payback, made from the player's own Payback ROM.

Inside Payback the screen shows Payback's own palette, unchanged, so Payback's 32 x 32 tiles
can be drawn as they are. Stunt Fox's flat colours (materials x light x fog, see src/palette.c)
are matched to the nearest of Payback's colours; the sky uses Payback's own blues (space.c).

Output: C source with
    pb_pmap[256]      Stunt Fox colour -> Payback palette index
    pb_shade[3][256]  Payback index -> the same colour darker (light levels 0..2 of walls)
    pb_sky[16]        colours no tile of Payback's city uses (not needed any more by the game)
    pb_avg[TILE_IDS]  the average colour of each tile, for walls and roofs too far to texture
    pb_mesh[]         a bit per tile id: a fine mesh (a chain-link fence), drawn flat on walls
"""
import os
import struct
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'payback-mod'))
from paybackmod.rom import PaybackRom   # noqa: E402

PALETTE = 0x6367a8                  # Payback's BG palette in ROM (red and blue swapped)
NIGHT_PALETTE = 0x636ba8            # the one Payback shows Corona City in, all of it (src/merge.c PB_PALETTE_NIGHT)
NIGHT_MAPS = (2,)                   # the levels shown in it (merge.c sf_night: Payback sets PB_NIGHT on Corona City only)
NIGHT_AIR = 202                     # its air at the horizon (src/planet.c RING_NIGHT): the far haze by night
TILE_BANK = 0x0ce0bc
TILE_IDS = 0x318
TEX_WATER, WATER = 0x317, 0x2f6de8  # emitted water surface and the original screen-space reflection
WATER_ID = 0x311                    # Payback's own water tile (a mesh by the measure below, never a wall)
# src/palette.c
BASE = [(0, 0, 0), (7, 7, 10), (19, 19, 18), (6, 17, 7), (21, 17, 12), (20, 20, 21), (8, 15, 25),
        (23, 10, 8), (5, 21, 20), (27, 25, 18), (12, 13, 17), (5, 10, 29), (31, 27, 4), (28, 28, 29),
        (31, 14, 3), (31, 6, 11)]
LIGHT = (12, 17, 22, 27)
FOG = (22, 26, 30)
SHADE = (0.58, 0.72, 0.86)


def tile_pixels(rom, tid):
    """A 32-square texture for offline map, mip and planet sampling."""
    if tid != TEX_WATER:
        at = TILE_BANK + tid * 1024
        return rom[at:at + 1024]
    wave_at = TILE_BANK + WATER_ID * 1024
    wave = rom[wave_at:wave_at + 1024]
    # Sample the centers of a 32 x 32 grid covering the actual 240 x 160 display.
    # Payback's wave texel offsets the screen lookup into the 240 x 162 backdrop.
    return bytes(rom[WATER + ((2 * v + 1) * 160 // 64) * 240 +
                     (2 * u + 1) * 240 // 64 + wave[v * 32 + u]]
                 for v in range(32) for u in range(32))


def palette(rom, night=False):
    """Payback's colours (5 bits a channel); night: the night palette, as a level in NIGHT_MAPS shows every index"""
    out = []
    for i in range(256):
        c = struct.unpack_from('<H', rom, (NIGHT_PALETTE if night else PALETTE) + 2 * i)[0]
        out.append((c >> 10 & 31, c >> 5 & 31, c & 31))
    return out


def city_tiles(rom):
    """Ids of the tiles the city uses (tops and sides of its columns)."""
    r = PaybackRom(rom)
    ids = set()
    for c in set(r.grid(0)):
        col = r.column(c)
        for k in range(3):
            b = col[20 * k:20 * k + 20]
            if b[8]:
                ids.add(b[10] | (b[11] & 3) << 8)
                ids.update(s & 0x3ff for s in struct.unpack_from('<4H', b, 12))
    return {i for i in ids if 0 < i < TILE_IDS}


def mesh_tiles(rom, pal):
    """Tiles that are a fine high-contrast mesh (Payback's chain-link fences, 0x15 and 0x1a0):
    at our two pixels a texel they come out as a harsh checkerboard that reads as a missing
    texture, so walls draw them flat in their average colour instead."""
    lum = [(r * 299 + g * 587 + b * 114) / 1000 for r, g, b in pal]
    out = set()
    for t in range(1, TILE_IDS):
        a = TILE_BANK + t * 0x400
        L = [lum[p] for p in rom[a:a + 0x400]]
        m = sum(L) / 1024
        sd = (sum((l - m) ** 2 for l in L) / 1024) ** 0.5
        if sd < 3:
            continue
        d = (sum(abs(L[y * 32 + x] - L[y * 32 + x + 1]) for y in range(32) for x in range(31)) +
             sum(abs(L[y * 32 + x] - L[(y + 1) * 32 + x]) for y in range(31) for x in range(32))) / (2 * 32 * 31)
        if d > 1.1 * sd:            # neighbours differ by more than the tile's own spread: a mesh
            out.add(t)
    return out


def tables(rom):
    pal = palette(rom)
    used = set()
    for t in city_tiles(rom):
        a = TILE_BANK + t * 0x400
        used.update(rom[a:a + 0x400])
    free = [i for i in range(1, 256) if i not in used][:16]
    assert len(free) >= 8, 'Payback palette: too few free colours'
    solid = list(range(1, 256))       # (Payback's palette is never changed: any of its colours will do)

    def near(r, g, b):
        return min(solid, key=lambda i: 3 * (pal[i][0] - r) ** 2 + 4 * (pal[i][1] - g) ** 2 +
                   2 * (pal[i][2] - b) ** 2)
    pmap = [0] * 256
    for i in range(16):
        pmap[i] = free[i * len(free) // 16]
    for m in range(1, 16):
        for li in range(4):
            for f in range(4):
                r, g, b = (BASE[m][k] * LIGHT[li] / 27 for k in range(3))
                w = f * 5 / 16
                r, g, b = r + (FOG[0] - r) * w, g + (FOG[1] - g) * w, b + (FOG[2] - b) * w
                pmap[m * 16 + li * 4 + f] = near(r, g, b)
    shade = []
    for s in SHADE:
        shade.append([i if i in free else near(*(c * s for c in pal[i])) for i in range(256)])
    meshes = mesh_tiles(rom, pal) - {WATER_ID}
    avg = []
    for t in range(TILE_IDS):
        rgb = far_rgb(tile_pixels(rom, t), pal, t in meshes)
        avg.append(near(*rgb) if rgb else 0)
    mesh = [0] * ((TILE_IDS + 31) // 32)
    for t in meshes:
        mesh[t >> 5] |= 1 << (t & 31)
    return pmap, shade, pmap[:16], avg, free, mesh


def far_rgb(px, pal, mesh=False):
    """The colour a tile is drawn in when it is too far off to texture (pb_avg): the average of
    what its texels show. Walls, roofs and the ground draw every texel, colour 0 (Payback's black)
    too, and mkmip.py's levels and mkfar.py's sectors count it, so it counts here: a building far
    off is as dark as its tiles, and does not turn darker as they come in. A mesh (a fence, drawn
    flat at any distance) keeps its wire's colour: its holes would only darken it. None when the
    tile has nothing but colour 0."""
    shown = [p for p in px if p]
    if not shown:
        return None
    if not mesh:
        shown = list(px)
    return tuple(sum(pal[p][k] for p in shown) / len(shown) for k in range(3))


def main(rom_path, out):
    rom = open(rom_path, 'rb').read() if isinstance(rom_path, str) else rom_path
    pmap, shade, sky, avg, free, mesh = tables(rom)

    def arr(v):
        return ',\n    '.join(', '.join('%d' % x for x in v[i:i + 16]) for i in range(0, len(v), 16))
    with open(out, 'w') as f:
        f.write('/* generated by tools/mkpal.py from the player\'s Payback ROM */\n')
        f.write('#include "../../src/gba.h"\n')
        f.write('const u8 pb_pmap[256] = {\n    %s};\n' % arr(pmap))
        f.write('u8 pb_shade[3][256] = {\n')
        for s in shade:
            f.write('  {%s},\n' % arr(s))
        f.write('};\n')
        f.write('const u8 pb_sky[16] = {%s};\n' % arr(sky))
        f.write('const u8 pb_avg[%d] = {\n    %s};\n' % (len(avg), arr(avg)))
        f.write('const u32 pb_mesh[%d] = {%s};\n' % (len(mesh), ', '.join('0x%08x' % v for v in mesh)))
    return free


if __name__ == '__main__':
    print(main(sys.argv[1], sys.argv[2]))
