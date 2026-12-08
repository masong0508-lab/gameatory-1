#!/usr/bin/env python3
"""Compare the native grid, the ROM's linked SFW4 worlds and SF3M's compact cell dictionary."""
import argparse
import hashlib
import json
import struct
import subprocess
import sys
from pathlib import Path

COUNT = 128 * 128
ROM_BASE = 0x08000000
SECTOR = 2048
SUNK = 0x5355                       # (stuntfox/tools/sunkwall.py MARK)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify_guest_elf(rom, elf):
    """The ARM linker assigns ROM load addresses to code in ROM and copied RAM sections."""
    image = elf.read_bytes()
    if image[:6] != b"\x7fELF\x01\x01" or struct.unpack_from("<H", image, 18)[0] != 40:
        raise ValueError("Expected a little-endian ELF32 ARM guest")
    phoff, = struct.unpack_from("<I", image, 28)
    stride, count = struct.unpack_from("<HH", image, 42)
    if stride < 32 or phoff + stride * count > len(image):
        raise ValueError("Invalid ELF program headers")
    covered = 0
    segments = 0
    for i in range(count):
        kind, offset, _, address, size = struct.unpack_from("<5I", image, phoff + i * stride)
        if kind != 1 or not size or address < ROM_BASE:
            continue
        start = address - ROM_BASE
        if offset + size > len(image) or start + size > len(rom):
            raise ValueError(f"Load segment at {address:#010x} exceeds the guest image")
        if rom[start:start + size] != image[offset:offset + size]:
            raise ValueError(f"Guest ROM differs from ARM ELF at load address {address:#010x}")
        covered += size
        segments += 1
    if not segments:
        raise ValueError("Guest ELF has no ROM-backed load segments")
    return {"segments": segments, "verified_bytes": covered}


def world_offsets(rom, elf):
    symbols = subprocess.check_output(["llvm-nm", "-n", str(elf)], text=True).splitlines()
    table = next(int(row.split()[0], 16) for row in symbols if row.endswith(" world_table")) - ROM_BASE
    offsets = [ptr - ROM_BASE for ptr in struct.unpack_from("<11I", rom, table)]
    if any(rom[n:n + 4] != b"SFW4" for n in offsets):
        raise ValueError("linked world_table does not point to eleven SFW4 worlds")
    return offsets


def world(rom, offset):
    starts = struct.unpack_from("<17I", rom, offset + 36)
    ladder = offset + starts[16] + COUNT
    ladder_count, = struct.unpack_from("<H", rom, ladder)
    return rom[offset:ladder + 4 + 8 * ladder_count], starts


def native_records(rom, level, codec, rom_module):
    # The game's grid stream represents 15-bit column IDs. The source decoder
    # uses the original base to represent those IDs; the merged engine reads
    # the 60-byte columns at its installed relocated base.
    relocated, = struct.unpack_from("<I", rom, rom_module.BASE_LITERALS[0])
    assert relocated == ROM_BASE + rom_module.NEW_BASE
    pointers, _ = codec.decode(rom, level)
    data = bytearray()
    for ptr in pointers:
        start = relocated - ROM_BASE + ptr - codec.COLUMN_BASE
        data.extend(rom[start:start + 60])
    assert len(data) == 60 * COUNT
    return data


def count_changes(left, right, size):
    if len(left) != len(right):
        raise ValueError("unequal grid lengths")
    return sum(left[n:n + size] != right[n:n + size] for n in range(0, len(left), size))


def verify_compact(rom_world, starts, compact, side):
    header = struct.unpack_from("<18I", compact)
    assert header[0] == 0x57334653, "bad compact world signature"
    assert header[1:4] == tuple(struct.unpack_from("<I", rom_world, i)[0] for i in (4, 12, 28))
    section = header[6:17]
    # Box, ramp, visibility sector, item and tree arrays. The PS1 remaps only
    # texture slots, and packs the cell dictionary and sparse decks separately.
    for packed, guest in ((0, 0), (1, 2), (2, 4), (3, 5), (4, 9)):
        expected = rom_world[starts[guest]:starts[guest + 1]]
        assert expected == compact[section[packed]:section[packed] + len(expected)]
    ids = struct.unpack_from(f"<{COUNT}H", compact, section[8])
    dictionary = compact[section[9]:section[9] + 6 * header[4]]
    assert max(ids) < header[4]
    cells = b"".join(dictionary[6 * i:6 * i + 6] for i in ids)
    assert cells == rom_world[starts[6]:starts[6] + 6 * COUNT], "compact cells disagree with GBA"
    # The atlas side table maps PS1 texture slots back to the guest tile IDs.
    # Check every ground, face and deck reference, including empty slots.
    tile_ids = struct.unpack_from("<448H", side, 2048)
    for packed, guest, count in ((5, 10, COUNT), (6, 11, header[1] * 16), (7, 15, COUNT)):
        slots = struct.unpack_from(f"<{count}H", compact, section[packed])
        actual = tuple(tile_ids[slot] if slot != 0xffff else 0xffff for slot in slots)
        assert actual == struct.unpack_from(f"<{count}H", rom_world, starts[guest]), "texture ID mismatch"
    decks = bytearray(4 * COUNT)
    for i in range(header[5]):
        cell, height = struct.unpack_from("<HI", compact, section[10] + 6 * i)
        struct.pack_into("<I", decks, 4 * cell, height)
    assert decks == rom_world[starts[12]:starts[12] + len(decks)], "deck height mismatch"
    return cells


