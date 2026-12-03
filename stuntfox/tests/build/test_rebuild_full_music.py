"""ROM-free tests: dummy segments, never owner data or real audio."""
import hashlib
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'tools'))
import rebuild_full_music as B


def fixture():
    r = B.R
    d = bytearray(B.SIZE)
    def tab(addr, magic, records):
        struct.pack_into('<II',d,addr-B.GBA,magic,len(records))
        for i, rec in enumerate(records):
            struct.pack_into('<'+'I'*len(rec),d,addr-B.GBA+8+i*len(rec)*4,*rec)
    start = (r.EDIT_TAB - 136*len(B.E.EDITS)) & ~15
    edits = [(start+136*i,1,i) for i in range(len(B.E.EDITS))]
    titles = [(r.TITLE_BASE+r.TITLE_HEAD+256*i,1,0,0) for i in range(len(r.TITLES))]
    songs = [(r.BASE+r.HEAD+136*i,1,n) for i,(n,_) in enumerate(r.SONGS)]
    for records,bits in ((edits,2),(titles,4),(songs,2)):
        for addr,*_ in records:
            d[addr-B.GBA]=bits
            d[addr-B.GBA+1]=123
    tab(r.EDIT_TAB,r.EDIT_MAGIC,edits)
    tab(r.TITLE_BASE,r.TITLE_MAGIC,titles)
    tab(r.BASE,r.MAGIC,songs)
    base = bytearray(0x1000000)
    base[1234]=77
    d[1234]=55
    for a in B.M.RADIO:
        struct.pack_into('<H',base,a-B.GBA,0x2006)
    return base,d


class RebuildAudioTests(unittest.TestCase):
    def test_reuses_only_audio_and_changes_radio_count(self):
        base,donor=fixture()
        original=bytes(base)
        final,streams=B.restore_audio(base,donor)
        self.assertEqual(len(final),B.SIZE)
        self.assertEqual(len(streams),16)
        self.assertEqual(bytes(base),original)
        self.assertEqual(final[1234],77)
        for lo,hi in streams:
            self.assertEqual(final[lo:hi],donor[lo:hi])
        for a in B.M.RADIO:
            self.assertEqual(struct.unpack_from('<H',final,a-B.GBA)[0],0x2011)
            struct.pack_into('<H',final,a-B.GBA,0x2006)
        self.assertEqual(final[:len(base)],base)

    def test_rejects_bad_segment_and_missing_song(self):
        base,donor=fixture()
        _,streams=B.audio_layout(donor)
        at=streams[0][0]
        donor[at]=3
        with self.assertRaises(ValueError):
            B.restore_audio(base,donor)
        donor[at]=2
        struct.pack_into('<I',donor,B.R.BASE-B.GBA+4,2)
        with self.assertRaises(ValueError):
            B.restore_audio(base,donor)

    def test_refuses_overlap_and_wrong_radio_patch(self):
        base,donor=fixture()
        regions,_=B.audio_layout(donor)
        base.extend(bytes(regions[0][0]+1-len(base)))
        base[-1]=42
        with self.assertRaises(ValueError):
            B.restore_audio(base,donor)
        base[-1]=0
        struct.pack_into('<H',base,B.M.RADIO[0]-B.GBA,0x2004)
        with self.assertRaises(ValueError):
            B.restore_audio(base,donor)

    def test_owner_hash_preflight(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'dummy'
            path.write_bytes(b'input')
            sha=hashlib.sha256(b'input').hexdigest()
            self.assertEqual(B.verified_file(path,5,sha),b'input')
            for size,digest in ((6,sha),(5,'0'*64)):
                with self.assertRaises(ValueError):
                    B.verified_file(path,size,digest)

    def test_donor_zip_requires_exact_cartridge(self):
        payload = b'test cartridge'
        digest = hashlib.sha256(payload).hexdigest()
        def archive(records):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as z:
                for name, body in records:
                    z.writestr(name, body)
            return buf.getvalue()
        data = archive([('release/game.gba', payload), ('README.md', b'notes')])
        self.assertEqual(B.donor_from_archive(data, len(payload), digest), payload)
        with self.assertRaises(ValueError):
            B.donor_from_archive(data, len(payload), '0'*64)
        with self.assertRaises(ValueError):
            B.donor_from_archive(archive([('game.gba', payload), ('copy.gba', payload)]),
                                 len(payload), digest)

    def test_known_donor_can_be_read_from_either_package_or_cartridge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packages = {}
            donors = []
            for i in range(2):
                cart = root / f'game-{i}.gba'
                cart.write_bytes(bytes([i]) * 12)
                archive = root / f'game-{i}.zip'
                with zipfile.ZipFile(archive, 'w') as z:
                    z.write(cart, 'game.gba')
                data = archive.read_bytes()
                key = (len(data), hashlib.sha256(data).hexdigest())
                packages[key] = hashlib.sha256(cart.read_bytes()).hexdigest()
                donors.append((cart, archive, key))
            with patch.object(B, 'SIZE', 12), patch.object(B, 'DONOR_PACKAGES', packages):
                for cart, archive, key in donors:
                    self.assertEqual(B.read_donor(archive), B.read_donor(cart))
                packages[key] = packages[donors[0][2]]
                with self.assertRaisesRegex(ValueError, 'wrong SHA-256'):
                    B.read_donor(archive)
                cart.write_bytes(b'x' * 12)
                with self.assertRaisesRegex(ValueError, 'Unknown donor cartridge'):
                    B.read_donor(cart)

    def test_amiga_zip_extracts_only_classifier_inputs(self):
        def archive(roots):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as z:
                for root in roots:
                    for name in B.AMIGA_FILES:
                        z.writestr(root + name, name.encode())
                z.writestr('../outside.txt', b'never write')
                z.writestr('unrelated/audio.bin', b'never extract')
            return buf.getvalue()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            target = B.extract_amiga_maps(archive(['nested/Payback/']), base/'maps-input')
            for name in B.AMIGA_FILES:
                self.assertEqual((target/name).read_bytes(), name.encode())
            self.assertEqual({p.relative_to(target).as_posix() for p in target.rglob('*') if p.is_file()},
                             set(B.AMIGA_FILES))
            self.assertFalse((base/'outside.txt').exists())
            with self.assertRaises(ValueError):
                B.extract_amiga_maps(archive(['copy1/', 'copy2/']), base/'ambiguous')
            self.assertFalse((base/'ambiguous').exists())
