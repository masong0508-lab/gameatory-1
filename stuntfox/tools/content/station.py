"""Fox Station's blob (stage 2, S), as station.c reads it straight from the ROM: the rooms (tools/content/stgeo.py), what
the crew say, the messages, the things to look at and the crew files (stwords.py), the people aboard as models
(stpeople.py), their portraits (stfaces.py) and the sky in the windows (stsky.py). s2build.py links it as st_blob; with
no builder it is 8 zero bytes and the station is off.

    python3 tools/content/station.py [--list] [--out file]      the blob's numbers (and every talk's first line)

Colours: every colour asked for (a room's scheme, a figure's coat, a portrait, the sky) becomes the nearest index of the
palette on the screen (stpal.Nearest). build() takes that palette from the player's ROM; pack() with no palette uses
stpal.standin(), so the checks run with no ROM (the numbers then mean nothing, the layout is the same).

Layout, version 4 (little-endian, every table 4-aligned, offsets from the blob's start, no pointers; station.h has the
same records and must agree):
    StHead  60 bytes  magic 'STN1', ver, nroom, nnode, nent, ntext, nfig, then the offsets of the rooms, nodes, entries,
                      texts, figures, faces, files and the sky, size, crc32 of all that follows the header, nfile,
                      look0 (the first look's entry)
    StRoom  48 bytes  each, nroom of them (room 0, the hangar, is all zeros: it is the old docked view): counts, the
                      clear's two colours (palette indices), the walls, the title, the offsets of its parts, boxes,
                      cameras, uses, crew, windows, its 256-byte colour map (shared by the rooms of one scheme) and
                      its StMore
    StMore  16 bytes  a room's sky offsets, ship pose and optional view count; followed by that many 8-byte StView records
    ... a room's data: StPart 16 bytes {nv, nf, off_v, off_f, off_n}, vertices 3 x s16 (each point of a part once:
        share_points), faces 9 bytes {n, slot, flags, 6 indices}, normals 3 x s16 (1.14), boxes 4 x s16, StCam 20 bytes (10 x s16: the tenth is follow), StUse 16
        bytes {x, z, sx, sz; r / 4, kind, arg, flags; ly; label}, StCrew 8 bytes {x, z, yaw; crew, cond}, windows
        4 x s16 (x0, y0, x1, y1 on the back wall)
    StNode   8 bytes  {u8 speaker, flags (bits 0..1 the mood: 0 calm, 1 glad, 2 grave); u16 text, next; u8 cond, act}
    StEnt    8 bytes  {u8 crew, cond, flags, pad; u16 node, id}
    text              u32 offsets (ntext of them) from the table's start, then NUL-terminated ASCII in the Stunt Fox
                      font, lines parted by '\\n' (id 0 is "")
    StFig   20 bytes  each, by crew number 0..nfig-1 (0: nobody): scale, radius, the poses (1, or the pilot's 3), parts
                      a pose whole (the conversation shot's), parts a pose of the room version (the room cameras'),
                      optional city action count (old padding byte), off_parts (whole poses, room poses, city action parts),
                      off_pmap (its own 256-byte colour map)
    StFace  16 bytes  each, by crew number 0..10: the offsets of the three dialogue portraits (48 x 48 bytes, palette
                      indices; calm, glad, grave) and of the file portrait (64 x 64); 0 none
    StFile  36 bytes  each, nfile of them: who, cond, the text ids of what a sealed file says, name, role, kind, home,
                      then three pages {u16 title; u8 cond, flags (1: the pilot's record, written by the game); u16 text,
                      lock}
    StSky   24 bytes  w, h, base (the slot of empty space), ntab, the offsets of the row starts (u16, h + 1 of them),
                      the runs (u16 x0; u16 length | slot << 12) and the colour tables (ntab x 16 palette indices:
                      table m for the map m the station hangs over, the last one for any other), and off_fast.
    StSkyFast 20 bytes per room: screen-space rectangle, sky offsets, row ID table (ntab * h u16), and aligned raw rows.
                      A zero width disables the optional fast path; the original runs remain available.

Entries, in this order: the story talks (id = the talk's number in stwords.py: the campaign's saves keep a bit for each,
and the mission engine's `talk CREW ID` waits for it), then chatter (E_REPEAT), messages (E_MSG), Kestrel's log (E_LOG)
and the looks (E_LOOK; a U_LOOK place's arg is the look's number, its entry is look0 + arg); those have ids from 128 up
and nothing is kept of them. A conversation is an entry and its nodes chained by `next` (0 ends it); its end raises
s2_ev(EV_TALK, crew, id). The crew's first unheard story talk whose condition holds is the one they say; when all are
heard they chatter in turn. A talk's line flows over as many nodes as it needs (3 rows of 29 letters beside the
portrait, broken at the ends of sentences where that fits), a look's over nodes of 3 rows of 36; the line's act rides on
its last node. Conditions (cond): 0 always; 0x10 + k chapter k open; 0x20 + k the station hangs over chapter k's city;
0x30 + k chapter k's acts all done; 0x50 + f campaign flag f; 0x58 + u unlock u; 0x60 Ace mode; bit 7 the opposite.
Acts (act): low 3 bits the operation (1 unlock, 2 set flag, 3 start contract, 4 open a terminal), the rest its argument.
"""
import os
import re
import struct
import sys
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import stgeo as G                                   # noqa: E402
import stwords as W                                 # noqa: E402
import stpal                                        # noqa: E402