def verify_sunk(world, starts, nramp, at, end):
    """The walls round the floors below the street (GBA v12.37: stuntfox/tools/sunkwall.py packs them, world.c
    world_load reads them straight after the decks' block): 0x5355, the number of tile sets, a byte per ramp (its
    set, 0xff for none; padded to two bytes with 0xff), then each set's four tiles (-z, +x, +z, -x).  Only a ramp
    below the street has a set, every set is some ramp's, and a tile is one of Payback's.  Returns where the block
    ends and what it holds."""
    mark, sets = struct.unpack_from("<2H", world, at)
    assert mark == SUNK and sets < 0xff
    index = world[at + 4:at + 4 + nramp]
    tiles = at + 4 + nramp + (nramp & 1)
    stop = tiles + 8 * sets
    assert len(index) == nramp and stop <= end, "Sunk wall block runs past its section"
    assert not nramp & 1 or world[at + 4 + nramp] == 0xff, "Sunk wall index not padded with 0xff"
    used = set()
    for i, k in enumerate(index):
        if k == 0xff:
            continue
        assert k < sets, f"Ramp {i} names sunk wall set {k} of {sets}"
        low, high, direction = struct.unpack_from("<hhB", world, starts[2] + 10 * i + 4)
        assert high <= 0 and low < 0 and not direction & 0x80, f"Sunk walls on ramp {i}, which is not below the street"
        used.add(k)
    assert used == set(range(sets)), "A sunk wall set that no ramp names"
    assert all(t < 0x400 for t in struct.unpack_from(f"<{4 * sets}H", world, tiles)), "Sunk wall tile outside Payback's"
    return stop, {"sunk_wall_sets": sets, "sunk_wall_ramps": nramp - index.count(0xff)}


def verify_shores(world, starts, cells):
    """Check packed shoreline runs against the two heights of every adjoining cell edge."""
    nbox, _, nramp = struct.unpack_from("<3I", world, 4)
    first = starts[11] + 32 * nbox
    end = starts[12]
    if first == end:
        return None
    offsets = struct.unpack_from(f"<{nramp + 1}H", world, first)
    faces = first + 2 * (nramp + 1)
    last = faces + 8 * offsets[-1]
    assert offsets[0] == 0 and last <= end
    layers = {}
    if end - last >= 8:
        magic, first_deck, first_upper, separate = struct.unpack_from("<4H", world, last)
        assert magic == 0x5544 and first_deck <= first_upper <= nbox and separate <= 1
        last += 8
        different = 0
        if separate:
            lower = struct.unpack_from(f"<{COUNT}H", world, last)
            upper = struct.unpack_from(f"<{COUNT}H", world, starts[15])
            for cell, (low, high) in enumerate(zip(lower, upper)):
                if low != high:
                    assert world[starts[14] + 4 * cell + 3], "Distinct lower texture without an upper deck"
                    different += 1
            assert different
            last += 2 * COUNT
        layers = {"first_deck_box": first_deck, "first_upper_box": first_upper,
                  "distinct_lower_texture_cells": different}
        if end - last >= 4 and struct.unpack_from("<H", world, last)[0] == SUNK:
            last, sunk = verify_sunk(world, starts, nramp, last, end)
            layers.update(sunk)
    assert 0 <= end - last < 4 and not any(world[last:end])
    assert all(a <= b for a, b in zip(offsets, offsets[1:]))
    dry_edges = 0
    for i in range(nramp):
        x, z, right, bottom, water, top, direction, _ = struct.unpack_from("<BBBBhhBB", world, starts[2] + 10 * i)
        wants = {}
        if cells[6 * (x * 128 + z) + 4] == 6 and water == top and water < 0 and not direction & 128:
            around = ((x, z-1, 1, 0, right-x), (right, z, 0, 1, bottom-z),
                      (x, bottom, 1, 0, right-x), (x-1, z, 0, 1, bottom-z))
            for side, (x0, z0, dx, dz, length) in enumerate(around):
                for k in range(length):
                    xx, zz = x0 + k*dx, z0 + k*dz
                    if not 0 <= xx < 128 or not 0 <= zz < 128:
                        continue
                    lo, hi, shape = struct.unpack_from("<hhB", cells, 6 * (128*xx + zz))
                    heights = {2:(lo, lo, hi, hi), 3:(lo, hi, hi, lo),
                               4:(hi, hi, lo, lo), 5:(hi, lo, lo, hi)}.get(shape, (hi,)*4)
                    a, b = ((3, 2), (0, 3), (0, 1), (1, 2))[side]
                    edge = min(heights[a], 0), min(heights[b], 0)
                    if max(edge) > water:
                        wants[side, k] = edge
        for j in range(offsets[i], offsets[i+1]):
            tag, count, h0, h1, _ = struct.unpack_from("<BBhhH", world, faces + 8*j)
            assert count and (count == 1 or h0 == h1)
            for k in range(tag >> 2, (tag >> 2) + count):
                assert wants.pop((tag & 3, k), None) == (h0, h1), f"Invalid shore face on ramp {i}"
                dry_edges += 1
        assert not wants, f"Missing exposed shore on ramp {i}"
    return {"packed_runs": offsets[-1], "verified_unit_edges": dry_edges, **layers}


