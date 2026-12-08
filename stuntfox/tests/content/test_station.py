"""Fox Station's blob (tools/content/station.py), with no ROM: the pack of the committed modules (stgeo, stwords, stpeople,
stfaces, stsky) in the stand-in palette, read back record by record. Every text fits its place, the talks' numbers are
the ones the saves keep, every place to look at, every figure, portrait and file is there, the rooms pass their own
check, and the head, the offsets and the records' sizes agree with src/station.h.

    python3 -m unittest discover -s tests/content            (from stuntfox/)

The real rooms are in: every look of stwords.LOOKS has its place in a room, and free ground reaches every place at all
times (these two waited for ST_COMPLETE=1 while the rooms were stand-ins).
"""
import os
from pathlib import Path
import subprocess
import tempfile
import re
import struct
import unittest
import zlib

import common
import station as P
import stgeo as G
import stpal
import stpeople
import stwords as W

SRC = os.path.join(common.ROOT, 'src')


def source(name):
    with open(os.path.join(SRC, name)) as f:
        return f.read()


def header_enums():
    """station.h's enums by name."""
    out = {}
    for body in re.findall(r'enum \{([^}]*)\}', source('station.h')):
        v = 0
        for item in body.split(','):
            item = item.strip()
            if not item:
                continue
            if '=' in item:
                item, val = (x.strip() for x in item.split('='))
                v = int(val, 0)
            out[item] = v
            v += 1
    return out


def header_defines():
    return {m.group(1): int(m.group(2), 0) for m in re.finditer(r'#define (ST_\w+) (0x[0-9a-fA-F]+|\d+)\b', source('station.h'))}


def header_sizes():
    """The records' sizes station.h asserts."""
    return {m.group(1): int(m.group(2)) for m in re.finditer(r'sizeof\((St\w+)\) == (\d+)', source('station.h'))}


def cond_known(c):
    c &= 0x7f
    return (c == 0 or 0x10 <= c < 0x10 + 12 or 0x20 <= c < 0x20 + 12 or 0x30 <= c < 0x30 + 12 or 0x50 <= c < 0x58 or
            0x58 <= c < 0x60 or c == 0x60)


