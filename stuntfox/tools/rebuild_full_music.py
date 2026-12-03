#!/usr/bin/env python3
"""Private full-music GBA rebuild from the owner ROM, maps, and verified Fox Station cartridge.

No audio encoding, network access, or private inputs in the repository.
Only the three encoded audio regions are copied from the verified donor.
The executable, game content, world data, and cartridge hooks are newly built.
"""
import argparse
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import struct
import subprocess
import sys
import tempfile
import zipfile

import amiga_classify as A
import mkradio as R
import mkmusic as M
import radedits as E

GBA = 0x08000000
SIZE = 0x2000000
ORIGINAL_SHA256 = 'c2705bbcc193dc872ac481ea9c98c8f96ebee0dbcbbe44322226f0eff60665f1'
DONOR_SHA256 = '66aff403de0d31a8a64294a8146a81b29bf76e480fe5cf7d5870620730e9c4be'
STUNTFOX = Path(__file__).resolve().parents[1]
# Map each exact release ZIP to its verified 32 MiB cartridge.
DONOR_PACKAGES = {
    (21024975, '7abd5fad4f1d61a8b349a06f1570982436277dd7345d7308f77ed3b33a919d1e'): DONOR_SHA256,
    (25127687, '6048604e75c5aaf2c455d7a820eaf442a42e9c832c3f00f6633f1a3d532ee1a1'):
        'a4473b6bb3ed80121322f7824f3f8bf31f4925ddbde6b04bb63d9b9c660e95b3',
}
AMIGA_ARCHIVE = (17756847, 'c4acf116be4afa492d3c5be05e9ba0190c207bc617681a0bf023b782290f8a8c')
AMIGA_FILES = tuple(A.MAPS.values()) + ('cubetextures/.CubeTextureList',)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verified_file(path, length, expected):
    data = Path(path).read_bytes()
    require(len(data) == length and hashlib.sha256(data).hexdigest() == expected,
            'Unexpected size or SHA-256: ' + str(path))
    return data


def donor_from_archive(data, length=SIZE, expected=DONOR_SHA256):
    """Read the single expected cartridge, never a similarly named preview."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        hits = [i for i in z.infolist()
                if not i.is_dir() and i.file_size == length and i.filename.lower().endswith('.gba')]
        require(len(hits) == 1, 'Expected exactly one full-music GBA in donor ZIP')
        result = z.read(hits[0])
    require(len(result) == length and hashlib.sha256(result).hexdigest() == expected,
            'Donor cartridge inside ZIP has the wrong SHA-256')
    return result


def read_donor(path):
    data = path.read_bytes()
    size = len(data)
    digest = hashlib.sha256(data).hexdigest()
    if path.suffix.lower() == '.zip':
        expected = DONOR_PACKAGES.get((size, digest))
        require(expected is not None, 'Unknown donor ZIP: ' + str(path))
        return donor_from_archive(data, SIZE, expected)
    require(size == SIZE and digest in DONOR_PACKAGES.values(),
            'Unknown donor cartridge: ' + str(path))
    return data


def extract_amiga_maps(data, destination):
    """Find the one complete original map directory, extract only five files.

    Destination names come from the classifier, never from archive paths;
    no archive entry can write outside the new private directory.
    """
    destination = Path(destination)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = {}
        for info in z.infolist():
            if info.is_dir():
                continue
            path = PurePosixPath(info.filename)
            if path.is_absolute() or '..' in path.parts or '\\' in info.filename:
                continue
            names.setdefault(path, []).append(info)
        suffix = PurePosixPath(AMIGA_FILES[0])
        roots = {PurePosixPath(*p.parts[:-len(suffix.parts)]) for p in names
                 if p.parts[-len(suffix.parts):] == suffix.parts}
        roots = [root for root in roots if all(
            len(names.get(root / name, ())) == 1 for name in AMIGA_FILES)]
        require(len(roots) == 1, 'Expected one complete, unambiguous Amiga map directory')
        for name in AMIGA_FILES:
            member = names[roots[0] / name][0]
            require(0 < member.file_size <= 8*1024*1024, 'Unexpected Amiga input size')
        destination.mkdir(parents=True, exist_ok=False)
        for name in AMIGA_FILES:
            member = names[roots[0] / name][0]
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('xb') as f:
                f.write(z.read(member))
    return destination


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
    p.add_argument('--amiga', type=Path, required=True, help='owner map directory or verified Payback_Amiga_EN.zip')
    p.add_argument('--donor', type=Path, required=True, help='verified 3774a1f or 2d5c6d4 cartridge or release ZIP')
    p.add_argument('--out', type=Path, required=True)
    a = p.parse_args()
    a.rom, a.amiga, a.donor, a.out = (x.resolve() for x in (a.rom,a.amiga,a.donor,a.out))
    require(not a.out.exists(), 'Output already exists; refusing to replace it')
    original = verified_file(a.rom, 0x800000, ORIGINAL_SHA256)
    donor = read_donor(a.donor)
    amiga_zip = None
    if a.amiga.is_dir():
        require(all((a.amiga/name).is_file() for name in AMIGA_FILES),
                'Amiga directory is missing a required classifier input')
    else:
        amiga_zip = verified_file(a.amiga, *AMIGA_ARCHIVE)
    audio_layout(donor)
    check_excluded_song(original, donor)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    # Build in a private source checkout. Publish the file only after all
    # checks, using a no-overwrite link in the destination filesystem.
    with tempfile.TemporaryDirectory(prefix='sfb-gba-', dir=a.out.parent) as tmp:
        base = Path(tmp)/'fresh-no-remixes.gba'
        amiga = (extract_amiga_maps(amiga_zip, Path(tmp)/'amiga')
                 if amiga_zip is not None else a.amiga)
        subprocess.run([sys.executable, '-u', str(STUNTFOX/'build.py'), str(a.rom),
                        '--merge', '--no-remixes', '--amiga', str(amiga),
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