MAGIC = 0x314e5453                                  # 'STN1'
VER = 4
NROOM = G.DECK + 1
HEAD, ROOM, MORE, PART, CAM, USE, CREW, NODE, ENT, FIG, FACE, FILE, SKY = 60, 48, 16, 16, 20, 16, 8, 8, 8, 20, 16, 36, 24
SKY_FAST = 20
TALK_W, TALK_ROWS = 29, 3                           # the dialogue panel beside the portrait
LOOK_W, LOOK_ROWS = 36, 3                           # ... and with no portrait
MSG_W, MSG_ROWS = 36, 4                             # a message, a log entry
PAGE_W, PAGE_ROWS = 38, 5                           # a page of a crew file
E_REPEAT, E_MSG, E_LOG, E_LOOK = 1, 2, 4, 8
FIRST_FREE_ID = 128                                 # ids of the entries nothing is kept of
P_STATS = 1                                         # a file page's flag: the pilot's own record
MOOD = {'.': 0, '+': 1, '-': 2}
FACE_TALK, FACE_FILE = 48, 64
NFACE = W.VEX + 1
MAX_POSE_PARTS, MAX_POSE_FACES = 3, 70
ROOM_POSE_FACES = 40                                # a pose's room version (stpeople.ROOM_FACES)

# characters the font has (draw2d.c: ASCII 32..95, lower case drawn as upper) and what the station never says
FONT_OK = set(chr(c) for c in range(32, 96))
BANNED = re.compile(r'\b(kill\w*|die\w*|dead|death|crime\w*|arrest\w*|murder\w*|bust\w*|wanted|cop|cops|police|slay\w*)\b', re.I)


def wrap(text, width):
    """The words as lines of at most `width` letters (never broken inside a word)."""
    lines, cur = [], ''
    for w in text.split():
        assert len(w) <= width, 'a word of over %d letters: %r' % (width, w)
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur)
            cur = w
        else:
            cur = cur + ' ' + w if cur else w
    if cur:
        lines.append(cur)
    return lines


def paginate(text, width, rows):
    """The text as pages of at most `rows` lines of `width` letters: a page ends at the end of a sentence where the next
    one would not fit; a sentence longer than a page runs on."""
    pages, cur = [], ''
    for s in (s for s in re.split(r'(?<=[.!?])\s+', text.strip()) if s):
        t = cur + ' ' + s if cur else s
        if len(wrap(t, width)) <= rows:
            cur = t
            continue
        if cur:
            pages.append(wrap(cur, width))
            cur = ''
        ls = wrap(s, width)
        while len(ls) > rows:
            pages.append(ls[:rows])
            ls = ls[rows:]
        cur = ' '.join(ls)
    if cur:
        pages.append(wrap(cur, width))
    return pages


def check_text(t, where, width, rows=1):
    """A text as it goes into the blob: it fits its place, the font has every letter, and no banned word is in it."""
    lines = t.split('\n')
    assert len(lines) <= rows, '%s: %d lines, %d at most: %r' % (where, len(lines), rows, t)
    for l in lines:
        assert len(l) <= width, '%s: a line of over %d letters: %r' % (where, width, l)
    flat = t.replace('\n', ' ')
    assert set(flat) <= FONT_OK, '%s: a letter the font lacks: %r' % (where, sorted(set(flat) - FONT_OK))
    m = BANNED.search(flat.replace('KILLING ZONE', 'THE ZONE'))                # (a city's own name stays)
    assert not m, '%s: the station never says %r: %r' % (where, m.group(0), t)
    return t


class Pool:
    def __init__(self):
        self.s, self.at = [''], {'': 0}

    def add(self, t):
        if t not in self.at:
            self.at[t] = len(self.s)
            self.s.append(t)
        return self.at[t]

    def pack(self):
        n = len(self.s)
        assert n < 65536, '%d texts' % n
        offs, o = [], 4 * n
        for s in self.s:
            offs.append(o)
            o += len(s) + 1
        return struct.pack('<%dI' % n, *offs) + b''.join(s.encode('ascii') + b'\0' for s in self.s)


class Out:
    """The blob's data after its fixed head: add() puts a piece at the next multiple of 4 and says where it is."""
    def __init__(self, base):
        self.base, self.b = base, bytearray()

    def add(self, data):
        self.b += bytes(-len(self.b) % 4)
        at = self.base + len(self.b)
        self.b += data
        return at


def pmap(colors, near):
    """A 256-byte map for r_pmap: COLOR(slot, level, fog) -> the palette's index (in a room there is no fog: all four alike)."""
    out = bytearray(256)
    for m in range(16):
        for l in range(4):
            i = near(*colors[m][l])
            for f in range(4):
                out[m * 16 + l * 4 + f] = i
    return bytes(out)


