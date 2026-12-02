"""Fox Station (stage 2, S): the docked walker. Dock, go in, every room (shots), the walker and the camera nodes, the doors, the talks,
the things to look at, the terminals, the crew files, the leave, and the hangar clear of Payback's sprites. Shots under $SHOTS.
What the rooms hold is read from the blob the tree packs (tools/content/station.py: the ROM's own is the same in other colours),
and the walker is put on free ground by that file's copy of station.c's rules: no place here is written out by hand.

    SP=.. ROM=x.gba ELF=x.elf [SHOTS=dir] python3 tests/s2/station.py        (from stuntfox/)
"""
import importlib.util
import re
import struct
import sys
import h
from h import *

SHOTS = os.environ.get('SHOTS', SP + '/v12/s2/S/shots')
os.makedirs(SHOTS, exist_ok=True)
ck = Check()


def shot(name):
    e.frame.save('%s/st_%s.png' % (SHOTS, name))


def setv(a, v):
    for i in range(3):
        e.write32(a + 4 * i, int(v[i]) & 0xffffffff)


def dock():
    merged_state(e)
    run(5)
    run(90, ['SELECT'])
    run(30)
    B = S['ship']
    sx, sy, sz = [r32(S['station_pos'] + 4 * i) for i in range(3)]
    setv(B, ((sx + 3000) << 8, (sy - 140) << 8, (sz + 9000) << 8))
    setv(B + 12, (0, 0, -(90 << 8)))
    setv(B + 24, (-16384, 0, 0))
    setv(B + 36, (0, 16384, 0))
    setv(B + 48, (0, 0, -16384))
    run(20, ['A'])
    run(40, ['SELECT'])
    for k in range(30):
        run(30)
        if r32(S['sg_state']) == 2:
            break
    return r32(S['sg_state']) == 2


def st(a):
    return mb(33, a)


def htap(k, after=16):                   # (the hangar polls the pad about every 5 frames: a tap must outlast one)
    tap(k, hold=8, after=after)


def where():
    return (st(0), st(1), st(2), st(3))


def dispcnt():
    return e.read16(0x4000000) if hasattr(e, 'read16') else struct.unpack('<H', e.read(0x4000000, 2))[0]


def header_enums():
    """station.h's enums by name (the blob's numbers must agree with them)."""
    src = open(h.START + '/src/station.h').read()
    out = {}
    for body in re.findall(r'enum \{([^}]*)\}', src):
        v = 0
        for item in body.split(','):
            item = item.split('/*')[0].strip()
            if not item:
                continue
            if '=' in item:
                item, val = (x.strip() for x in item.split('='))
                v = int(val, 0)
            out[item] = v
            v += 1
    return out


def defines():
    """station.c's numbers by name (WALK, RUN, DWELL, HYST, DOOR_CD, PAN, TURN ...)."""
    src = open(h.START + '/src/station.c').read()
    return {m.group(1): int(m.group(2)) for m in re.finditer(r'#define (\w+) (\d+)\b', src)}


