#!/usr/bin/env python3
"""Payback's people and traffic wait while the player is in space, on a freshly built merged ROM.

Payback goes on adding people and traffic round its man, who rides along under the Arwing. From space none of them
can be seen, so from SPACE_HI up nobody new is added (merge.c sets traffic_add[1], keyhook.s sf_hook_traffic gives
Payback's spawner a cap of 0) and those there go as they always do; under SPACE_HI - 4000 they are added again.

Cold boot into the story as smoke.py does it; real SELECT boards the Arwing and real A takes off. A ship-pose
fixture (the one campaign_save.py docks with) then puts the Arwing low over the city, beside Fox Station and low over
the city again: it shortens travel only. Everything else is read: the hold byte through the matching ELF, Payback's
own entity list through the addresses src/pbapi.h gives (PBA_ENTITY, PBA_NENTITY) and a record's velocity (merge.c
E_VX). No savestates, no ROM modification.

Checked: low over the city records move (Payback adds traffic) and the hold is clear; beside the station the hold is
set at once and stays set, and within 20 seconds nothing in Payback's list moves any more, and it stays so; low over
the city again the hold is clear and records move again within 15 seconds. It prints each phase's frame rate (game
frames a second from key_calls: that phase only, emulator only) and writes report.json into --out.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "payback-mod/harness"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from retro import Emu  # noqa: E402
from smoke import symbols  # noqa: E402

SRC = ROOT / "stuntfox/src"


def define(path, name):
    found = re.search(r"^#define\s+%s\s+(0x[0-9a-fA-F]+|\d+)\b" % re.escape(name), (SRC / path).read_text(), re.M)
    if not found:
        raise RuntimeError(f"{path} lacks {name}")
    return int(found.group(1), 0)


class Traffic:
    def __init__(self, emu, syms, out):
        self.e, self.syms, self.out, self.checks, self.setup = emu, syms, out, [], []
        self.entity, self.nentity = define("pbapi.h", "PBA_ENTITY"), define("pbapi.h", "PBA_NENTITY")
        self.e_vx = define("merge.c", "E_VX")
        self.space_hi = define("physics.h", "SPACE_HI")

    def address(self, name):
        item = self.syms.get(name)
        if not item:
            raise RuntimeError(f"ELF lacks an unambiguous {name}")
        return item[0]

    def check(self, label, passed, **detail):
        self.checks.append({"name": label, "passed": bool(passed), **detail})
        print(f"{'PASS' if passed else 'FAIL'}  {label} {json.dumps(detail)}", flush=True)

    def tap(self, key, after=60):
        self.e.press(key, hold=12, after=after)

    def frame(self):
        raw = self.e.read(self.address("s2f"), 44)
        return {"pos": struct.unpack_from("<3i", raw), "mode": raw[18], "docked": raw[19], "map": raw[21],
                "story": raw[23], "clock": struct.unpack_from("<I", raw, 36)[0]}

    def hold(self):
        return self.e.read(self.address("traffic_add") + 1, 1)[0]

    def moving(self):
        """how many of Payback's records have a velocity"""
        last = struct.unpack("<h", self.e.read(self.nentity, 2))[0]
        count = 0
        for i in range(max(0, min(last, 63)) + 1):
            record = self.e.u32(self.entity + 4 * i)
            if 0x02000000 <= record < 0x02040000:
                vx, vy = struct.unpack("<hh", self.e.read(record + self.e_vx, 4))
                count += bool(vx or vy)
        return count

    def pose(self, where, x, y, z):
        ship = self.address("ship")
        words = [x * 256, y * 256, z * 256, 0, 0, 0, -16384, 0, 0, 0, 16384, 0, 0, 0, -16384]
        self.setup.append({"type": "ship pose", "where": where, "address": hex(ship), "words": words,
                           "purpose": "Shorten travel only; the traffic is Payback's own."})
        for i, value in enumerate(words):
            self.e.write32(ship + 4 * i, value & 0xFFFFFFFF)

    def watch(self, seconds, keys=()):
        """a sample every half second: (the hold byte, moving records, the player's height), and the phase's frame rate"""
        counter = self.address("key_calls")
        before = self.e.u32(counter)
        samples = []
        for _ in range(seconds * 2):
            self.e.run(30, list(keys))
            samples.append((self.hold(), self.moving(), self.frame()["pos"][1]))
        fps = ((self.e.u32(counter) - before) & 0xFFFFFFFF) / seconds
        return samples, round(fps, 2)

    def run(self):
        e = self.e
        e.run(400)
        self.tap("A", 1500)
        self.tap("A", 100)
        for _ in range(11):
            self.tap("A", 80)
        e.run(400)
        start = self.frame()
        self.check("cold boot into story", start["mode"] == 0 and start["story"] == 1 and start["map"] == 0
                   and start["clock"] > 0, state=start)
        e.run(300, ["SELECT"])
        e.run(300)
        boarded = self.frame()
        self.check("real Select input boards the Arwing", boarded["mode"] == 2 and not boarded["docked"], state=boarded)
        e.run(240, ["A"])
        x, _, z = self.frame()["pos"]

        self.pose("low over the city", x, 2500, z)
        low, fps_low = self.watch(20, ["A"])
        self.check("over the city Payback adds traffic and the hold is clear",
                   max(m for _, m, _ in low) >= 2 and not any(h for h, _, _ in low),
                   most_moving=max(m for _, m, _ in low), frames_a_second=fps_low)

        sx, sy, sz = struct.unpack("<3i", e.read(self.address("station_pos"), 12))
        self.pose("beside Fox Station", sx + 3000, sy - 140, sz + 9000)
        space, fps_space = self.watch(40)
        still = next((i for i in range(len(space)) if not any(m for _, m, _ in space[i:])), None)
        self.check("in space the hold is set at once and stays set", all(h == 1 for h, _, _ in space)
                   and min(y for _, _, y in space) > self.space_hi, lowest=min(y for _, _, y in space))
        self.check("in space nothing of Payback's moves after 20 seconds at most, and it stays so",
                   still is not None and still <= 40, seconds=None if still is None else still / 2,
                   moving_at_first=space[0][1], frames_a_second=fps_space)

        self.pose("low over the city again", x, 2500, z)
        back, fps_back = self.watch(20, ["A"])
        first = next((i for i, (_, m, _) in enumerate(back) if m >= 2), None)
        self.check("back over the city the hold is clear and traffic is back within 15 seconds",
                   not any(h for h, _, _ in back[1:]) and first is not None and first < 30,
                   seconds=None if first is None else (first + 1) / 2, most_moving=max(m for _, m, _ in back),
                   frames_a_second=fps_back)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--elf", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    report = {"schema_version": 1,
              "rom_sha256": hashlib.sha256(args.rom.read_bytes()).hexdigest(),
              "elf_sha256": hashlib.sha256(args.elf.read_bytes()).hexdigest(),
              "method": "mGBA libretro, cold boot, real buttons, a ship-pose fixture for travel, read-only RAM inspection"}
    with Emu("gba", args.rom) as emu:
        test = Traffic(emu, symbols(args.elf), args.out)
        try:
            test.run()
        except Exception as exc:
            test.check("test completed", False, error=str(exc))
        report["setup"] = test.setup
        report["checks"] = test.checks
        report["video_frames"] = emu.frames
        report["passed"] = bool(test.checks) and all(c["passed"] for c in test.checks)
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