def share_points(vs, fs):
    """A part's points, each once: a corner that several faces have is one point, which model_draw transforms once (it keeps
    every point it has transformed for the next face that names it), and a point no face names is left out. The faces, their
    order and the order of their corners stay as they are, and a point is the same s16 numbers wherever it is named, so not a
    pixel of the picture changes (the points keep their order: a part that has nothing to share is packed as it was). ->
    (points, faces)"""
    used = {i for f in fs for i in f[3]}
    at, pts, to = {}, [], {}
    for i, v in enumerate(vs):
        if i in used:
            p = tuple(int(c) for c in v)
            if p not in at:
                at[p] = len(pts)
                pts.append(p)
            to[i] = at[p]
    return pts, [(n, mat, fl, [to[i] for i in idx], nrm) for (n, mat, fl, idx, nrm) in fs]


def pack_parts(parts, out, where):
    """The parts of a room or of a figure's pose: their vertices, faces and normals -> the StPart records (bytes)."""
    recs = b''
    for k, (vs, fs) in enumerate(parts):
        for (n, mat, fl, idx, nrm) in fs:
            assert 3 <= n <= 6 and len(idx) == n and all(0 <= i < len(vs) for i in idx) and 0 <= mat < 16 and 0 <= fl < 32, \
                '%s part %d: face %r' % (where, k, (n, mat, fl, idx))
        vs, fs = share_points(vs, fs)
        assert 0 < len(vs) <= G.MAX_V and 0 < len(fs) <= 255, '%s part %d: %d vertices, %d faces' % (where, k, len(vs), len(fs))
        ov = out.add(b''.join(struct.pack('<3h', *v) for v in vs))
        of = out.add(b''.join(struct.pack('<9B', n, mat, fl, *(list(idx) + [0] * (6 - n))) for (n, mat, fl, idx, nrm) in fs))
        on = out.add(b''.join(struct.pack('<3h', *(max(-16384, min(16384, int(round(c * 16384)))) for c in nrm)) for (n, mat, fl, idx, nrm) in fs))
        recs += struct.pack('<BBHIII', len(vs), len(fs), 0, ov, of, on)
    return recs


# Hub camera nodes share height, depth and pitch; only x changes as the
# walker moves. Store conservative, ordered face subsets in ROM. The full
# mesh remains the fallback for every other pose, lens and port.
HUB_VIEW_MIN, HUB_VIEW_SHIFT, HUB_VIEW_N = -2560, 8, 20


def hub_views(r, out):
    if r.name != 'HUB' or not r.cams or any(tuple(c[1:5]) != (450, -1100, 295, 0) for c in r.cams):
        return b''
    recs = b''
    for k in range(HUB_VIEW_N):
        lo = HUB_VIEW_MIN + (k << HUB_VIEW_SHIFT)
        hi = lo + (1 << HUB_VIEW_SHIFT) - 1
        parts = []
        for vs, fs in r.mesh.parts:
            keep = []
            for f in fs:
                corners = [vs[i] for i in f[3]]
                # The runtime checks this fixed camera basis before using a
                # view. Include four units at each plane for the two rounded
                # transforms in model_place and model_draw. An entire face
                # must miss the same plane for every camera in this bin.
                common = 31
                for x, y, z in corners:
                    height = ((y - 450) * 16225 + (z + 1100) * 2286) >> 14
                    depth = (((z + 1100) * 16225 - (y - 450) * 2286) >> 14) + 4
                    outside = ((depth < 24)
                               | ((136 * (x - hi) > 121 * depth) << 1)
                               | ((136 * (lo - x) > 121 * depth) << 2)
                               | ((136 * (height - 4) > 81 * depth) << 3)
                               | ((136 * (-height - 4) > 81 * depth) << 4))
                    common &= outside
                if not common:
                    keep.append(f)
            if keep:
                parts.append((vs, keep))
        assert len(parts) <= G.MAX_PARTS
        off = out.add(pack_parts(parts, out, 'HUB view %d' % k))
        recs += struct.pack('<I4B', off, len(parts), 0, 0, 0)
    return recs