def verify_quay(grid, cells, source):
    sys.path.insert(0, str(source / "stuntfox/tools"))
    import starcoast
    import mkworld

    author, _ = starcoast.grid()

    def record(x, z):
        idx = 60 * (128 * x + z)
        return grid[idx:idx + 60]

    for z in range(17, 41):
        assert record(58, z)[3] & 15 == 1 and record(59, z)[3] & 15 == 4
    for x in range(20, 90):
        if not 57 <= x <= 60:
            assert record(x, 14)[3] & 15 == 2 and record(x, 15)[3] & 15 == 8
    for x in range(19, 91):
        authored = author[94 * 128 + 129 - x]
        top = struct.unpack_from("<H", authored, 6)[0]
        height = (top - 0x100) * 8
        assert height > 0 and struct.unpack_from("<hh", cells, 6 * (x * 128 + 12)) == (height, height)
        records = mkworld.pb_records(record(x, 12))
        assert mkworld.pb_blocked(records, 2, 0x100, car=True)
        solid = [r for r in records if r[3] and r[6] == authored[10]]
        assert len(solid) == 1 and solid[0][1:3] == (top, top)
    return {
        "authored_warehouse_cells": 72,
        "native_approach_lane_cells": 48,
        "native_quay_lane_cells_outside_junction": 132,
    }


def main():
    if not __debug__:
        raise SystemExit("Run the verification script with Python assertions enabled")
    ap = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "rom", "elf", "pack", "output"):
        ap.add_argument("--" + name, required=True, type=Path)
    ap.add_argument("--reference-rom", type=Path, help="optional pre-integration merged GBA image")
    ap.add_argument("--reference-elf", type=Path, help="linked ELF for the pre-integration image")
    args = ap.parse_args()
    if bool(args.reference_rom) != bool(args.reference_elf):
        ap.error("both reference inputs are required for comparison")
    sys.path.insert(0, str(args.source / "payback-mod"))
    from paybackmod import mapcodec, rom as rom_module

    rom, pack = args.rom.read_bytes(), args.pack.read_bytes()
    executable = verify_guest_elf(rom, args.elf)
    offsets = world_offsets(rom, args.elf)
    if args.reference_rom:
        reference = args.reference_rom.read_bytes()
        reference_offsets = world_offsets(reference, args.reference_elf)
    assert struct.unpack_from("<4sI", pack) == (b"SF3M", 11)
    maps = []
    for level, offset in enumerate(offsets):
        current, starts = world(rom, offset)
        first, nworld, natlas, sidebytes, *_ = struct.unpack_from("<8I", pack, 8 + 32 * level)
        compact = pack[first * SECTOR:(first + nworld) * SECTOR]
        side_start = (first + nworld + natlas) * SECTOR
        side = pack[side_start:side_start + sidebytes]
        cells = verify_compact(current, starts, compact, side)
        shores = verify_shores(current, starts, cells)
        grid = native_records(rom, level, mapcodec, rom_module)
        changes = {}
        if args.reference_rom:
            previous, old_starts = world(reference, reference_offsets[level])
            original_cells = previous[old_starts[6]:old_starts[6] + 6 * COUNT]
            original_grid = native_records(reference, level, mapcodec, rom_module)
            guest_changed = count_changes(grid, original_grid, 60)
            visible_changed = count_changes(cells, original_cells, 6)
            changes.update(native_changed_cells=guest_changed, visible_changed_cells=visible_changed)
            if level == 6:
                assert guest_changed > 0 and visible_changed > 0
            else:
                assert guest_changed == 0, f"unexpected original native map change at slot {level}"
                if shores is None:
                    assert current == previous, f"unexpected world change at slot {level}"
        if level == 6:
            landmarks = verify_quay(grid, cells, args.source)
        maps.append({
            "slot": level,
            "shoreline": shores,
            **changes,
            "linked_SFW4_sha256": digest(current),
            "native_column_records_sha256": digest(grid),
            "decoded_compact_cells_sha256": digest(cells),
            "verified_compact_cells": COUNT,
        })
    report = {
        "coast_slot": 6,
        "landmarks": landmarks,
        "maps": maps,
        "SF3M_sha256": digest(pack),
        "merged_sha256": digest(rom),
        "linked_guest_executable": executable,
    }
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Verified {len(maps)} native and linked worlds and {len(maps) * COUNT} compact cells.")
    print(f"Map 6: {maps[6]}")


if __name__ == "__main__":
    main()
