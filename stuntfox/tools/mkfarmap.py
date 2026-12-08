"""The far ground's map (src/tex.c, tex_far_ground), made from the player's own Payback ROM: what each map looks like
past the reach of the tiles, as Payback's palette indices.

Per map four levels, x-major like the world's cells, one byte a cell:
    level 0: 128 x 128 cells of 1024 units, level 1: 64 x 64 of 2048, level 2: 32 x 32 of 4096, level 3: 16 x 16 of 8192
(21760 bytes a map, levels one after the other). A cell's colour is the average colour of the tile on its top (the top
of a deck over it if it has one, else the cell's own; Payback's water image for water), a coarser cell's the average of
the cells it holds, hazed toward the air's colour (more for the coarser levels, which are drawn further off) and
matched to the nearest of Payback's colours 1..255 (as tools/mkfar.py and tools/mkplanet.py match theirs).
Corona (map 2) also by night: its tiles under Payback's night palette, and the night's water image.

Output: C source with
    far_map[NWORLD][21760]   by day
    far_night[21760]         Corona's by night
Like every table made from the ROM, the output is the player's own and is never committed (build/gen)."""
import struct
import sys

import numpy as np

import mkpal

N = 128                             # cells a side (tools/mkworld.py)
CELLS, CTEX, DTEX = 6, 10, 15       # the world's sections: the cells (lo, hi, shape, mat), the cells' and the decks' tops
SHAPE_WATER = 6
LEVELS = 4
SIZE = sum((N >> lv) ** 2 for lv in range(LEVELS))
HAZE = (0.15, 0.25, 0.35, 0.45)     # the share of the air's colour in a cell's, by level
NIGHT_PALETTE = 0x636ba8            # Payback's palette for Corona by night (red and blue swapped, as mkpal.PALETTE)
NIGHT_MAP = 2
WATER_IMAGE = 240 * 162             # the night's water image follows the day's (src/tex.c water_frame)


def palette_at(rom, at):
    out = []
    for i in range(256):
        c = struct.unpack_from('<H', rom, at + 2 * i)[0]
        out.append((c >> 10 & 31, c >> 5 & 31, c & 31))
    return out


def tile_pixels(rom, tid, night):
    """the tile's 32 x 32 palette indices; water from the image Payback shows for it (by night the next one)"""
    if tid != mkpal.TEX_WATER or not night:
        return mkpal.tile_pixels(rom, tid)
    wave_at = mkpal.TILE_BANK + mkpal.WATER_ID * 1024
    wave = rom[wave_at:wave_at + 1024]
    base = mkpal.WATER + WATER_IMAGE
    return bytes(rom[base + ((2 * v + 1) * 160 // 64) * 240 + (2 * u + 1) * 240 // 64 + wave[v * 32 + u]]
                 for v in range(32) for u in range(32))


def section(world, k, fmt, count):
    at = struct.unpack_from('<I', world, 36 + 4 * k)[0]
    return struct.unpack_from('<%d%s' % (count, fmt), world, at)


def cell_tiles(world):
    """each cell's tile id from above, x-major: a deck's top, else the cell's top, TEX_WATER for water, -1 for none"""
    assert world[:4] in (b'SFW2', b'SFW3', b'SFW4'), 'not a world made by mkworld.py'
    nsec = (struct.unpack_from('<I', world, 36)[0] - 36) // 4
    at = struct.unpack_from('<I', world, 36 + 4 * CELLS)[0]
    cells = world[at:at + N * N * 6]
    ctex = section(world, CTEX, 'H', N * N)
    dtex = section(world, DTEX, 'H', N * N) if nsec > DTEX else [0xffff] * (N * N)
    out = []
    for i in range(N * N):
        if 0 <= dtex[i] < mkpal.TILE_IDS:
            t = dtex[i]
        elif cells[6 * i + 4] == SHAPE_WATER:
            t = mkpal.TEX_WATER
        elif 0 <= ctex[i] < mkpal.TILE_IDS:
            t = ctex[i]
        else:
            t = -1
        out.append(mkpal.TEX_WATER if t == mkpal.WATER_ID else t)
    return out


def far_map(rom, pal, world, night, cache):
    """the four levels of one map, as bytes"""
    p = np.array(pal, float)
    fog = np.array(mkpal.FOG, float)
    if night:
        fog = p[nearest(np.array(mkpal.palette(rom), float), fog[None])[0]]   # (what the day's air colour shows by night)

    def tile(t):
        if (t, night) not in cache:
            cache[t, night] = p[np.frombuffer(tile_pixels(rom, t, night), np.uint8)].mean(0)
        return cache[t, night]
    tiles = cell_tiles(world)
    water = tile(mkpal.TEX_WATER)
    img = np.array([tile(t) if t >= 0 else water * 0.4 for t in tiles]).reshape(N, N, 3)   # (no top: dark, as mkplanet)
    out = bytearray()
    for lv in range(LEVELS):
        n = N >> lv
        c = img.reshape(n, 1 << lv, n, 1 << lv, 3).mean((1, 3)).reshape(-1, 3)
        c = c * (1 - HAZE[lv]) + fog * HAZE[lv]
        out += bytes(nearest(p, c).astype(np.uint8))
    assert len(out) == SIZE
    return bytes(out)


def nearest(p, c):
    """Payback's colour (1..255) nearest each of colours c, by the weights mkplanet.nearest uses"""
    w = np.array([3.0, 4.0, 2.0])
    out = []
    for k in range(0, len(c), 1024):
        d = (((c[k:k + 1024, None, :] - p[None, 1:, :]) ** 2) * w).sum(2)
        out.append(d.argmin(1) + 1)
    return np.concatenate(out)


def main(rom_path, worlds, out):
    rom = open(rom_path, 'rb').read() if isinstance(rom_path, str) else rom_path
    day, dark = mkpal.palette(rom), palette_at(rom, NIGHT_PALETTE)
    cache = {}
    maps = [far_map(rom, day, w, False, cache) for w in worlds]
    night = far_map(rom, dark, worlds[NIGHT_MAP], True, cache)

    def arr(v):
        return ',\n    '.join(', '.join('%d' % x for x in v[i:i + 32]) for i in range(0, len(v), 32))
    with open(out, 'w') as f:
        f.write('/* generated by tools/mkfarmap.py from the player\'s Payback ROM: never commit it */\n')
        f.write('#include "../../src/gba.h"\n')
        f.write('const u8 far_map[%d][%d] = {\n' % (len(maps), SIZE))
        for m in maps:
            f.write('  {%s},\n' % arr(m))
        f.write('};\n')
        f.write('const u8 far_night[%d] = {\n    %s};\n' % (SIZE, arr(night)))
    return len(maps)


if __name__ == '__main__':
    print(main(sys.argv[1], [open(a, 'rb').read() for a in sys.argv[3:]], sys.argv[2]))