class Blob(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rooms = G.build_rooms()
        cls.b = P.pack(rooms=cls.rooms)
        cls.h = P.parse(cls.b)

    # ---- the head and the layout ----
    def test_head(self):
        b, h = self.b, self.h
        self.assertEqual((h['magic'], h['ver'], h['nroom']), (P.MAGIC, P.VER, G.DECK + 1))
        self.assertEqual(b[:4], b'STN1')
        self.assertEqual(h['size'], len(b))
        self.assertEqual(len(b) % 4, 0)
        self.assertTrue(h['crc_ok'])
        self.assertEqual(h['crc'], zlib.crc32(b[P.HEAD:]) & 0xffffffff)
        self.assertEqual(h['off_room'], P.HEAD)
        self.assertLess(len(b), 0x100000, 'st_ok() takes no blob of a megabyte')
        tables = [('off_room', h['nroom'] * P.ROOM), ('off_node', h['nnode'] * P.NODE), ('off_ent', h['nent'] * P.ENT),
                  ('off_text', 4 * h['ntext']), ('off_fig', h['nfig'] * P.FIG), ('off_face', P.NFACE * P.FACE),
                  ('off_file', h['nfile'] * P.FILE), ('off_sky', P.SKY)]
        spans = []
        for name, size in tables:
            at = h[name]
            self.assertEqual(at % 4, 0, name)
            self.assertTrue(P.HEAD <= at and at + size <= len(b), '%s: %d + %d' % (name, at, size))
            spans.append((at, at + size, name))
        spans.sort()
        for (a0, a1, an), (b0, b1, bn) in zip(spans, spans[1:]):
            self.assertLessEqual(a1, b0, '%s runs into %s' % (an, bn))
        self.assertEqual(P.pack(rooms=self.rooms), b, 'the pack is the same every time')

    def test_layout_is_the_same_in_any_palette(self):
        """The build packs in the colours of the player's ROM: only colour bytes may differ from the stand-in's pack."""
        other = [(31 - r, g, 31 - b) for (r, g, b) in stpal.standin()]
        b2 = P.pack(other, rooms=self.rooms)
        h2 = P.parse(b2)
        self.assertEqual(len(b2), len(self.b))
        for k in ('nroom', 'nnode', 'nent', 'ntext', 'nfig', 'nfile', 'look0', 'off_node', 'off_ent', 'off_text', 'off_fig',
                  'off_face', 'off_file', 'off_sky'):
            self.assertEqual(h2[k], self.h[k], k)
        self.assertEqual(h2['texts'], self.h['texts'])
        self.assertTrue(h2['crc_ok'])

    def test_agrees_with_station_h(self):
        en, df, sz = header_enums(), header_defines(), header_sizes()
        self.assertEqual((df['ST_MAGIC'], df['ST_VER']), (P.MAGIC, P.VER))
        self.assertEqual(df['ST_MAX_PARTS'], G.MAX_PARTS)
        self.assertEqual((df['ST_FACE_TALK'], df['ST_FACE_FILE']), (P.FACE_TALK, P.FACE_FILE))
        self.assertEqual(sz, dict(StHead=P.HEAD, StRoom=P.ROOM, StMore=P.MORE, StView=8, StPart=P.PART, StCam=P.CAM, StUse=P.USE,
                                  StCrew=P.CREW, StWin=8, StNode=P.NODE, StEnt=P.ENT, StFig=P.FIG, StFace=P.FACE, StPage=8,
                                  StFile=P.FILE, StSky=P.SKY, StSkyFast=P.SKY_FAST))
        for name in ('HANGAR', 'HUB', 'OPS', 'WORKSHOP', 'NAV', 'LOUNGE', 'TROPHY', 'COMMS', 'QUARTERS', 'DECK'):
            self.assertEqual(en['R_' + name], getattr(G, name), name)
        self.assertEqual(en['R_N'], P.NROOM)
        for name in ('DOOR', 'TALK', 'TERM', 'PAD', 'LOOK'):
            self.assertEqual(en['U_' + name], getattr(G, 'U_' + name), name)
        for name in ('NONE', 'BRIEF', 'CONTRACT', 'TRAVEL', 'SHOP', 'PAINT', 'MAP', 'TROPHY', 'COMMS', 'MSGS', 'RECAP', 'LOG',
                     'QUICK', 'EVA', 'FILES'):
            self.assertEqual(en['T_' + name], getattr(G, 'T_' + name), name)
        self.assertEqual(en['T_N'], G.T_FILES + 1)
        self.assertEqual((en['E_REPEAT'], en['E_MSG'], en['E_LOG'], en['E_LOOK']), (P.E_REPEAT, P.E_MSG, P.E_LOG, P.E_LOOK))
        self.assertEqual((en['A_UNLOCK'], en['A_SET'], en['A_START'], en['A_OPEN']), (W.A_UNLOCK, W.A_SET, 3, W.A_OPEN))
        self.assertEqual((en['C_FOX'], en['C_VEX'], en['C_N']), (W.FOX, W.VEX, P.NFACE))
        self.assertEqual(en['P_STATS'], P.P_STATS)

    def test_agrees_with_what_the_engine_draws(self):
        """The rows and widths the packer breaks the texts to are the ones the panels draw."""
        st, art = source('station.c'), source('stationart.c')
        self.assertIn('wmax = stw.dcrew ? %d : %d' % (P.TALK_W, P.LOOK_W), st)
        self.assertIn('row < %d; row++' % P.TALK_ROWS, st[st.index('static void talk_panel(void)'):])
        self.assertEqual(P.TALK_ROWS, P.LOOK_ROWS)
        self.assertIn('p < b + %d' % P.PAGE_W, art)
        self.assertIn('row < %d; row++' % P.PAGE_ROWS, art)
        # the name's column and the rows' (6 pixels a letter) end inside the 240-pixel picture
        self.assertLessEqual(60 + 6 * P.TALK_W, 238)
        self.assertLessEqual(12 + 6 * P.LOOK_W, 238)
        self.assertLessEqual(6 + 6 * P.PAGE_W, 240)

    def test_the_space_walk_test_still_finds_a_room(self):
        """tests/emulator/eva.py reads a room's places by number: off_room at byte 16 of the head, rooms 48 bytes apart,
        the count at a room's byte 3, the places' offset at its byte 28, 16 bytes a place."""
        b = self.b
        off_room = struct.unpack_from('<I', b, 16)[0]
        self.assertEqual(off_room, self.h['off_room'])
        for k, r in self.rooms.items():
            rec = off_room + 48 * k
            self.assertEqual(b[rec + 3], len(r.uses), r.name)
            at = struct.unpack_from('<I', b, rec + 28)[0]
            got = [struct.unpack_from('<4h4BhH', b, at + 16 * i) for i in range(b[rec + 3])]
            for u, g in zip(r.uses, got):
                self.assertEqual((g[0], g[1], g[5]), (u[2], u[3], u[0]), r.name)
                if u[0] != G.U_LOOK:
                    self.assertEqual(g[6], u[1], r.name)

    # ---- the rooms ----
    def test_rooms(self):
        G.check(self.rooms)
        h = self.h
        self.assertEqual(self.b[h['off_room']:h['off_room'] + P.ROOM], bytes(P.ROOM), 'room 0 is the hangar: no record')
        maps = set()
        for k, r in self.rooms.items():
            p = h['rooms'][k]
            self.assertEqual((p['nparts'], p['nbox'], p['ncam'], p['nuse'], p['ncrew'], p['nwin']),
                             (len(r.mesh.parts), len(r.mesh.boxes), len(r.cams), len(r.uses), len(r.crew), len(r.windows)), r.name)
            self.assertLessEqual(p['nparts'], G.MAX_PARTS, r.name)
            self.assertEqual((p['hx'], p['hz'], p['zmin']), (r.hx, r.hz, r.zmin), r.name)
            self.assertEqual(h['texts'][p['title']], r.title)
            self.assertEqual([tuple(c.values()) for c in p['cams']], [tuple(c) for c in r.cams], r.name)
            self.assertEqual([tuple(bx) for bx in p['boxes']], [tuple(bx) for bx in r.mesh.boxes], r.name)
            self.assertEqual([(c['crew'], c['x'], c['z'], c['yaw'], c['cond']) for c in p['crew']], [tuple(c) for c in r.crew], r.name)
            self.assertEqual([tuple(w) for w in p['windows']], [tuple(w) for w in r.windows], r.name)
            self.assertEqual((p['skyx'], p['skyy']), tuple(r.sky), r.name)
            ship = r.ship or (0, 0, 0, 0, 0)
            self.assertEqual((p['shx'], p['shy'], p['shz'], p['shyaw'], p['shscale']),
                             (ship[0], ship[1], ship[2], ship[3] & 0xffff, ship[4]), r.name)
            self.assertEqual(len(p['pmap']), 256, r.name)
            maps.add(p['off_pmap'])
            self.assertEqual(p['ceilc'], p['pmap'][r.ceil_c[0] * 16 + r.ceil_c[1] * 4], r.name)
            self.assertEqual(p['floorc'], p['pmap'][r.floor_c[0] * 16 + r.floor_c[1] * 4], r.name)
            for m in range(16):                           # (no fog in a room: a slot's four fog steps are one colour)
                for lv in range(4):
                    self.assertEqual(len(set(p['pmap'][m * 16 + lv * 4:m * 16 + lv * 4 + 4])), 1, r.name)
            for u, g in zip(r.uses, p['uses']):
                self.assertEqual((g['kind'], g['x'], g['z'], g['sx'], g['sz'], g['r4'], g['ly'], g['flags']),
                                 (u[0], u[2], u[3], u[5], u[6], u[4] // 4, u[8], u[9]), r.name)
                self.assertEqual(h['texts'][g['label']], u[7], r.name)
            for c in p['crew']:
                self.assertTrue(cond_known(c['cond']), '%s: cond %02x' % (r.name, c['cond']))
            self.check_parts(p['parts'], r.name)
            for (x0, y0, x1, y1) in p['windows']:
                self.assertTrue(-r.hx <= x0 < x1 <= r.hx and 0 <= y0 < y1, r.name)
        self.assertEqual(len(maps), len(set(r.scheme for r in self.rooms.values())), 'one colour map a scheme')

    def check_parts(self, parts, where):
        for k, p in enumerate(parts):
            self.assertTrue(0 < p['nv'] <= G.MAX_V and p['nf'] > 0, '%s part %d' % (where, k))
            self.assertEqual(len(set(tuple(v) for v in p['v'])), p['nv'], '%s part %d: a point twice' % (where, k))
            self.assertEqual({i for f in p['f'] for i in f[3:3 + f[0]]}, set(range(p['nv'])), '%s part %d: a point no face has' % (where, k))
            for f, n in zip(p['f'], p['n']):
                self.assertTrue(3 <= f[0] <= 6 and f[1] < 16, '%s part %d: face %r' % (where, k, f))
                self.assertTrue(all(i < p['nv'] for i in f[3:3 + f[0]]), '%s part %d: face %r' % (where, k, f))
                length = sum(c * c for c in n) ** 0.5
                self.assertTrue(abs(length - 16384) < 400, '%s part %d: a normal of length %d' % (where, k, length))

    def test_points_are_shared(self):
        """A part's points go in once each (model_draw transforms a point once for all the faces that have it), in the order
        they came, and a point no face has is left out; the faces keep their order and their corners'."""
        vs = [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 0, 0), (10, 10, 0), (5, 5, 5), (0, 10, 0)]
        up = (0.0, 0.0, 1.0)
        fs = [(3, 1, 0, [0, 1, 2], up), (4, 2, 1, [3, 4, 6, 3], up), (3, 1, 0, [6, 4, 0], up)]
        pts, got = P.share_points(vs, fs)
        self.assertEqual(pts, [(0, 0, 0), (10, 0, 0), (10, 10, 0), (0, 10, 0)])
        self.assertEqual(got, [(3, 1, 0, [0, 1, 2], up), (4, 2, 1, [0, 2, 3, 0], up), (3, 1, 0, [3, 2, 0], up)])
        self.assertEqual(P.share_points(pts, got), (pts, got), 'a part with nothing to share is packed as it was')

    def test_everybody_is_somewhere(self):
        """Whatever the story's state: each crew member's places have conditions of which one holds (one place always, or
        a pair that are each other's opposite)."""
        for who in range(W.ROOK, W.SABLE + 1):
            conds = [c[4] for r in self.rooms.values() for c in r.crew if c[0] == who]
            self.assertTrue(conds, W.NAMES[who])
            self.assertTrue(0 in conds or any(c ^ 0x80 in conds for c in conds),
                            '%s: places %s' % (W.NAMES[who], ['%02x' % c for c in conds]))

    # ---- the words ----
    def chain(self, first):
        h, out, seen = self.h, [], set()
        k = first
        while k:
            self.assertNotIn(k, seen, 'a chain of nodes that never ends')
            self.assertLess(k, h['nnode'])
            seen.add(k)
            out.append(h['nodes'][k])
            k = h['nodes'][k]['next']
        return out

    def test_entries(self):
        h = self.h
        ents = h['ents']
        order = {0: 0, P.E_REPEAT: 1, P.E_MSG: 2, P.E_LOG: 3, P.E_LOOK: 4}
        self.assertTrue(all(e['flags'] in order for e in ents))
        ranks = [order[e['flags']] for e in ents]
        self.assertEqual(ranks, sorted(ranks), 'story talks, chatter, messages, the log, looks: in that order')
        self.assertEqual(h['look0'], ranks.index(4))
        self.assertEqual(len(ents) - h['look0'], len(W.LOOKS))
        story = [e for e in ents if not e['flags']]
        self.assertEqual([(e['id'], e['crew'], e['cond']) for e in story], [(t[0], t[1], t[2]) for t in W.TALK],
                         "the story talks, numbered and ordered as stwords.TALK has them")
        ids = [e['id'] for e in ents]
        self.assertEqual(len(ids), len(set(ids)), 'an id twice')
        for e in story:
            self.assertTrue(1 <= e['id'] <= 51 or 64 <= e['id'] <= 127, 'talk %d: the saves keep 1..63 and 64..127, and 52..63 '
                            'are spent' % e['id'])
        for e in ents:
            if e['flags']:
                self.assertGreaterEqual(e['id'], P.FIRST_FREE_ID)
            self.assertTrue(cond_known(e['cond']), 'entry %d: cond %02x' % (e['id'], e['cond']))
            self.assertTrue((e['crew'] == 0) == (e['flags'] == P.E_LOOK) and e['crew'] <= W.SABLE, 'entry %d' % e['id'])
            self.assertTrue(0 < e['node'] < h['nnode'])
        for who in range(W.ROOK, W.SABLE + 1):            # (pick_entry: when all is heard they chatter, so there must be some)
            self.assertTrue(any(e['crew'] == who and e['flags'] == P.E_REPEAT and e['cond'] == 0 for e in ents),
                            '%s has nothing to say once the story is told' % W.NAMES[who])

    def test_every_text_fits_its_place(self):
        h = self.h
        used = set()
        for e in h['ents']:
            look, page = e['flags'] == P.E_LOOK, e['flags'] in (P.E_MSG, P.E_LOG)
            width, rows = (P.LOOK_W, P.LOOK_ROWS) if look else (P.MSG_W, P.MSG_ROWS) if page else (P.TALK_W, P.TALK_ROWS)
            nodes = self.chain(e['node'])
            self.assertTrue(nodes)
            if page:
                self.assertEqual(len(nodes), 1, 'a message is one page')
            for n in nodes:
                t = h['texts'][n['text']]
                used.add(n['text'])
                self.assertTrue(t, 'entry %d: an empty page' % e['id'])
                P.check_text(t, 'entry %d' % e['id'], width, rows)
                self.assertEqual(n['speaker'], e['crew'])
                self.assertLess(n['flags'] & 3, 3, 'entry %d: a mood' % e['id'])
            for n in nodes[:-1]:
                self.assertEqual(n['act'], 0, "entry %d: a line's act rides on its last node" % e['id'])
        for r in h['rooms'][1:]:
            P.check_text(h['texts'][r['title']], 'a title', 20)
            for u in r['uses']:
                P.check_text(h['texts'][u['label']], 'a label', 14)
        for f in h['files']:
            for k, w in (('name', 12), ('role', 26), ('kind', 14), ('home', 16), ('sealed', P.PAGE_W)):
                P.check_text(h['texts'][f[k]], 'a file: ' + k, w)
            for p in f['pages']:
                P.check_text(h['texts'][p['title']], 'a page: title', 24)
                P.check_text(h['texts'][p['lock']], 'a page: lock', P.PAGE_W)
                P.check_text(h['texts'][p['text']], 'a page', P.PAGE_W, P.PAGE_ROWS)
        self.assertEqual(h['texts'][0], '')
        for t in h['texts']:
            self.assertTrue(set(t) <= P.FONT_OK | {'\n'}, t)
            self.assertFalse(P.BANNED.search(t.replace('\n', ' ').replace('KILLING ZONE', 'THE ZONE')), t)

    def test_acts(self):
        h = self.h
        opens = set()
        for n in h['nodes'][1:]:
            op, arg = n['act'] & 7, n['act'] >> 3
            self.assertIn(op, (0, W.A_UNLOCK, W.A_SET, 3, W.A_OPEN))
            if op == W.A_OPEN:
                self.assertTrue(G.T_NONE < arg <= G.T_FILES, 'a terminal %d' % arg)
                opens.add(arg)
            elif op in (W.A_SET, W.A_UNLOCK):
                self.assertLess(arg, 8)
            elif not op:
                self.assertEqual(arg, 0)
        self.assertIn(G.T_FILES, opens, 'a talk opens the crew files')

    def test_wrap_and_paginate(self):
        self.assertEqual(P.wrap('A BB CCC DDDD', 6), ['A BB', 'CCC', 'DDDD'])
        with self.assertRaises(AssertionError):
            P.wrap('ABCDEFG', 6)
        text = 'ONE TWO THREE. FOUR FIVE SIX SEVEN. EIGHT NINE TEN ELEVEN TWELVE THIRTEEN.'
        pages = P.paginate(text, 12, 2)
        self.assertEqual(' '.join(' '.join(p) for p in pages), text, 'no word lost, none broken')
        self.assertTrue(all(len(p) <= 2 and all(len(l) <= 12 for l in p) for p in pages))
        self.assertEqual(pages[0], ['ONE TWO', 'THREE.'], 'a page ends with its sentence when the next would not fit')
        for (num, crew, cond, lines) in W.TALK:
            for ln in lines:
                t = ln[0] if isinstance(ln, tuple) else ln
                ps = P.paginate(t, P.TALK_W, P.TALK_ROWS)
                self.assertEqual(' '.join(' '.join(p) for p in ps), ' '.join(t.split()), 'talk %d' % num)

    def test_check_text_refuses(self):
        P.check_text('WELCOME TO THE KILLING ZONE', 'a name', 38)
        for bad, width, rows in (('lower case', 38, 1), ('THE POLICE', 38, 1), ('TOO LONG FOR THIS', 8, 1), ('A\nB', 8, 1),
                                 ('CURLY {', 38, 1)):
            with self.assertRaises(AssertionError, msg=bad):
                P.check_text(bad, 'a test', width, rows)

    # ---- the things to look at ----
    def test_looks(self):
        h = self.h
        keys = list(W.LOOKS)
        placed = []
        for k, r in self.rooms.items():
            for u, g in zip(r.uses, h['rooms'][k]['uses']):
                if u[0] != G.U_LOOK:
                    continue
                self.assertEqual(g['kind'], G.U_LOOK)
                self.assertEqual(keys[g['arg']], u[1], '%s: the look %s' % (r.name, u[1]))
                e = h['ents'][h['look0'] + g['arg']]
                self.assertEqual((e['flags'], e['crew']), (P.E_LOOK, 0))
                self.assertEqual(h['texts'][g['label']], W.LOOKS[u[1]][0])
                self.assertGreater(g['r4'], 0)
                placed.append(u[1])
        self.assertEqual(len(placed), len(set(placed)), 'a thing to look at stands in two places')
        for k, key in enumerate(keys):                    # (every look is in the blob, placed or not)
            e = h['ents'][h['look0'] + k]
            said = ' '.join(h['texts'][n['text']].replace('\n', ' ') for n in self.chain(e['node']))
            self.assertEqual(said, ' '.join(' '.join(W.LOOKS[key][1]).split()), key)

    def test_every_look_has_its_place(self):
        G.check(self.rooms, complete=True)

    # ---- the names over things and people ----
    def test_marks_and_names_hang_under_the_rooms_name(self):
        """stationdraw.c's tag() draws a name four rows up and four down from its point, and none over row 12. The room's
        name and the credits take rows 4 to 14: a mark or a name must not come up into them (one did not show at all)."""
        figs = stpeople.figures()
        rooms = self.rooms.values() if isinstance(self.rooms, dict) else self.rooms
        for r in rooms:
            for u in r.uses:
                kind, x, z, label, ly = u[0], u[2], u[3], u[7], u[8]
                if (kind == G.U_LOOK and ly <= 0) or (kind != G.U_LOOK and ly < 300):
                    continue
                cam = G.cam_at(r.cams[G.node_for(r, x, -300)], (x, -300))
                y = G.screen(G.project((x, ly, z), cam))[1]
                self.assertGreaterEqual(y, 19, '%s: %s at height %d is drawn at row %d' % (r.name, label, ly, y))
            for (who, x, z, yaw, cond) in r.crew:
                cam = G.cam_at(r.cams[G.node_for(r, x, -300)], (x, -300))
                top = G.screen(G.project((x, G.name_height(figs[who]) - G.NAME_UP, z), cam))[1]
                y = G.screen(G.project((x, G.name_height(figs[who]), z), cam))[1]
                self.assertGreaterEqual(y, 19, '%s: %s' % (r.name, W.NAMES[who]))
                self.assertGreaterEqual(top - y, 6, '%s: the name of %s stands on its own head' % (r.name, W.NAMES[who]))
        dr = source('stationdraw.c')
        self.assertRegex(dr, r'#define NAME_UP %d\b' % G.NAME_UP)
        self.assertIn('return (f->radius * (f->scale * PSCALE >> 8) >> 8) + NAME_UP;', dr)
        self.assertRegex(dr, r'#define PSCALE %d\b' % G.PSCALE)

    # ---- walking up to things ----
    def test_the_walkers_rules_are_station_c(self):
        """The packer's copy of where the walker can stand and what is then in reach (the tests walk by it)."""
        st = source('station.c')
        for name in ('BODY', 'CREWR', 'TALKR'):
            self.assertRegex(st, r'#define %s %d\b' % (name, getattr(P, name)))
        free_at = st[st.index('static int free_at('):st.index('static int cam_in(')]
        self.assertIn('x < -rm->hx + %d || x > rm->hx - %d || z < rm->zmin || z > rm->hz - %d || in_box(rm, x, z, BODY)'
                      % (P.WALL, P.WALL, P.WALL), free_at)
        self.assertIn('d >= CREWR * CREWR || !cond_ok(c[i].cond)', free_at)
        near = st[st.index('static int reach_scan('):st.index('static int near_scan(')]
        order = [near.index('dx * dx + dz * dz < TALKR * TALKR && cond_ok(c[i].cond)'),
                 near.index('u[i].kind == U_TERM && iabs(stw.x - u[i].x) < u[i].r4 * 4 && iabs(stw.z - u[i].z) < u[i].r4 * 4'),
                 near.index('u[i].kind == U_LOOK && dx * dx + dz * dz < r * r')]
        self.assertEqual(order, sorted(order), 'the crew first, then the consoles, then the looks')
        # what is offered follows what is in reach, but not at once (a bar that came and went with every step was a flash),
        # and A only ever does what the bar says while that is in reach
        offer = st[st.index('static int near_scan('):st.index('static void door_scan(')]
        self.assertIn('else if (++stw.idle >= (r ? PROMPT_IN : PROMPT_OUT))', offer)
        self.assertRegex(st, r'if \(near_scan\(\) != stw\.near\)\s+hit &= ~KEY_A;')
        ticks = {k: int(re.search(r'#define %s (\d+)' % k, st).group(1)) for k in ('PROMPT_IN', 'PROMPT_OUT')}
        self.assertGreaterEqual(ticks['PROMPT_IN'], 6)
        self.assertGreaterEqual(ticks['PROMPT_IN'] + ticks['PROMPT_OUT'], 20, 'the bar comes and goes three times a second at most')
        # the copy itself, on a room of one box, one crew member, a console and a look
        room = dict(hx=1000, hz=800, zmin=-600, boxes=[(-100, 300, 100, 500)], nparts=1,
                    crew=[dict(x=500, z=0, crew=1, cond=0)],
                    uses=[dict(kind=G.U_TERM, x=-500, z=600, r4=50), dict(kind=G.U_LOOK, x=500, z=200, r4=75),
                          dict(kind=G.U_DOOR, x=0, z=-500, r4=30)])
        self.assertTrue(P.ground(room, 1, 0, 0))
        self.assertFalse(P.ground(room, 1, 861, 0))                  # (the wall)
        self.assertTrue(P.ground(room, 1, 860, 0))
        self.assertFalse(P.ground(room, 1, 0, 661))
        self.assertFalse(P.ground(room, 1, 0, -601))
        self.assertFalse(P.ground(room, 1, 229, 171))                # (the box and the walker's body)
        self.assertTrue(P.ground(room, 1, 230, 171))
        self.assertFalse(P.ground(room, 1, 500, 199))                # (the crew member, while he is there)
        self.assertTrue(P.ground(room, 0, 500, 199))
        self.assertEqual(P.reach(room, 1, 500, 300), G.U_TALK << 5 | 1)      # (he is spoken to before the look is looked at)
        self.assertEqual(P.reach(room, 0, 500, 300), G.U_LOOK << 5 | 2)
        self.assertEqual(P.reach(room, 1, 500, 400), G.U_LOOK << 5 | 2)
        self.assertEqual(P.reach(room, 1, -301, 401), G.U_TERM << 5 | 1)
        self.assertEqual(P.reach(room, 1, -300, 401), 0)
        self.assertTrue(P.on_mat(room, 119, -500) and not P.on_mat(room, 120, -500) and P.on_mat(room, 120, -500, pad=30))
        spot = P.standpoint(room, 1, 500, 200, 300, G.U_LOOK << 5 | 2)
        self.assertTrue(spot and P.ground(room, 1, *spot) and P.reach(room, 1, *spot) == G.U_LOOK << 5 | 2)
        self.assertIsNone(P.standpoint(room, 1, 0, 400, 80, G.U_LOOK << 5 | 2))

    def test_free_ground_reaches_the_crew_and_the_consoles(self):
        """Nobody stands and no console hangs where the walker cannot get to (a thing to look at may, until the real
        rooms are in: the build's log names it)."""
        h = self.h
        never, at_times = P.unreached(h)
        looks = set('%s: %s' % (h['texts'][r['title']], h['texts'][u['label']]) for r in h['rooms'] for u in r['uses']
                    if u['kind'] == G.U_LOOK)
        self.assertEqual([n for n in never + at_times if n not in looks], [])
        for n in never:
            self.assertIn('NO FREE GROUND REACHES ' + n, P.report(self.b))

    def test_free_ground_reaches_everything(self):
        self.assertEqual(P.unreached(self.h), ([], []))

    # ---- the people, their faces, their files ----
    def test_the_pieces_pass_their_own_gates(self):
        """stgeo.check (in test_rooms), and the figures' and the portraits' own checks: what the packer takes is what
        their owners promise (the groundwork's stand-ins have no check of their own: then only the packer's)."""
        import stfaces
        import stpeople
        for module in (stfaces, stpeople):
            if hasattr(module, 'check'):
                module.check()
        ports = stfaces.portraits()
        for who in range(W.ROOK, W.VEX + 1):              # (what the packer reads of them, whoever drew them)
            p = ports[who]
            for rows in list(p.get('talk') or []) + [p['file']]:
                self.assertTrue(all(len(px) == 3 and all(0 <= int(v) <= 255 for v in px) for r in rows for px in r), W.NAMES[who])

    def test_figures(self):
        h = self.h
        self.assertEqual(h['nfig'], W.FOX + 1)
        self.assertEqual(self.b[h['off_fig']:h['off_fig'] + P.FIG], bytes(P.FIG), 'figure 0 is nobody')
        for who in range(W.ROOK, W.FOX + 1):
            f = h['figs'][who]
            name = W.NAMES[who]
            self.assertEqual(f['npose'], 3 if who == W.FOX else 1, name)
            self.assertGreater(f['scale'], 0, name)
            self.assertEqual(bool(f['nattack']), who == W.FOX, name)
            self.assertTrue(f['off_pmap'] and f['off_pmap'] + 256 <= len(self.b), name)
            self.assertEqual(len(f['room']), f['npose'], '%s: a room version of each pose' % name)
            for key, most, pset in (('pose', P.MAX_POSE_FACES, f['poses']), ('room pose', P.ROOM_POSE_FACES, f['room'])):
                for k, pose in enumerate(pset):
                    where = '%s %s %d' % (name, key, k)
                    self.assertTrue(0 < len(pose) <= P.MAX_POSE_PARTS, where)
                    self.assertLessEqual(sum(p['nf'] for p in pose), most, where)
                    self.check_parts(pose, where)
                    for p in pose:
                        for (x, y, z) in p['v']:
                            self.assertLessEqual(x * x + y * y + z * z, f['radius'] ** 2, '%s: outside its radius' % where)
                    self.assertGreaterEqual(min(y for p in pose for (x, y, z) in p['v']), -8, '%s: under the floor' % where)
            for k in range(f['npose']):                   # (a room version is the same pose made lighter, never the whole one again)
                whole, light = f['poses'][k], f['room'][k]
                self.assertLess(sum(p['nf'] for p in light), sum(p['nf'] for p in whole), '%s pose %d' % (name, k))
                self.assertLess(sum(p['nv'] for p in light), sum(p['nv'] for p in whole), '%s pose %d' % (name, k))
                tall = [max(y for p in ps for (x, y, z) in p['v']) for ps in (light, whole)]
                self.assertLessEqual(abs(tall[0] - tall[1]), 4, '%s pose %d: the room version as tall as the whole figure %r' % (name, k, tall))
        action = h['figs'][W.FOX]['attack']
        self.assertTrue(0 < len(action) <= P.MAX_POSE_PARTS)
        self.assertLessEqual(sum(p['nf'] for p in action), P.ROOM_POSE_FACES)
        self.assertLessEqual(sum(p['nv'] for p in action), 100)
        self.check_parts(action, 'FOX city action')
        self.assertGreater(max(z for p in action for x,y,z in p['v']), 80)
        self.assertEqual(min(y for p in action for x,y,z in p['v']), 0)
        for p in action:
            for x,y,z in p['v']:
                self.assertLessEqual(x*x+y*y+z*z, h['figs'][W.FOX]['radius']**2)
        self.assertEqual({r for r in range(len(h['figs'])) if h['figs'][r]['npose']}, set(range(W.ROOK, W.FOX + 1)))
        for r in self.rooms.values():                     # (whoever stands in a room has a figure)
            for c in r.crew:
                self.assertTrue(h['figs'][c[0]]['npose'], '%s in the %s' % (W.NAMES[c[0]], r.name))

    def test_portraits(self):
        h = self.h
        self.assertEqual(len(h['faces']), W.VEX + 1)
        self.assertEqual(tuple(h['faces'][0].values()), (0, 0, 0, 0))
        seen = []
        for who in range(W.ROOK, W.VEX + 1):
            f = h['faces'][who]
            name = W.NAMES[who]
            self.assertTrue(f['file'], "%s's file portrait" % name)
            self.assertLessEqual(f['file'] + P.FACE_FILE ** 2, len(self.b))
            seen.append((f['file'], f['file'] + P.FACE_FILE ** 2))
            for mood in ('calm', 'glad', 'grave'):
                if who <= W.SABLE:
                    self.assertTrue(f[mood], '%s: the %s portrait' % (name, mood))
                if f[mood]:
                    self.assertEqual(f[mood] % 4, 0)
                    self.assertLessEqual(f[mood] + P.FACE_TALK ** 2, len(self.b))
                    seen.append((f[mood], f[mood] + P.FACE_TALK ** 2))
            self.assertEqual(f['file'] % 4, 0)
        seen.sort()
        for (a0, a1), (b0, b1) in zip(seen, seen[1:]):
            self.assertLessEqual(a1, b0, 'two portraits share bytes')
        for e in h['ents']:                               # (whoever speaks has a face for every mood their lines ask for)
            for n in self.chain(e['node']):
                if e['crew']:
                    self.assertTrue(h['faces'][e['crew']][('calm', 'glad', 'grave')[n['flags'] & 3]], 'entry %d' % e['id'])

    def test_files(self):
        h = self.h
        self.assertEqual(h['nfile'], len(W.FILES))
        self.assertLessEqual(h['nfile'], 16, 'the debug mailbox opens a file by four bits')
        whos = [f['who'] for f in h['files']]
        self.assertEqual(sorted(whos), list(range(W.ROOK, W.VEX + 1)), 'a file each, the pilot and the pirate captain too')
        stats = 0
        for f, w in zip(h['files'], W.FILES):
            self.assertEqual((f['who'], f['cond']), (w['who'], w['cond']))
            self.assertEqual([h['texts'][f[k]] for k in ('name', 'role', 'kind', 'home', 'sealed')],
                             [w[k] for k in ('name', 'role', 'kind', 'home', 'sealed')])
            self.assertTrue(cond_known(f['cond']))
            self.assertTrue(h['faces'][f['who']]['file'], w['name'])
            if f['cond']:
                self.assertTrue(h['texts'][f['sealed']], '%s: a sealed file says why' % w['name'])
            for p, (title, cond, text, lock) in zip(f['pages'], w['pages']):
                self.assertEqual((h['texts'][p['title']], p['cond'], h['texts'][p['lock']]), (title, cond, lock))
                self.assertTrue(cond_known(p['cond']))
                if p['cond']:
                    self.assertTrue(lock, '%s, %s: a locked page says when it opens' % (w['name'], title))
                if text == 'STATS':
                    self.assertEqual((p['flags'], h['texts'][p['text']], f['who']), (P.P_STATS, '', W.FOX))
                    stats += 1
                else:
                    self.assertEqual(p['flags'], 0)
                    self.assertEqual(h['texts'][p['text']].replace('\n', ' '), ' '.join(text.split()))
        self.assertEqual(stats, 1, "the pilot's own record is one page")

    # ---- the sky ----
    def test_raw_sky_rows_match_every_original_run(self):
        s = self.h['sky']
        slots = [bytearray([s['base']]) * s['w'] for _ in range(s['h'])]
        for y in range(s['h']):
            for x, ln in s['runs'][s['starts'][y]:s['starts'][y+1]]:
                slots[y][x:x+(ln & 0xfff)] = bytes([ln >> 12]) * (ln & 0xfff)
        for rid, f in enumerate(s['fast']):
            if not f['w']:
                continue
            self.assertIn(rid, P.FAST_WINDOWS)
            self.assertEqual((f['ox'], f['oy']), self.rooms[rid].sky)
            self.assertEqual((f['x'] | f['w'] | f['off_ids'] | f['off_pixels']) & 3, 0)
            self.assertLessEqual(f['x'] + f['w'], 240)
            self.assertLessEqual(f['y'] + f['h'], 160)
            for m, tab in enumerate(s['tabs']):
                for j in range(f['h']):
                    sy = f['y'] + j + f['oy']
                    expected = bytes(tab[slots[sy][sx] if 0 <= sy < s['h'] and 0 <= sx < s['w'] else s['base']]
                                     for sx in range(f['x']+f['ox'], f['x']+f['ox']+f['w']))
                    idx = struct.unpack_from('<H', self.b, f['off_ids'] + 2 * (m*f['h'] + j))[0]
                    at = f['off_pixels'] + idx*f['w']
                    self.assertEqual(self.b[at:at+f['w']], expected, (rid, m, j))

    def test_production_sky_copy_and_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            blob = tmp / 'station.bin'
            blob.write_bytes(self.b)
            asm = tmp / 'blob.S'
            asm.write_text('.section .rodata\n.balign 4\n.global st_blob\nst_blob:\n.incbin "' + str(blob) + '"\n.section .note.GNU-stack,"",@progbits\n')
            binary = tmp / 'sky'
            subprocess.run([os.environ.get('HOSTCC', 'cc'), '-std=c99', '-O2', '-ffunction-sections', '-fdata-sections',
                            '-I', SRC, str(Path(__file__).with_name('station_sky_runtime.c')),
                            os.path.join(SRC, 'stationart.c'), str(asm), '-Wl,--gc-sections', '-o', str(binary)], check=True)
            subprocess.run([str(binary)], check=True, timeout=30)

    def test_sky(self):
        s = self.h['sky']
        self.assertEqual(len(s['starts']), s['h'] + 1)
        self.assertEqual(s['starts'][0], 0)
        self.assertEqual(s['starts'], sorted(s['starts']))
        self.assertEqual(s['ntab'], 12, 'a table for each of the eleven cities and one for anywhere else')
        self.assertLess(s['base'], 16)
        for y in range(s['h']):
            end = 0
            for (x0, ln) in s['runs'][s['starts'][y]:s['starts'][y + 1]]:
                n = ln & 0xfff
                self.assertTrue(end <= x0 and n > 0 and x0 + n <= s['w'], 'sky row %d' % y)
                end = x0 + n
        for r in self.h['rooms'][1:]:                     # (a window shows a part of the picture where there is sky)
            if r['nwin']:
                self.assertTrue(-240 < r['skyx'] < s['w'] and -160 < r['skyy'] < s['h'],
                                'a room shows the sky from (%d, %d)' % (r['skyx'], r['skyy']))


if __name__ == '__main__':
    unittest.main()