def pack_room(r, out, pool, near, maps, look_no):
    """One room's data into `out` -> its StRoom record."""
    scheme = G.SCHEMES[r.scheme]
    if r.scheme not in maps:
        maps[r.scheme] = out.add(pmap(scheme, near))
    assert len(r.mesh.parts) <= G.MAX_PARTS, '%s: %d parts' % (r.name, len(r.mesh.parts))
    parts_at = out.add(pack_parts(r.mesh.parts, out, r.name))
    box_at = out.add(b''.join(struct.pack('<4h', *b) for b in r.mesh.boxes))
    cam_at = out.add(b''.join(struct.pack('<10h', *c) for c in r.cams))
    uses = b''
    for (kind, arg, x, z, rad, sx, sz, label, ly, fl) in r.uses:
        if kind == G.U_LOOK:
            arg = look_no[arg]
        assert 0 <= arg < 256 and 0 <= rad < 1024 and 0 <= fl < 256, '%s: use %r' % (r.name, label)
        uses += struct.pack('<4hBBBBhH', x, z, sx, sz, rad // 4, kind, arg, fl, ly, pool.add(check_text(label, '%s: a label' % r.name, 14)))
    use_at = out.add(uses)
    crew_at = out.add(b''.join(struct.pack('<2hH2B', x, z, yaw & 0xffff, who, cond) for (who, x, z, yaw, cond) in r.crew))
    win_at = out.add(b''.join(struct.pack('<4h', *w) for w in r.windows))
    ship = r.ship or (0, 0, 0, 0, 0)
    assert r.ship is None or 0 < ship[4] < 2048, '%s: the ship' % r.name
    views = hub_views(r, out)
    more_at = out.add(struct.pack('<5h3H', r.sky[0], r.sky[1], ship[0], ship[1], ship[2], ship[3] & 0xffff, ship[4], len(views) // 8) + views)
    rr = struct.pack('<8B3hH8I', len(r.mesh.parts), len(r.mesh.boxes), len(r.cams), len(r.uses), len(r.crew), len(r.windows),
                     near(*scheme[r.ceil_c[0]][r.ceil_c[1]]), near(*scheme[r.floor_c[0]][r.floor_c[1]]),
                     r.hx, r.hz, r.zmin, pool.add(check_text(r.title, '%s: the title' % r.name, 20)),
                     parts_at, box_at, cam_at, use_at, crew_at, win_at, maps[r.scheme], more_at)
    assert len(rr) == ROOM
    return rr


def pack_words(pool):
    """stwords -> (nodes, entries, look0, the number of each look by its key)."""
    nodes = [(0, 0, 0, 0, 0, 0)]                       # node 0: none
    ents = []

    def chain(speaker, lines, moods, width, rows, where):
        """The lines of one conversation as a chain of nodes -> the first one's number."""
        first, pages = len(nodes), []
        for k, ln in enumerate(lines):
            text, act = ln if isinstance(ln, tuple) else (ln, None)
            code = 0
            if act:
                op, arg = act
                arg = getattr(G, arg) if isinstance(arg, str) else arg
                assert 0 < op < 8 and 0 <= arg < 32, '%s: act %r' % (where, act)
                code = op | arg << 3
            ps = paginate(text, width, rows)
            assert ps, '%s: an empty line' % where
            mood = MOOD[moods[k]] if k < len(moods) else 0
            for j, p in enumerate(ps):
                pages.append(('\n'.join(p), mood, code if j == len(ps) - 1 else 0))
        for j, (text, mood, code) in enumerate(pages):
            check_text(text, where, width, rows)
            nodes.append((speaker, mood, pool.add(text), first + j + 1 if j + 1 < len(pages) else 0, 0, code))
        return first

    seen = set()
    for (num, crew, cond, lines) in W.TALK:
        assert (1 <= num <= 51 or 64 <= num <= 127) and num not in seen, 'talk %d: a number is 1..51 or 64..127, and used once' % num
        assert W.ROOK <= crew <= W.SABLE and 0 <= cond < 256, 'talk %d' % num
        seen.add(num)
        ents.append((crew, cond, 0, chain(crew, lines, W.MOODS.get(num, ''), TALK_W, TALK_ROWS, 'talk %d' % num), num))
    free = FIRST_FREE_ID
    for (crew, cond, lines) in W.CHATTER:
        assert W.ROOK <= crew <= W.SABLE and 0 <= cond < 256, 'chatter of %d' % crew
        mood = W.CHATTER_MOOD.get(crew, '.') * len(lines)
        ents.append((crew, cond, E_REPEAT, chain(crew, lines, mood, TALK_W, TALK_ROWS, 'chatter of %s' % W.NAMES[crew]), free))
        free += 1
    for flag, table, what in ((E_MSG, W.MESSAGES, 'message'), (E_LOG, W.LOGS, 'log')):
        for (crew, cond, text) in table:
            assert W.ROOK <= crew <= W.SABLE and 0 <= cond < 256, what
            t = check_text('\n'.join(wrap(text, MSG_W)), '%s %r' % (what, text[:20]), MSG_W, MSG_ROWS)
            nodes.append((crew, 0, pool.add(t), 0, 0, 0))
            ents.append((crew, cond, flag, len(nodes) - 1, free))
            free += 1
    look0, look_no = len(ents), {}
    for k, (key, (name, lines)) in enumerate(W.LOOKS.items()):
        check_text(name, 'look %s: its name' % key, 14)
        look_no[key] = k
        ents.append((0, 0, E_LOOK, chain(0, lines, '', LOOK_W, LOOK_ROWS, 'look %s' % key), free))
        free += 1
    assert len(look_no) < 256 and len(nodes) < 65536 and len(ents) < 65536
    return nodes, ents, look0, look_no


def pack_figures(out, near):
    """stpeople -> the StFig table (bytes) and how many records it has. Each pose twice: whole (the conversation shot's) and
    its room version (the room cameras'; a stpeople with none: the whole pose again)."""
    import stpeople
    figs = stpeople.figures()
    assert set(figs) == set(range(W.ROOK, W.FOX + 1)), 'figures of %s' % sorted(figs)
    recs = bytes(FIG)                                   # (0: nobody)
    for who in range(W.ROOK, W.FOX + 1):
        f = figs[who]
        poses = f['poses']
        light = f.get('room') or poses
        assert len(poses) == (3 if who == W.FOX else 1), '%s: %d poses' % (W.NAMES[who], len(poses))
        assert len(light) == len(poses), '%s: %d room versions of %d poses' % (W.NAMES[who], len(light), len(poses))
        assert 0 < f['scale'] <= 1024, W.NAMES[who]
        colors = dict(G.STD)
        colors.update(f['palette'])
        rad, parts, counts = 0, [], []
        for key, most, pset in (('pose', MAX_POSE_FACES, poses), ('room pose', ROOM_POSE_FACES if 'room' in f else MAX_POSE_FACES, light)):
            for k, pose in enumerate(pset):
                assert 0 < len(pose) <= MAX_POSE_PARTS and sum(len(fs) for vs, fs in pose) <= most, \
                    '%s %s %d: %d parts, %d faces' % (W.NAMES[who], key, k, len(pose), sum(len(fs) for vs, fs in pose))
                counts.append(len(pose))
                parts += pose
                for vs, fs in pose:
                    rad = max([rad] + [int((x * x + y * y + z * z) ** 0.5) + 1 for x, y, z in vs])
        action = []
        if who == W.FOX:
            action, palette = stpeople.city_attack()
            assert palette == f['palette']
            parts += action
            for vs, fs in action:
                rad = max([rad] + [int((x*x + y*y + z*z) ** 0.5) + 1 for x,y,z in vs])
        assert rad < 2000, '%s: %d units from its feet' % (W.NAMES[who], rad)
        parts_at = out.add(pack_parts(parts, out, W.NAMES[who]))
        n = len(poses)
        recs += struct.pack('<Hh8BII', f['scale'], rad, n, *((counts[:n] + [0, 0])[:3] + (counts[n:] + [0, 0])[:3] + [len(action)]),
                            parts_at, out.add(pmap(colors, near)))
    return recs, W.FOX + 1


def pack_faces(out, near):
    """stfaces -> the StFace table (bytes)."""
    import stfaces
    ports = stfaces.portraits()
    assert set(ports) == set(range(W.ROOK, W.VEX + 1)), 'portraits of %s' % sorted(ports)

    def picture(rows, n, where):
        assert len(rows) == n and all(len(r) == n for r in rows), '%s: not %d x %d' % (where, n, n)
        return out.add(bytes(near(*px) for r in rows for px in r))

    recs = bytes(FACE)
    for who in range(W.ROOK, W.VEX + 1):
        p = ports[who]
        talk = p.get('talk') or []
        assert len(talk) in (0, 3) and (talk or who in (W.FOX, W.VEX)), '%s: %d dialogue portraits' % (W.NAMES[who], len(talk))
        at = [picture(t, FACE_TALK, '%s mood %d' % (W.NAMES[who], k)) for k, t in enumerate(talk)] + [0, 0, 0]
        recs += struct.pack('<4I', at[0], at[1], at[2], picture(p['file'], FACE_FILE, "%s's file" % W.NAMES[who]))
    return recs


def pack_files(pool):
    """stwords.FILES -> the StFile table (bytes) and how many."""
    recs = b''
    for f in W.FILES:
        who, nm = f['who'], f['name']
        assert W.ROOK <= who <= W.VEX and len(f['pages']) == 3, nm
        recs += struct.pack('<2B5H', who, f['cond'], pool.add(check_text(f['sealed'], nm + ': sealed', 38)),
                            pool.add(check_text(nm, nm + ': name', 12)), pool.add(check_text(f['role'], nm + ': role', 26)),
                            pool.add(check_text(f['kind'], nm + ': kind', 14)), pool.add(check_text(f['home'], nm + ': home', 16)))
        for (title, cond, text, lock) in f['pages']:
            stats = text == 'STATS'
            body = '' if stats else check_text('\n'.join(wrap(text, PAGE_W)), '%s: %s' % (nm, title), PAGE_W, PAGE_ROWS)
            recs += struct.pack('<H2B2H', pool.add(check_text(title, nm + ': a title', 24)), cond, P_STATS if stats else 0,
                                pool.add(body), pool.add(check_text(lock, nm + ': a lock', 38)))
    assert len(recs) == FILE * len(W.FILES)
    return recs, len(W.FILES)


# These rectangles cover the normal walking cameras, with slack at their
# edges. Other camera poses use the unchanged RLE path if the box exceeds
# the cached rectangle. Nothing about a room's geometry depends on them.
FAST_WINDOWS = {G.HUB: (0, 0, 240, 44), G.WORKSHOP: (0, 0, 176, 68),
                G.NAV: (108, 0, 240, 70), G.LOUNGE: (0, 0, 216, 70)}


def pack_fast_sky(out, s, tabs, mapped, rooms):
    """Build deduplicated, precolored ROM rows without a RAM cache.

    Keys use the source slots and their source RGB colors, never the target
    palette: every palette therefore has the same blob layout.
    """
    w, h = s['size']
    slots = [bytearray([s['base']]) * w for _ in range(h)]
    for y, row in enumerate(s['rows']):
        for x, n, slot in row:
            slots[y][x:x+n] = bytes([slot]) * n
    recs = []
    for rid in range(NROOM):
        room = rooms.get(rid)
        if rid not in FAST_WINDOWS or not room or not room.windows:
            recs.append(bytes(SKY_FAST))
            continue
        x0, y0, x1, y1 = FAST_WINDOWS[rid]
        ox, oy = room.sky
        sw, sh = x1-x0, y1-y0
        assert sw % 4 == x0 % 4 == 0
        crop = [bytes(slots[y+oy][x+ox] if 0 <= y+oy < h and 0 <= x+ox < w else s['base']
                      for x in range(x0, x1)) for y in range(y0, y1)]
        ids, unique, data = [], {}, bytearray()
        for rgb, pal in zip(tabs, mapped):
            for row in crop:
                key = (row, tuple(rgb[i] for i in sorted(set(row))))
                if key not in unique:
                    unique[key] = len(unique)
                    data += bytes(pal[i] for i in row)
                ids.append(unique[key])
        assert len(unique) < 65536
        a = out.add(struct.pack('<%dH' % len(ids), *ids))
        b = out.add(data)
        recs.append(struct.pack('<4H2h2I', x0, y0, sw, sh, ox, oy, a, b))
    return out.add(b''.join(recs))


def pack_sky(out, near, rooms):
    """stsky -> the StSky record's offset."""
    import stsky
    s = stsky.sky()
    w, h = s['size']
    assert len(s['rows']) == h and 0 < w < 4096 and 0 < h < 4096 and 0 <= s['base'] < 16
    starts, runs, n = [], b'', 0
    for y, row in enumerate(s['rows']):
        starts.append(n)
        end = 0
        for (x0, length, slot) in row:
            assert end <= x0 and length > 0 and x0 + length <= w and 0 <= slot < 16, 'sky row %d: run %r' % (y, (x0, length, slot))
            end = x0 + length
            runs += struct.pack('<2H', x0, length | slot << 12)
            n += 1
    starts.append(n)
    assert n < 65536, 'the sky has %d runs' % n
    tabs = [s['colors'].get(m, s['colors'][None]) for m in range(11)] + [s['colors'][None]]
    assert all(len(t) == 16 for t in tabs)
    row_at = out.add(struct.pack('<%dH' % len(starts), *starts))
    run_at = out.add(runs)
    mapped = [bytes(near(*c) for c in t) for t in tabs]
    col_at = out.add(b''.join(mapped))
    fast_at = pack_fast_sky(out, s, tabs, mapped, rooms)
    return out.add(struct.pack('<2H2BH4I', w, h, s['base'], len(tabs), 0, row_at, run_at, col_at, fast_at))


def pack(pal=None, rooms=None):
    """The blob, in the colours of `pal` (256 x (r, g, b) of 5 bits; none: a stand-in palette, for the checks)."""
    near = stpal.Nearest(pal or stpal.standin())
    rooms = rooms or G.build_rooms()
    G.check(rooms)
    pool = Pool()
    nodes, ents, look0, look_no = pack_words(pool)
    out = Out(HEAD + NROOM * ROOM)
    recs, maps = [], {}
    for rid in range(NROOM):
        r = rooms.get(rid)
        recs.append(pack_room(r, out, pool, near, maps, look_no) if r else bytes(ROOM))    # (no room 0: the hangar is the old docked view)
    fig_b, nfig = pack_figures(out, near)
    face_b = pack_faces(out, near)
    file_b, nfile = pack_files(pool)
    off_sky = pack_sky(out, near, rooms)
    off_node = out.add(b''.join(struct.pack('<2BHHBB', *n) for n in nodes))
    off_ent = out.add(b''.join(struct.pack('<4BHH', cr, cd, fl, 0, nd, i) for (cr, cd, fl, nd, i) in ents))
    off_fig = out.add(fig_b)
    off_face = out.add(face_b)
    off_file = out.add(file_b)
    off_text = out.add(pool.pack())
    body = b''.join(recs) + bytes(out.b)
    body += bytes(-len(body) % 4)
    size = HEAD + len(body)
    head = struct.pack('<I6H9I', MAGIC, VER, NROOM, len(nodes), len(ents), len(pool.s), nfig,
                       HEAD, off_node, off_ent, off_text, off_fig, off_face, off_file, off_sky, size)
    head += struct.pack('<I2H', zlib.crc32(body) & 0xffffffff, nfile, look0)
    assert len(head) == HEAD
    return head + body


# ---- reading a blob back (the tests, and --list) ----
def parse(b):
    """The blob as dictionaries (every record, by the names station.h gives its fields)."""
    def rec(fmt, names, at):
        return dict(zip(names.split(), struct.unpack_from(fmt, b, at)))

    def text(i):
        o = struct.unpack_from('<I', b, h['off_text'] + 4 * i)[0]
        end = b.index(b'\0', h['off_text'] + o)
        return b[h['off_text'] + o:end].decode('ascii')

    def parts(at, n):
        out = []
        for k in range(n):
            p = rec('<BBHIII', 'nv nf pad off_v off_f off_n', at + PART * k)
            p['v'] = [struct.unpack_from('<3h', b, p['off_v'] + 6 * i) for i in range(p['nv'])]
            p['f'] = [struct.unpack_from('<9B', b, p['off_f'] + 9 * i) for i in range(p['nf'])]
            p['n'] = [struct.unpack_from('<3h', b, p['off_n'] + 6 * i) for i in range(p['nf'])]
            out.append(p)
        return out

    h = rec('<I6H10I2H', 'magic ver nroom nnode nent ntext nfig off_room off_node off_ent off_text off_fig off_face '
            'off_file off_sky size crc nfile look0', 0)
    h['crc_ok'] = zlib.crc32(b[HEAD:]) & 0xffffffff == h['crc']
    h['texts'] = [text(i) for i in range(h['ntext'])]
    rooms = []
    for k in range(h['nroom']):
        r = rec('<8B3hH8I', 'nparts nbox ncam nuse ncrew nwin ceilc floorc hx hz zmin title off_parts off_box off_cam off_use '
                'off_crew off_win off_pmap off_more', h['off_room'] + ROOM * k)
        if r['off_more']:
            r.update(rec('<5h3H', 'skyx skyy shx shy shz shyaw shscale nview', r['off_more']))
            r['views'] = [rec('<I4B', 'off_parts nparts pad0 pad1 pad2', r['off_more'] + 16 + 8*i) for i in range(r['nview'])]
            for v in r['views']:
                v['parts'] = parts(v['off_parts'], v['nparts'])
        r['parts'] = parts(r['off_parts'], r['nparts'])
        r['boxes'] = [struct.unpack_from('<4h', b, r['off_box'] + 8 * i) for i in range(r['nbox'])]
        r['cams'] = [rec('<10h', 'px py pz ty tz x0 x1 z0 z1 follow', r['off_cam'] + CAM * i) for i in range(r['ncam'])]
        r['uses'] = [rec('<4hBBBBhH', 'x z sx sz r4 kind arg flags ly label', r['off_use'] + USE * i) for i in range(r['nuse'])]
        r['crew'] = [rec('<2hH2B', 'x z yaw crew cond', r['off_crew'] + CREW * i) for i in range(r['ncrew'])]
        r['windows'] = [struct.unpack_from('<4h', b, r['off_win'] + 8 * i) for i in range(r['nwin'])]
        r['pmap'] = b[r['off_pmap']:r['off_pmap'] + 256] if r['off_pmap'] else b''
        rooms.append(r)
    h['rooms'] = rooms
    h['nodes'] = [rec('<2BHHBB', 'speaker flags text next cond act', h['off_node'] + NODE * i) for i in range(h['nnode'])]
    h['ents'] = [rec('<4BHH', 'crew cond flags pad node id', h['off_ent'] + ENT * i) for i in range(h['nent'])]
    figs = []
    for k in range(h['nfig']):
        f = rec('<Hh8BII', 'scale radius npose n0 n1 n2 r0 r1 r2 nattack off_parts off_pmap', h['off_fig'] + FIG * k)
        counts = [f['n0'], f['n1'], f['n2']][:f['npose']] + [f['r0'], f['r1'], f['r2']][:f['npose']]
        f['poses'] = [parts(f['off_parts'] + PART * sum(counts[:i]), counts[i]) for i in range(f['npose'])]
        f['room'] = [parts(f['off_parts'] + PART * sum(counts[:i]), counts[i]) for i in range(f['npose'], 2 * f['npose'])]
        f['attack'] = parts(f['off_parts'] + PART * sum(counts), f['nattack'])
        figs.append(f)
    h['figs'] = figs
    h['faces'] = [rec('<4I', 'calm glad grave file', h['off_face'] + FACE * k) for k in range(NFACE)]
    files = []
    for k in range(h['nfile']):
        at = h['off_file'] + FILE * k
        f = rec('<2B5H', 'who cond sealed name role kind home', at)
        f['pages'] = [rec('<H2B2H', 'title cond flags text lock', at + 12 + 8 * i) for i in range(3)]
        files.append(f)
    h['files'] = files
    s = rec('<2H2BH4I', 'w h base ntab pad off_row off_run off_col off_fast', h['off_sky'])
    s['starts'] = list(struct.unpack_from('<%dH' % (s['h'] + 1), b, s['off_row']))
    s['runs'] = [struct.unpack_from('<2H', b, s['off_run'] + 4 * i) for i in range(s['starts'][-1])]
    s['tabs'] = [b[s['off_col'] + 16 * i:s['off_col'] + 16 * i + 16] for i in range(s['ntab'])]
    s['fast'] = [rec('<4H2h2I', 'x y w h ox oy off_ids off_pixels', s['off_fast'] + i * SKY_FAST)
                 for i in range(h['nroom'])]
    h['sky'] = s
    return h


# ---- the walker's rules, as station.c has them (free_at, near_scan), over a parsed room: for the tests, which walk up to
# everybody and everything by them, and for report(), which names what he cannot get to. `there`: bit i is set while the
# room's i-th crew record's condition holds (the game's own answer, or a guess) ----
WALL, BODY, CREWR, TALKR = 140, 130, 200, 330       # station.c: how near his middle comes to a wall, a box, the crew; how near to speak


def on_mat(room, x, z, pad=0):
    """On a door's mat (or within pad of it): a step there leaves the room."""
    return any(u['kind'] == G.U_DOOR and abs(x - u['x']) < u['r4'] * 4 + pad and abs(z - u['z']) < u['r4'] * 4 + pad
               for u in room['uses'])


def ground(room, there, x, z):
    """Free ground for the walker's middle: inside the walls, clear of the boxes and of the crew who are there."""
    if not (-room['hx'] + WALL <= x <= room['hx'] - WALL and room['zmin'] <= z <= room['hz'] - WALL):
        return False
    if any(x0 - BODY < x < x1 + BODY and z0 - BODY < z < z1 + BODY for (x0, z0, x1, z1) in room['boxes']):
        return False
    return not any(there >> i & 1 and (x - c['x']) ** 2 + (z - c['z']) ** 2 < CREWR ** 2 for i, c in enumerate(room['crew']))


def reach(room, there, x, z):
    """What is in reach from (x, z), as StState.near has it (a U_* kind << 5 | its index + 1; 0 nothing): the crew who
    are there first, then the consoles, then the things to look at."""
    for i, c in enumerate(room['crew']):
        if there >> i & 1 and (x - c['x']) ** 2 + (z - c['z']) ** 2 < TALKR ** 2:
            return G.U_TALK << 5 | (i + 1)
    for i, u in enumerate(room['uses']):
        if u['kind'] == G.U_TERM and abs(x - u['x']) < u['r4'] * 4 and abs(z - u['z']) < u['r4'] * 4:
            return G.U_TERM << 5 | (i + 1)
    for i, u in enumerate(room['uses']):
        if u['kind'] == G.U_LOOK and (x - u['x']) ** 2 + (z - u['z']) ** 2 < (u['r4'] * 4) ** 2:
            return G.U_LOOK << 5 | (i + 1)
    return 0


def standpoint(room, there, x, z, radius, want, side=0, free=True):
    """Where to walk up to a place round (x, z): of the points (40 apart, clear of the door mats) that `want` is in
    reach from, the nearest to in front of it (toward the camera) and `side` to its right. Free ground only, unless
    free is False. None: there is no such point."""
    grid = [(x + dx, z + dz) for dx in range(-radius, radius + 1, 40) for dz in range(-radius, radius + 1, 40)]
    spots = [p for p in grid if reach(room, there, *p) == want and not on_mat(room, *p, pad=30)
             and (not free or ground(room, there, *p))]
    return min(spots, key=lambda p: (p[0] - (x + side)) ** 2 + (p[1] - (z - radius * 2 // 3)) ** 2) if spots else None


def places(room):
    """(want, x, z, radius, crew record or None) of everybody and everything in a room that A does something with."""
    out = [(G.U_TALK << 5 | (i + 1), c['x'], c['z'], TALKR, i) for i, c in enumerate(room['crew'])]
    out += [(u['kind'] << 5 | (i + 1), u['x'], u['z'], u['r4'] * 4, None) for i, u in enumerate(room['uses'])
            if u['kind'] in (G.U_TERM, G.U_LOOK)]
    return out


def unreached(h):
    """What no free ground reaches: (never, at_times), each a list of 'ROOM: WHAT'. never: not even with only those of
    the room's crew there who always are (and, for a crew member, himself); at_times: not while everybody who can
    stand in the room does (fewer people only ever leave more ground and less to be spoken to first)."""
    never, at_times = [], []
    for k, room in enumerate(h['rooms']):
        if not room['nparts']:
            continue
        always = sum(1 << i for i, c in enumerate(room['crew']) if not c['cond'])
        everybody = (1 << len(room['crew'])) - 1
        for (want, x, z, radius, who) in places(room):
            if who is not None:
                name = W.NAMES[room['crew'][who]['crew']]
            else:
                name = h['texts'][room['uses'][(want & 31) - 1]['label']]
            name = '%s: %s' % (h['texts'][room['title']], name)
            few = always | (1 << who if who is not None else 0)
            if standpoint(room, few, x, z, radius, want) is None:
                never.append(name)
            elif standpoint(room, everybody, x, z, radius, want) is None:
                at_times.append(name)
    return never, at_times


def report(b):
    h = parse(b)
    kinds = [sum(1 for e in h['ents'] if e['flags'] == f) for f in (0, E_REPEAT, E_MSG, E_LOG, E_LOOK)]
    never, at_times = unreached(h)
    return 'station: %d bytes, %d rooms, %d talks, %d chatter, %d messages, %d log entries, %d looks, %d nodes, %d texts, %d files' % (
        len(b), sum(1 for r in h['rooms'] if r['nparts']), kinds[0], kinds[1], kinds[2], kinds[3], kinds[4], h['nnode'], h['ntext'],
        h['nfile']) + ''.join('\nstation: NO FREE GROUND REACHES %s' % n for n in never) + ''.join(
        '\nstation: no free ground reaches %s while everybody who can be in the room is' % n for n in at_times)


def build(rom=None, orig=None, gen=None):
    """tools/s2build.py's hook: the blob for the link, in the colours of the player's own ROM."""
    pal = None
    if orig is not None:
        import mkpal
        pal = mkpal.palette(orig)
    b = pack(pal)
    print(report(b))
    return b


if __name__ == '__main__':
    b = pack()
    if '--list' in sys.argv:
        h = parse(b)
        for e in h['ents']:
            n = h['nodes'][e['node']]
            print('%3d %-7s cond %02x flags %d  %s' % (e['id'], W.NAMES[e['crew']], e['cond'], e['flags'], h['texts'][n['text']].replace('\n', ' / ')))
    if '--out' in sys.argv:
        open(sys.argv[sys.argv.index('--out') + 1], 'wb').write(b)
    print(report(b))