def packer():
    """tools/content/station.py (this file has its name: it is loaded by its path)."""
    spec = importlib.util.spec_from_file_location('station_packer', h.START + '/tools/content/station.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def put(x, z):
    """The walker onto a spot of his room: both numbers between two frames, so that he is never anywhere else (on a door's mat, say)."""
    e.write32(S['stw'], (x & 0xffff) | (z & 0xffff) << 16)
    run(4)


def enter(r, wait):
    """Into a room by the mailbox, any page closed, and wait until a door may be taken again."""
    mb(39, 0)
    ok = mb(34, r) == r
    run(wait)
    return ok


def heard():
    """The heard story talks, a bit a talk's number: 1..63 and 64..127."""
    return sum((mb(33, a) & 0xffffffff) << s for (a, s) in ((14, 0), (15, 32), (22, 64), (23, 96)))


def node_for(room, node, x, z, hyst):
    """station.c's want_node: the walker's own camera node while he is within its region and the band round it, else the first
    whose region holds him, else the nearest by x."""
    cams = room['cams']

    def inside(c, pad):
        return c['x0'] - pad <= x <= c['x1'] + pad and c['z0'] - pad <= z <= c['z1'] + pad
    if node < len(cams) and inside(cams[node], hyst):
        return node
    best, bd = 0, 1 << 30
    for i, c in enumerate(cams):
        if inside(c, 0):
            return i
        d = c['x0'] - x if x < c['x0'] else x - c['x1'] if x > c['x1'] else 0
        if d < bd:
            bd, best = d, i
    return best


def walk_to(P, room, mask, x, z, dx, dz, step):
    """Where station.c's walk() leaves him when he walks one way until something stops him, and what that is
    (None: the way crosses a door's mat, or he cannot take a step)."""
    x0, z0 = x, z
    while P.ground(room, mask, x + dx * step, z + dz * step):
        x, z = x + dx * step, z + dz * step
        if P.on_mat(room, x, z, 30):
            return None
    if (x, z) == (x0, z0):
        return None
    nx, nz = x + dx * step, z + dz * step
    if not (-room['hx'] + P.WALL <= nx <= room['hx'] - P.WALL and room['zmin'] <= nz <= room['hz'] - P.WALL):
        what = 'wall' if dz >= 0 else 'near edge'
    elif any(x0_ - P.BODY < nx < x1_ + P.BODY and z0_ - P.BODY < nz < z1_ + P.BODY for (x0_, z0_, x1_, z1_) in room['boxes']):
        what = 'box'
    else:
        what = 'crew'
    return (x, z), what


def sweep(room, xs, z, node, hyst):
    """The walker put along xs: the cuts the game makes [(x, node)], and the nodes want_node gives one after the other."""
    cuts, want, last = [], [node], node
    for x in xs:
        put(x, z)
        nn = st(3)
        if nn != last:
            cuts.append((x, last, nn))
            last = nn
        w = node_for(room, want[-1], x, z, hyst)
        if w != want[-1]:
            want.append(w)
    run(40)
    if st(3) != last:
        cuts.append((xs[-1], last, st(3)))
    return cuts, want


if __name__ == '__main__':
    P = packer()
    G, W = P.G, P.W
    blob = P.parse(P.pack())
    rooms = blob['rooms']
    en, df = header_enums(), defines()
    NAMES = ('HANGAR', 'HUB', 'OPS', 'WORKSHOP', 'NAV', 'LOUNGE', 'TROPHY', 'COMMS', 'QUARTERS', 'DECK')
    for name in NAMES:
        ck(en['R_' + name] == getattr(G, name), 'station.h R_%s is stgeo.%s' % (name, name), '%s %s' % (en['R_' + name], getattr(G, name)))
    for name in ('DOOR', 'TALK', 'TERM', 'PAD', 'LOOK'):
        ck(en['U_' + name] == getattr(G, 'U_' + name), 'station.h U_%s is stgeo.U_%s' % (name, name))
    for name in ('BRIEF', 'CONTRACT', 'TRAVEL', 'SHOP', 'PAINT', 'MAP', 'TROPHY', 'COMMS', 'MSGS', 'RECAP', 'LOG', 'QUICK', 'EVA', 'FILES'):
        ck(en['T_' + name] == getattr(G, 'T_' + name), 'station.h T_%s is stgeo.T_%s' % (name, name))
    ck((df['BODY'], df['CREWR'], df['TALKR']) == (P.BODY, P.CREWR, P.TALKR), 'the packer walks by station.c\'s numbers')
    ck(dock(), 'docked')
    run(60)
    shot('hangar')
    ck(st(8) == 1 and not dispcnt() & 0x1000, 'the hangar is clear of Payback\'s sprites', hex(dispcnt()))
    ck(mb(40) not in (None, -1), 'blob good', str(mb(40)))
    n = mb(40)
    ck(n >> 16 == en['R_N'] == blob['nroom'] == 10, 'ten rooms (hangar included)', '%d rooms' % (n >> 16))
    ck(n & 0xffff == blob['nent'] and mb(40, 1) == blob['nnode'] and mb(40, 2) == blob['ntext'] and mb(40, 3) == blob['look0']
       and mb(40, 4) == blob['nfile'] and mb(40, 5) == blob['nfig'] and mb(40, 6) == blob['size'],
       'the ROM\'s blob has the tree\'s numbers', '%d entries, %d bytes' % (n & 0xffff, mb(40, 6)))
    ck(mb(33, 17) == 52, 'the walker state is 52 bytes', str(mb(33, 17)))

    # the STATION line on the hangar menu
    for _ in range(4):
        htap('DOWN')
    shot('menu_station_line')
    htap('A', after=40)
    ck(st(0) == 1, 'STATION on the menu goes into the hub', str(where()))
    ck(st(8) == 1 and not dispcnt() & 0x1000, 'Payback sprites are off in the hub', hex(dispcnt()))
    run(30)
    shot('hub_a')
    hub = rooms[G.HUB]
    back = [u for u in hub['uses'] if u['kind'] == G.U_DOOR and u['arg'] == G.HANGAR]
    ck(len(back) == 1 and (st(1), st(2)) == (back[0]['sx'], back[0]['sz']) and not P.on_mat(hub, st(1), st(2)),
       'he arrives at the hangar\'s door, clear of its mat', str(where()))

    # the camera: nodes, hysteresis, dwell. Put along the hub from end to end, the cuts are want_node's, one node after the other,
    # none before the walker is HYST outside the node's region, and none flapping at a border
    zc = st(2)
    xs = [x for x in range(-hub['hx'] + 200, hub['hx'] - 199, 40) if not P.on_mat(hub, x, zc, 30)]   # (a mat would take him out)
    put(xs[0], zc), run(df['DWELL'] + 20)
    first = st(3)
    ck(node_for(hub, first, xs[0], zc, df['HYST']) == first, 'the camera node at the hub\'s left end holds the walker', str(where()))
    cuts, want = sweep(hub, xs, zc, first, df['HYST'])
    ck([c[2] for c in cuts] == want[1:], 'along the hub to the right: the cuts want_node gives, %s' % ' > '.join(map(str, want)), str(cuts))
    ck(all(x > hub['cams'][a]['x1'] + df['HYST'] for (x, a, b) in cuts), 'every cut well clear of the node\'s border (hysteresis)', str(cuts))
    shot('hub_c')
    cuts2, want2 = sweep(hub, xs[::-1], zc, st(3), df['HYST'])
    ck([c[2] for c in cuts2] == want2[1:], 'and back left: %s' % ' > '.join(map(str, want2)), str(cuts2))
    ck(all(x < hub['cams'][a]['x0'] - df['HYST'] for (x, a, b) in cuts2), 'every cut well clear of the border again', str(cuts2))
    ck(len(hub['cams']) < 2 or (cuts and cuts2), 'a hub of several camera nodes cuts')
    if cuts:                                 # a walker hovering at a border does not flap
        b = hub['cams'][cuts[0][1]]['x1']
        zw = next((z for z in [zc] + list(range(hub['zmin'] + 40, hub['hz'] - 200, 60))
                   if not any(P.on_mat(hub, b + d, z, 30) for d in (-88, -44, 0, 44, 88))), zc)
        put(b - 600, zw), run(df['DWELL'] + 20)
        put(b, zw)
        flaps, last = 0, st(3)
        for i in range(80):
            run(2, ['LEFT'] if i % 2 else ['RIGHT'])
            if st(3) != last:
                flaps += 1
                last = st(3)
        ck(flaps <= 2 and st(0) == 1, 'wobbling across a border: at most %d cuts' % flaps, str(flaps))

    # collision: he walks until a wall, the near edge, a box or somebody stops him, and stands where the room's own numbers say.
    # Nothing kills
    ck(enter(1, df['DOOR_CD'] + 10), 'back to the hub')
    mask = st(24)
    seen = {}
    for x in range(-hub['hx'] + 300, hub['hx'] - 299, 100):
        for z in range(hub['zmin'] + 60, hub['hz'] - 200, 100):
            if not P.ground(hub, mask, x, z) or P.on_mat(hub, x, z, 30):
                continue
            for (key, dx, dz) in (('UP', 0, 1), ('DOWN', 0, -1), ('LEFT', -1, 0), ('RIGHT', 1, 0)):
                end = walk_to(P, hub, mask, x, z, dx, dz, df['WALK'])
                if end and (key, end[1]) not in seen and sum(1 for k in seen if k[1] == end[1]) < 2:
                    seen[(key, end[1])] = (x, z, end[0])
    # (the real hub is lined with doors, piers and the desk: a straight walk ends at one of those or at a door's mat before any
    # wall, so a wall is not asked for, only that both kinds of stop are there to be walked into: the near edge and a thing)
    ck(any(k[1] in ('wall', 'box') for k in seen) and any(k[1] == 'near edge' for k in seen),
       'the hub has ways to its walls or its furniture and its near edge', str(sorted(seen)))
    for (key, what), (x, z, end) in sorted(seen.items()):
        put(x, z)
        run((abs(end[0] - x) + abs(end[1] - z)) // df['WALK'] + 40, [key])
        ck((st(1), st(2)) == end and st(0) == 1, 'walking %s from (%d, %d): the %s stops him at %s' % (key, x, z, what, end), str(where()))
    ck(mb(33, 17) == 52, 'still alive and ticking')
    # standing against what stops him he stands: no walking on the spot
    (key, what), (x, z, end) = sorted(seen.items())[0]
    put(*end), run(10, [key])
    ck(e.read(S['stw'] + 21, 1)[0] == 0, 'against the %s he stands still (no walking on the spot)' % what)

    # R runs
    far = [(x, z) for (key, what), (x, z, end) in seen.items() if key == 'RIGHT' and end[0] - x >= 25 * df['RUN']]
    far += [(end[0], end[1]) for (key, what), (x, z, end) in seen.items() if key == 'LEFT' and x - end[0] >= 25 * df['RUN']]
    if ck(bool(far), 'the hub has a straight way to run along'):
        put(*far[0])
        a = st(1)
        run(20, ['RIGHT'])
        b = st(1)
        put(*far[0])
        run(20, ['RIGHT', 'R'])
        c = st(1)
        ck(c - a > b - a >= 15 * df['WALK'] and c - a >= 15 * df['RUN'], 'R runs', '%d vs %d' % (c - a, b - a))

    # each door leads to its room, which has a way back; he arrives at the door that leads back, clear of its mat (no bounce)
    for u in hub['uses']:
        if u['kind'] != G.U_DOOR:
            continue
        to = u['arg']
        enter(1, df['DOOR_CD'] + 10)
        put(u['x'], u['z'])
        run(6)
        r = st(0)
        ok = r == to
        if to == G.QUARTERS:                 # (the quarters: locked until the campaign opens them)
            ok = r in (1, G.QUARTERS)
        ck(ok, 'the hub\'s door %s leads to room %d' % (blob['texts'][u['label']], to), 'room %d' % r)
        if r in (0, 1):
            continue
        run(40)
        shot('door%d' % to)
        ck(st(0) == r, 'no bounce back out of the door', 'room %d' % st(0))
        home = [d for d in rooms[r]['uses'] if d['kind'] == G.U_DOOR and d['arg'] == G.HUB]
        ck(len(home) == 1 and (st(1), st(2)) == (home[0]['sx'], home[0]['sz']) and not P.on_mat(rooms[r], st(1), st(2)),
           '%s: arrived at the door back, clear of its mat' % NAMES[r], str(where()))
        if home:
            run(df['DOOR_CD'])
            put(home[0]['x'], home[0]['z'])
            run(6)
            ck((st(0), st(1), st(2)) == (1, u['sx'], u['sz']), '%s: its door leads back to the hub, to this door' % NAMES[r], str(where()))
    ck(mb(33, 17) == 52, 'rooms survived')
    ck(enter(1, 30), 'back to the hub')

    # the crew who are aboard now: A speaks, A again goes on, the lines end, it is heard; talking again gives other words
    mb(38)
    ck(heard() == 0, 'nothing is heard at the start')
    spoken = 0
    for rid in range(G.HUB, G.DECK + 1):
        r = rooms[rid]
        enter(rid, 10)
        mask = st(24)
        ck(mask == sum(1 << i for i, c in enumerate(r['crew']) if mb(43, c['cond'])), '%s: who is there is who the campaign says' % NAMES[rid], bin(mask))
        for i, c in enumerate(r['crew']):
            if not mask >> i & 1:
                continue
            cr = W.NAMES[c['crew']]
            spot = P.standpoint(r, mask, c['x'], c['z'], P.TALKR, G.U_TALK << 5 | (i + 1), side=170)
            if not ck(spot is not None, '%s: free ground to speak to %s from' % (NAMES[rid], cr)):
                continue
            put(*spot), run(8)
            near = st(6)
            ck(near == G.U_TALK << 5 | (i + 1), '%s: in reach of %s' % (NAMES[rid], cr), hex(near))
            ev0 = events()['TALK']
            htap('A', after=12)
            ck(st(5) != 0 and st(25) == c['crew'], '%s: A starts the talk with %s' % (NAMES[rid], cr), 'entry %d' % st(5))
            e1 = st(5)
            run(60)
            shot('talk_%s_%s' % (NAMES[rid].lower(), cr.lower()))
            n = 0
            while st(5) and n < 30:
                htap('A', after=10)
                n += 1
            ck(st(5) == 0 and 1 <= n < 30, '%s: it ends after %d presses' % (NAMES[rid], n))
            ck(events()['TALK'] == ev0 + 1, '%s: the story is told (EV_TALK)' % NAMES[rid], str(events()['TALK'] - ev0))
            if st(4) & 255:                      # (some talk ends by pointing at the crew's own console: it opens it)
                shot('talk_%s_opens' % NAMES[rid].lower())
                htap('B', after=14)
                ck(st(4) & 255 == 0 and st(0) == rid, '%s: the console the talk opened closes with B' % NAMES[rid], str(where()))
            if e1 < 128:
                ck(heard() >> e1 & 1, '%s: talk %d is heard' % (NAMES[rid], e1))
            else:
                ck(heard() >> 128 == 0, '%s: chatter is not kept' % NAMES[rid])
            htap('A', after=12)
            e2 = st(5)
            ck(e2 not in (0, e1), '%s: the next talk has other words' % NAMES[rid], 'entry %d then %d' % (e1, e2))
            if e2:
                h0 = heard()
                htap('B', after=12)
                ck(st(5) == 0 and heard() == h0, '%s: B cuts it short, and it is not heard' % NAMES[rid])
            spoken += 1
    ck(spoken >= 6, 'most of the crew are aboard and were spoken to', str(spoken))

    # the things to look at: A opens one (nobody speaks, nothing is kept, no story is told), A again closes it
    looked = 0
    for rid in range(G.HUB, G.DECK + 1):
        r = rooms[rid]
        enter(rid, 10)
        mask = st(24)
        for i, u in enumerate(r['uses']):
            if u['kind'] != G.U_LOOK:
                continue
            name = '%s: %s' % (NAMES[rid], blob['texts'][u['label']])
            spot = P.standpoint(r, mask, u['x'], u['z'], u['r4'] * 4, G.U_LOOK << 5 | (i + 1))
            if spot is None:                 # (the build's log names it: station.py's report)
                print('NOTE  %s: no free ground reaches it' % name, flush=True)
                continue
            put(*spot), run(8)
            ck(st(6) == G.U_LOOK << 5 | (i + 1), '%s: in reach' % name, hex(st(6)))
            ev0, h0 = events()['TALK'], heard()
            htap('A', after=12)
            ent = blob['ents'][blob['look0'] + u['arg']]
            ck(st(5) == ent['id'] >= 128 and st(25) == 0, '%s: A opens it, and nobody speaks' % name, 'entry %d' % st(5))
            if not looked:
                shot('look_%s' % NAMES[rid].lower())
            n = 0
            while st(5) and n < 12:
                htap('A', after=10)
                n += 1
            ck(st(5) == 0 and st(4) & 255 == 0 and events()['TALK'] == ev0 and heard() == h0, '%s: it closes after %d presses, nothing kept' % (name, n))
            looked += 1
    ck(looked > 0, 'there are things to look at', str(looked))

    # the terminals
    for rid in range(G.HUB, G.DECK + 1):
        r = rooms[rid]
        enter(rid, 10)
        mask = st(24)
        for i, u in enumerate(r['uses']):
            if u['kind'] != G.U_TERM:
                continue
            t, label = u['arg'], blob['texts'][u['label']]
            spot = P.standpoint(r, mask, u['x'], u['z'], u['r4'] * 4, G.U_TERM << 5 | (i + 1))
            if not ck(spot is not None, '%s: free ground at terminal %s' % (NAMES[rid], label)):
                continue
            put(*spot), run(8)
            ck(st(6) == G.U_TERM << 5 | (i + 1), '%s: in reach of terminal %s' % (NAMES[rid], label), hex(st(6)))
            htap('A', after=16)
            ck(st(4) & 255 == t, '%s: A opens %s' % (NAMES[rid], label), 'term %d' % (st(4) & 255))
            shot('term_%s_%s' % (NAMES[rid].lower(), label.lower().replace(' ', '_')))
            if t == G.T_FILES:                   # (a new page holds PAN ticks before a key turns it: no flashing)
                run(2 * df['PAN'])
            htap('DOWN', after=10)
            if t == G.T_FILES:
                turned = st(4) >> 8 == 1 << 8    # (file 0, its page 1)
                run(2 * df['PAN'])
            htap('RIGHT', after=10)
            if t == G.T_TROPHY:
                shot('term_trophy_p2')
            if t == G.T_MAP:                     # (RIGHT turns the holo map into the space walks; the way back waits a second: no flashing)
                ck(st(4) & 255 == G.T_EVA, 'NAV: RIGHT on the holo map turns to the space walks')
                shot('term_nav_space_walks')
                htap('LEFT', after=10)
                ck(st(4) & 255 == G.T_EVA, 'NAV: LEFT at once is held (the turn waits)')
                run(df['TURN'] + df['PAN'])
            if t == G.T_FILES:
                ck(turned and st(4) >> 8 == 1, 'the crew files: DOWN turns a page, RIGHT the next file at its first page', hex(st(4)))
            htap('LEFT', after=10)
            htap('B', after=14)
            if t == G.T_MSGS and st(4) & 255:
                htap('B', after=14)                  # (messages sit under comms: B goes up one)
            ck(st(4) & 255 == 0, '%s: B closes %s' % (NAMES[rid], label), 'term %d' % (st(4) & 255))
            run(df['PAN'])
    ck(mb(33, 17) == 52, 'terminals survived')

    # the quick menu, and the crew files on it
    enter(1, 10)
    htap('L', after=16)
    ck(st(4) & 255 == G.T_QUICK, 'L opens the quick menu', 'term %d' % (st(4) & 255))
    shot('quick')
    htap('B', after=14)
    ck(st(4) & 255 == 0, 'B closes it')
    htap('L', after=16)
    for _ in range(6):
        htap('DOWN', after=4)
    htap('A', after=16)
    ck(st(4) == G.T_FILES, 'CREW FILES, the quick menu\'s seventh line, opens the files at the first', hex(st(4)))
    shot('files')
    turns = []
    for key in ('RIGHT', 'A', 'DOWN', 'DOWN', 'UP', 'LEFT', 'LEFT'):
        htap(key, after=10)
        turns.append(st(4) >> 8)
    nf = blob['nfile']
    ck(turns == [1, 1 | 1 << 8, 1 | 2 << 8, 1, 1 | 2 << 8, 0, nf - 1], 'LEFT RIGHT turn the files, A UP DOWN their pages', str(turns))
    run(df['PAN'])
    run(2, ['A']), run(2), run(2, ['A']), run(2), run(2, ['RIGHT']), run(20)
    ck(st(4) >> 8 == (nf - 1) | 1 << 8, 'a page that came up is held against a mashed button (PAN)', hex(st(4)))
    htap('B', after=14)
    ck(st(4) & 255 == 0, 'B closes the files')

    # P8: a room nothing moves in is drawn twice and then left alone; the frames on screen then never differ (both pages hold it)
    enter(1, 60)
    ck(st(7) == 2, 'P8: an idle room is held (both pages drawn)', 'same %d' % st(7))
    fr = []
    for _ in range(8):
        run(1)
        fr.append(e.frame.tobytes())
    ck(all(f == fr[0] for f in fr), 'P8: eight frames in a row are the same picture')
    k0 = r32(S['key_calls'])
    run(60)
    ck(r32(S['key_calls']) - k0 >= 28, 'P8: the frame hook still runs every tick while held', 'calls %d' % (r32(S['key_calls']) - k0))
    put(*far[0]) if far else None
    run(40)
    run(10, ['RIGHT'])
    run(2)
    ck(st(7) < 2, 'P8: a step takes the hold off at once', 'same %d' % st(7))

    # P9: Payback's sprites are off in a room and in the hangar, back on for a pause
    ck(not dispcnt() & 0x1000, 'P9: off in the hub', hex(dispcnt()))
    htap('START', after=30)
    paused = dispcnt() & 0x1000
    htap('START', after=45)
    ck(paused and not dispcnt() & 0x1000, 'P9: back on while paused, off again after', 'paused %s then %s' % (hex(paused), hex(dispcnt())))

    # out through the hangar door and back to Payback's menu
    enter(1, df['DOOR_CD'] + 10)
    htap('B', after=30)
    ck(st(0) == 0, 'B in the hub goes to the hangar', str(where()))
    run(20)
    ck(st(8) == 1 and not dispcnt() & 0x1000, 'the hangar stays clear of the sprites', hex(dispcnt()))
    shot('hangar_back')
    htap('START', after=30)
    paused = dispcnt() & 0x1000
    htap('START', after=45)
    ck(paused and not dispcnt() & 0x1000, 'the hangar\'s pause menu has its sprites, and they go again', 'paused %s then %s' % (hex(paused), hex(dispcnt())))
    ck(r32(S['sg_state']) == 2, 'still docked')
    htap('DOWN')
    shot('menu_launch')
    htap('A', after=10)
    for k in range(40):
        run(15)
        if r32(S['sg_state']) != 2:
            break
    ck(r32(S['sg_state']) != 2, 'LAUNCH still launches', 'state %d' % r32(S['sg_state']))
    run(60)
    ck(dispcnt() & 0x1000, 'the sprites are on in flight', hex(dispcnt()))
    ck.done()
