#!/usr/bin/env python3
"""Private full-music GBA rebuild from the owner ROM, maps, and verified 3774a1f.

No audio encoding, network access, or private inputs in the repository.
Only the three encoded audio regions are copied from the verified donor.
The executable, game content, world data, and cartridge hooks are newly built.
"""
import argparse
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import mkradio as R
import mkmusic as M
import radedits as E

GBA = 0x08000000
SIZE = 0x2000000
ORIGINAL_SHA256 = 'c2705bbcc193dc872ac481ea9c98c8f96ebee0dbcbbe44322226f0eff60665f1'
DONOR_SHA256 = '66aff403de0d31a8a64294a8146a81b29bf76e480fe5cf7d5870620730e9c4be'
STUNTFOX = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verified_file(path, length, expected):
    data = Path(path).read_bytes()
    require(len(data) == length and hashlib.sha256(data).hexdigest() == expected,
            'Unexpected size or SHA-256: ' + str(path))
    return data


def entries(data, table, magic, count, fields, header_size):
    at = table - GBA
    require(struct.unpack_from('<II', data, at) == (magic, count),
            'Invalid or incomplete audio table at %08x' % table)
    size = fields * 4
    require(8 + count * size <= header_size, 'Audio table overflow')
    require(not any(data[at+8+count*size:at+header_size]), 'Nonzero audio table padding')
    return [struct.unpack_from('<' + 'I'*fields, data, at+8+i*size) for i in range(count)]


def spans(data, records, start, end):
    """Bound every 2/4-bit segment before advancing, require ordered streams."""
    require(GBA <= start < end <= GBA + len(data), 'Audio extent outside cartridge')
    at = start
    results = []
    for addr, count, *extra in records:
        require(addr == at and 0 < count <= (end-at)//R.seg_bytes(2),
                'Non-contiguous or invalid audio stream')
        for _ in range(count):
            require(at < end, 'Audio segment crosses its region')
            bits = data[at-GBA]
            require(bits in (2, 4), 'Invalid audio segment mode')
            at += R.seg_bytes(bits)
            require(at <= end, 'Audio segment crosses its region')
        results.append((addr-GBA, at-GBA))
    return results, at


def audio_layout(data):
    require(len(data) == SIZE, 'Full-music donor must be 32 MiB')
    edits = entries(data, R.EDIT_TAB, R.EDIT_MAGIC, len(E.EDITS), 3, 256)
    require(sorted(e[2] for e in edits) == list(range(len(E.EDITS))), 'Missing or duplicate radio edit')
    start = edits[0][0]
    require(start % 16 == 0 and GBA + 0x800000 <= start < R.EDIT_TAB, 'Invalid radio edit start')
    ep, end = spans(data, edits, start, R.EDIT_TAB)
    require(0 <= R.EDIT_TAB-end < 16 and not any(data[end-GBA:R.EDIT_TAB-GBA]),
            'Unexpected radio edit alignment padding')
    titles = entries(data, R.TITLE_BASE, R.TITLE_MAGIC, len(R.TITLES), 4, R.TITLE_HEAD)
    require(all(e[3] == 0 for e in titles), 'Invalid title stream record')
    tp, te = spans(data, titles, R.TITLE_BASE+R.TITLE_HEAD, R.BASE)
    songs = entries(data, R.BASE, R.MAGIC, len(R.SONGS), 3, R.HEAD)
    require([e[2] for e in songs] == [s[0] for s in R.SONGS], 'Unexpected remix IDs')
    rp, re = spans(data, songs, R.BASE+R.HEAD, R.TOP)
    require(not any(data[R.TOP-GBA:]), 'Donor overlaps reserved EEPROM window')
    return [(start-GBA, R.TITLE_BASE-GBA),
            (R.TITLE_BASE-GBA, te-GBA), (R.BASE-GBA, re-GBA)], ep+tp+rp


def restore_audio(base, donor):
    """Reject overlap before copying; do not transplant executable or world bytes."""
    regions, streams = audio_layout(donor)
    require(0x800000 <= len(base) <= SIZE, 'Unexpected new base cartridge size')
    require(not any(base[regions[0][0]:]), 'New game data overlaps the donor audio allocation')
    out = bytearray(base)
    out.extend(bytes(SIZE-len(out)))
    for lo, hi in regions:
        out[lo:hi] = donor[lo:hi]
    for site in M.RADIO:
        at = site-GBA
        require(struct.unpack_from('<H', base, at)[0] == 0x2006, 'Unexpected new radio selector')
        struct.pack_into('<H', out, at, 0x2000 + 6 + len(E.EDITS))
    require(audio_layout(out) == (regions, streams), 'Restored audio layout mismatch')
    require(all(out[lo:hi] == donor[lo:hi] for lo,hi in streams), 'Restored stream mismatch')
    return out, streams


def check_excluded_song(original, result):
    patterns, samples = M.song(original, M.DROP)
    for addr, size in samples:
        require(not any(result[addr:addr+size]), 'Excluded song samples are not zero')
    for pat in patterns:
        at = M.PATTERNS-GBA + 0x400*pat
        require(not any(result[at:at+0x400]), 'Excluded song pattern is not zero')
    for table, size in ((M.SAMPLES, 0x174), (M.ORDERS, 0x100)):
        a, b = table-GBA+size*M.DROP, table-GBA+size*M.INSTEAD
        require(result[a:a+size] == result[b:b+size], 'Excluded song selector is not redirected')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rom', type=Path, required=True)
    p.add_argument('--amiga', type=Path, required=True, help='owner folder containing maps/')
    p.add_argument('--donor', type=Path, required=True, help='verified 3774a1f full-music GBA')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    a.rom, a.amiga, a.donor, a.out = (x.resolve() for x in (a.rom,a.amiga,a.donor,a.out))
    require(not a.out.exists(), 'Output already exists; refusing to replace it')
    require((a.amiga/'maps').is_dir(), 'Amiga directory must contain maps/')
    original = verified_file(a.rom, 0x800000, ORIGINAL_SHA256)
    donor = verified_file(a.donor, SIZE, DONOR_SHA256)
    audio_layout(donor)
    check_excluded_song(original, donor)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    # Build in a private source checkout. Publish the file only after all
    # checks, using a no-overwrite link in the destination filesystem.
    with tempfile.TemporaryDirectory(prefix='sfb-gba-', dir=a.out.parent) as tmp:
        base = Path(tmp)/'fresh-no-remixes.gba'
        subprocess.run([sys.executable, '-u', str(STUNTFOX/'build.py'), str(a.rom),
                        '--merge', '--no-remixes', '--amiga', str(a.amiga),
                        '-o', str(base)], cwd=STUNTFOX, check=True)
        final, streams = restore_audio(base.read_bytes(), donor)
        check_excluded_song(original, final)
        staged = Path(tmp)/'verified.gba'
        staged.write_bytes(final)
        os.link(staged, a.out)
    print('New GBA cartridge:', a.out)
    print('SHA-256:', hashlib.sha256(final).hexdigest())
    print('Audio streams byte-identical:', len(streams))
    print('Excluded song zeroed. Emulator acceptance still required.')


if __name__ == '__main__':
    main()
