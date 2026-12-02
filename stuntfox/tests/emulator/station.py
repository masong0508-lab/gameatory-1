#!/usr/bin/env python3
"""Fox Station on a freshly built merged ROM: dock, walk in, every room, the crew, the things to look at, the crew files.

Cold boot and docking as campaign_save.py does them (its ship-pose fixture shortens the flight). From the hangar on,
real buttons do what a player does: B walks into the hub, A talks and looks, L opens the quick menu, the D-pad and A
turn the crew files, START pauses. The game's debug mailbox does what would take minutes of walking and playing: it
starts the campaign, puts the walker into a room and on a spot, opens chapters, sets campaign flags, and reads back
conditions. The walker's state is read from RAM, and what the rooms hold from the ROM's own st_blob (read with
tools/content/station.py's parse), not from the tree. No savestates, no ROM modification.

Checked: the hangar hides Payback's sprites except for its pause menu; every room is entered and drawn and its picture
settles when nothing moves; the walking frame rate (game frames a second, from key_calls, while the walker moves) is 30
or more in every room; a talk with each crew member aboard runs to its end and sets its heard bit, one numbered below
64 and one above; the conversation shot comes and goes; a talk cut short keeps nothing; every look that has a place
opens, keeps nothing and closes; the crew files open from the quick menu and from the hub's console, turn files and
pages, and hold a mashed button; Kestrel's file is sealed before her flag and open after; who stands where follows the
campaign (the chapter the station hangs over, the flags). It prints each room's frame rates and writes screenshots of
every room, the talks, the looks and the files pages into --out, with report.json.

Everybody and everything is walked up to on free ground the blob's own walls and boxes leave (found here by station.c's
rules, then put to the game): a look or a crew member that no free ground reaches fails, unless --lenient-reach is
given (the groundwork's stand-in lounge has such a look; the real rooms must not).
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import struct
import sys

from campaign_save import Campaign, forbid_savestates
from smoke import Emu, symbols

CONTENT = Path(__file__).resolve().parents[2] / "tools" / "content"


def packer():
    """tools/content/station.py (this file has its name: it is loaded by its path)."""
    spec = importlib.util.spec_from_file_location("station_packer", CONTENT / "station.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


P = packer()
G, W = P.G, P.W
DISPCNT = 0x04000000
OBJ_ON = 0x1000
CREWR, TALKR, BODY = 200, 330, 130     # station.c: how near the walker comes to the crew, to be spoken to, to a box
ROOMS = ["HANGAR", "HUB", "OPS", "WORKSHOP", "NAV", "LOUNGE", "TROPHY", "COMMS", "QUARTERS", "DECK"]


class Station(Campaign):
    def __init__(self, emu, syms, out):
        super().__init__(emu, syms, out)
        self.rates = {}
        self.measured = {}
        self.heard_ids = []
        self.lenient = False               # --lenient-reach
        self.unreached = []                # what no free ground reaches

    # ---- the game's side ----
    def dbg(self, command, argument=0):
        """The debug mailbox, for reads and placements (setup that changes the campaign goes through mailbox())."""
        address = self.address("s2_dbg", 16)
        seq = self.e.u32(address + 12)
        self.e.write16(address + 4, command)
        self.e.write16(address + 6, argument & 0xFFFF)
        self.e.write32(address, 0x42443253)
        for _ in range(120):
            self.e.run(1)
            if self.e.u32(address + 12) != seq:
                return self.e.r32(address + 8)
        raise RuntimeError(f"debug mailbox did not service {command}:{argument}")

    def st(self):
        raw = self.e.read(self.address("stw", 52), 52)
        x, z, yaw, bx, by, bz, bty, btz = struct.unpack_from("<2hH5h", raw)
        return {"x": x, "z": z, "yaw": yaw, "cam": (bx, by, bz, bty, btz), "room": raw[16], "node": raw[17],
                "moving": raw[21], "term": raw[22], "cur": raw[23], "page": raw[25], "near": raw[27],
                "node_said": struct.unpack_from("<H", raw, 28)[0], "talk": struct.unpack_from("<H", raw, 30)[0],
                "speaker": raw[32], "hidden": raw[34], "same": raw[35], "pan": raw[38]}

    def heard(self):
        """The heard bits: one a story talk's number, 1..63 and 64..127 (Prog.spare[1..8] and [10..17])."""
        spare = self.e.read(self.address("cp_prog", 260) + 240, 20)
        return int.from_bytes(spare[1:9], "little") | int.from_bytes(spare[10:18], "little") << 64

    def is_heard(self, number):
        return bool(self.heard() >> number & 1)

    def blob(self):
        base = self.address("st_blob") - 0x08000000
        size = struct.unpack_from("<I", self.e.romdata, base + 48)[0]     # (StHead: after six u16 and eight offsets)
        if self.e.romdata[base:base + 4] != b"STN1" or not P.HEAD < size < 0x100000:
            raise RuntimeError("the ROM has no station blob where the ELF says")
        return P.parse(bytes(self.e.romdata[base:base + size]))

    def calls(self):
        return self.e.u32(self.address("key_calls", 4))

    def fps(self, frames=120):
        before = self.calls()
        self.e.run(frames)
        return round((self.calls() - before) * 60.0 / frames, 1)

    def sprites_on(self):
        return bool(self.e.u16(DISPCNT) & OBJ_ON)

    def put(self, x, z, settle=4):
        """The walker onto a spot of his room: both numbers between two frames, so that he is never anywhere else."""
        address = self.address("stw", 52)
        self.e.write16(address, x & 0xFFFF)
        self.e.write16(address + 2, z & 0xFFFF)
        self.e.run(settle)

    def enter(self, room):
        """Into a room by the mailbox, with any page or talk closed."""
        self.dbg(39, 0)
        got = self.dbg(34, room)
        self.e.run(50)
        return got == room and self.st()["room"] == room

    def key(self, name, after=24):
        self.e.press(name, hold=4, after=after)

    def still(self, frames=3):
        """The frames on the screen do not differ."""
        first = self.e.frame.tobytes()
        for _ in range(frames):
            self.e.run(1)
            if self.e.frame.tobytes() != first:
                return False
        return True

    # ---- geometry (the blob's, by station.c's rules) ----
    @staticmethod
    def ground(room, there, x, z):
        """Free ground: inside the walls, clear of the boxes and of the crew who are there, and on no door's mat."""
        if not (-room["hx"] + 140 <= x <= room["hx"] - 140 and room["zmin"] <= z <= room["hz"] - 140):
            return False
        if any(x0 - BODY < x < x1 + BODY and z0 - BODY < z < z1 + BODY for (x0, z0, x1, z1) in room["boxes"]):
            return False
        if any(there >> i & 1 and (x - c["x"]) ** 2 + (z - c["z"]) ** 2 < CREWR ** 2 for i, c in enumerate(room["crew"])):
            return False
        return not any(u["kind"] == G.U_DOOR and abs(x - u["x"]) < u["r4"] * 4 + 30 and abs(z - u["z"]) < u["r4"] * 4 + 30
                       for u in room["uses"])

    @staticmethod
    def reach(room, there, x, z):
        """What is in reach from (x, z), as station.c's near_scan has it: the crew first, then the consoles, then the looks."""
        for i, c in enumerate(room["crew"]):
            if there >> i & 1 and (x - c["x"]) ** 2 + (z - c["z"]) ** 2 < TALKR ** 2:
                return G.U_TALK << 5 | (i + 1)
        for i, u in enumerate(room["uses"]):
            if u["kind"] == G.U_TERM and abs(x - u["x"]) < u["r4"] * 4 and abs(z - u["z"]) < u["r4"] * 4:
                return G.U_TERM << 5 | (i + 1)
        for i, u in enumerate(room["uses"]):
            if u["kind"] == G.U_LOOK and (x - u["x"]) ** 2 + (z - u["z"]) ** 2 < (u["r4"] * 4) ** 2:
                return G.U_LOOK << 5 | (i + 1)
        return 0

    def stand(self, r, room, there, x, z, radius, want, side=0, label=""):
        """Put the walker on free ground from which `want` (a place round (x, z)) is in reach: the spot nearest to where
        one would walk up to it, in front of it (and `side` to its right). -> the game agrees that it is in reach there
        (None: the room has no such ground; with --lenient-reach he is then put wherever it is in reach, and it is told)."""
        grid = [(x + dx, z + dz) for dx in range(-radius, radius + 1, 40) for dz in range(-radius, radius + 1, 40)]
        spots = [p for p in grid if self.ground(room, there, *p) and self.reach(room, there, *p) == want]
        if not spots and self.lenient:
            spots = [p for p in grid if self.reach(room, there, *p) == want
                     and not any(u["kind"] == G.U_DOOR and abs(p[0] - u["x"]) < u["r4"] * 4 + 30
                                 and abs(p[1] - u["z"]) < u["r4"] * 4 + 30 for u in room["uses"])]
            if spots:
                self.unreached.append(label)
        if not spots:
            return None
        spots.sort(key=lambda p: (p[0] - (x + side)) ** 2 + (p[1] - (z - radius * 2 // 3)) ** 2)
        if self.st()["room"] != r:
            self.enter(r)
        self.put(*spots[0])
        s = self.st()
        return s["near"] == want and s["room"] == r and (s["x"], s["z"]) == spots[0]

    # ---- the hangar ----
    def hangar(self):
        self.e.run(60)
        s = self.st()
        self.check("docked in the hangar: Payback's sprites are off", s["room"] == 0 and s["hidden"] == 1
                   and not self.sprites_on(), dispcnt=hex(self.e.u16(DISPCNT)))
        self.shot("hangar")
        self.rates["HANGAR"] = {"idle": self.fps(120)}
        self.tap("START", 60)
        paused = self.frame()["paused"]
        self.check("the pause menu in the hangar has its sprites", paused == 1 and self.sprites_on()
                   and self.st()["hidden"] == 0, dispcnt=hex(self.e.u16(DISPCNT)))
        self.shot("hangar-paused")
        self.tap("START", 90)
        self.check("and they are off again after it", not self.frame()["paused"] and not self.sprites_on()
                   and self.st()["hidden"] == 1, dispcnt=hex(self.e.u16(DISPCNT)))

    def hangar_settings(self):
        """How long Payback's sprites show when GAME SETTINGS closes in the hangar (measured, not judged)."""
        self.settings_page()
        self.e.run(30)
        page = not self.sprites_on()
        shown = 0
        for i in range(90):
            self.e.run(1, ["B"] if i < 4 else [])
            shown += self.sprites_on()
        self.measured["video frames Payback's sprites show after GAME SETTINGS closes in the hangar"] = shown
        self.check("the hangar is clean again after GAME SETTINGS", page and not self.sprites_on()
                   and self.st()["hidden"] == 1, frames_with_sprites=shown)
        self.tap("B", 40)

    # ---- the rooms ----
    def walking_fps(self, room, frames=180):
        """Game frames a second while the walker moves: left and right, turning round at whatever stops him."""
        steps, stuck = [], 0
        keys = ["RIGHT"]
        for _ in range(frames * 5):
            before = self.calls()
            self.e.run(1, keys)
            s = self.st()
            if s["room"] != room or s["term"] or s["talk"]:
                self.enter(room)                 # (walked out through a door: back in, the other way)
                keys = ["LEFT"] if keys == ["RIGHT"] else ["RIGHT"]
                continue
            if s["moving"]:                      # (a video frame of walking: the game's frames that began in it)
                steps.append(self.calls() - before)
                stuck = 0
            else:
                stuck += 1
                if stuck > 8:                    # (a wall, a box: the other way)
                    keys = ["LEFT"] if keys == ["RIGHT"] else ["RIGHT"]
                    stuck = 0
            if len(steps) >= frames:
                break
        if len(steps) < 120:
            return None, None
        slowest = min(sum(steps[i:i + 60]) for i in range(0, len(steps) - 59, 10))
        return round(sum(steps) * 60.0 / len(steps), 1), float(slowest)

    def rooms(self, blob):
        for r in range(1, blob["nroom"]):
            name = ROOMS[r] if r < len(ROOMS) else "ROOM%d" % r
            if not self.enter(r):
                self.check("%s: entered" % name, False, state=self.st())
                continue
            self.e.run(60)
            s = self.st()
            idle = self.fps(60)
            self.check("%s: drawn, and the picture settles when nothing moves" % name, s["same"] == 2 and self.still()
                       and s["hidden"] == 1 and not self.sprites_on() and idle >= 55, same=s["same"], idle_fps=idle)
            self.shot("room-%d-%s" % (r, name.lower()))
            walking, slowest = self.walking_fps(r)
            self.e.run(4)
            self.shot("room-%d-%s-walking" % (r, name.lower()))
            self.rates[name] = {"idle": idle, "walking": walking, "slowest_second": slowest}
            print("FPS   %-9s idle %5.1f   walking %s   its slowest second %s" % (name, idle, walking, slowest), flush=True)
            self.check("%s: 30 game frames a second or more while walking, never under 24" % name, walking is not None
                       and walking >= 30 and slowest >= 24, walking_fps=walking, slowest_second=slowest)
            self.check("%s: still alive" % name, self.enter(r) and self.calls() > 0)

    # ---- the crew ----
    def present(self, blob, r):
        """Who of room r's crew is there now, by the mailbox; it must agree with their conditions."""
        self.enter(r)
        mask = self.dbg(33, 24)
        want = sum(1 << i for i, c in enumerate(blob["rooms"][r]["crew"]) if self.dbg(43, c["cond"]))
        return mask, want

    def talk(self, blob, r, i, there, shot=None):
        """A talk with the i-th crew record of room r, to its end. -> the entry's number, or None."""
        room = blob["rooms"][r]
        c = room["crew"][i]
        who = W.NAMES[c["crew"]]
        label = "%s, %s" % (ROOMS[r], who)
        found = self.stand(r, room, there, c["x"], c["z"], TALKR, G.U_TALK << 5 | (i + 1), side=170, label=label)
        self.check("%s: free ground to speak from, and the game has them in reach there" % label, bool(found), state=self.st())
        if not found:
            return None
        self.e.run(40)
        before = self.st()
        self.key("A", 12)
        s = self.st()
        number = s["talk"]
        self.check("%s: A starts a talk with them" % label, number != 0 and s["speaker"] == c["crew"], state=s)
        if not number:
            return None
        for _ in range(30):
            self.e.run(10)
            if self.st()["same"] == 2:
                break
        s = self.st()
        self.check("%s: the camera comes down to a conversation shot and rests" % label,
                   s["cam"][1] < before["cam"][1] and s["cam"][2] > before["cam"][2] and s["same"] == 2 and self.still(),
                   before=before["cam"], during=s["cam"])
        if shot:
            self.shot(shot)
        pages = 1
        while self.st()["talk"] and pages < 30:
            self.key("A", 16)
            pages += 1
        s = self.st()
        self.check("%s: the talk ends (%d pages)" % (label, pages - 1), s["talk"] == 0, state=s)
        self.e.run(30)
        if self.st()["term"]:
            if shot:
                self.shot(shot + "-opens")
            self.key("B", 30)
            self.check("%s: the page the talk opened closes with B" % label, self.st()["term"] == 0)
        if number < 128:
            self.check("%s: talk %d is heard" % (label, number), self.is_heard(number))
            self.heard_ids.append(number)
        self.e.run(90)
        self.check("%s: the camera is back where it was" % label, self.st()["cam"] == before["cam"],
                   before=before["cam"], after=self.st()["cam"])
        return number

    def crew(self, blob):
        self.mailbox(38, 0, "Nothing heard yet: clear the heard talks.")
        self.check("nothing is heard at the start", self.heard() == 0)
        for r in range(1, blob["nroom"]):
            mask, want = self.present(blob, r)
            self.check("%s: who is there is who the campaign says" % ROOMS[r], mask == want, there=mask, conditions=want)
            for i, c in enumerate(blob["rooms"][r]["crew"]):
                if not mask >> i & 1:
                    continue
                who = W.NAMES[c["crew"]]
                number = self.talk(blob, r, i, mask, shot="talk-%s-%s" % (ROOMS[r].lower(), who.lower()))
                if number is None:
                    continue
                # again: other words; B cuts them short and nothing is kept of them
                self.key("A", 20)
                s = self.st()
                second = s["talk"]
                self.check("%s, %s: the next talk has other words" % (ROOMS[r], who), second not in (0, number), talk=second)
                self.key("B", 20)
                self.check("%s, %s: B cuts a talk short and it is not heard" % (ROOMS[r], who), self.st()["talk"] == 0
                           and (second >= 128 or not self.is_heard(second)), talk=second)
        low = [n for n in self.heard_ids if n < 64]
        high = [n for n in self.heard_ids if 64 <= n < 128]
        self.check("heard talks numbered below 64 and from 64 up are both kept", bool(low) and bool(high)
                   and all(self.is_heard(n) for n in low + high), below_64=low, from_64=high)

    def story(self, blob):
        """Who stands where follows the campaign: a place for the chapter the station hangs over, a place for a flag."""
        seen = {"chapter": False, "flag": False}
        for r in range(1, blob["nroom"]):
            for i, c in enumerate(blob["rooms"][r]["crew"]):
                cond, who = c["cond"], W.NAMES[c["crew"]]
                if 0x20 <= cond < 0x2C and not seen["chapter"]:
                    k = cond - 0x20
                    seen["chapter"] = True
                    before, _ = self.present(blob, r)
                    self.mailbox(45, k | 16 | 32, "Chapter %d is open and the campaign's own: the station hangs over its city." % k)
                    during, want = self.present(blob, r)
                    self.check("%s is in the %s only while the station hangs over chapter %d's city" % (who, ROOMS[r], k),
                               not before >> i & 1 and during >> i & 1 and during == want and self.dbg(33, 29) == k,
                               before=before, during=during, chapter=self.dbg(33, 29))
                    self.shot("story-%s-%s" % (ROOMS[r].lower(), who.lower()))
                    self.talk(blob, r, i, during)
                    self.mailbox(45, 16 | 32, "Back to chapter 0.")
                    after, _ = self.present(blob, r)
                    self.check("%s has left the %s again" % (who, ROOMS[r]), not after >> i & 1 and self.dbg(33, 29) == 0)
        for r in range(1, blob["nroom"]):
            for i, c in enumerate(blob["rooms"][r]["crew"]):
                cond, who = c["cond"], W.NAMES[c["crew"]]
                if 0x50 <= cond < 0x58 and not seen["flag"]:
                    seen["flag"] = True
                    before, _ = self.present(blob, r)
                    self.mailbox(44, cond - 0x50, "Campaign flag %d is set." % (cond - 0x50))
                    during, want = self.present(blob, r)
                    self.check("%s is in the %s once flag %d is set" % (who, ROOMS[r], cond - 0x50),
                               not before >> i & 1 and during >> i & 1 and during == want, before=before, during=during)
                    self.shot("story-%s-%s" % (ROOMS[r].lower(), who.lower()))
                    self.talk(blob, r, i, during, shot="story-%s-%s-talk" % (ROOMS[r].lower(), who.lower()))
                    for r2 in range(1, blob["nroom"]):       # (and gone from where the flag's opposite kept them)
                        for i2, c2 in enumerate(blob["rooms"][r2]["crew"]):
                            if c2["crew"] == c["crew"] and c2["cond"] == cond | 0x80:
                                there, want2 = self.present(blob, r2)
                                self.check("%s is no longer in the %s" % (who, ROOMS[r2]), not there >> i2 & 1 and there == want2)
        self.measured["places by chapter and by flag exercised"] = seen

    # ---- the things to look at ----
    def looks(self, blob):
        count = 0
        for r in range(1, blob["nroom"]):
            room = blob["rooms"][r]
            shown, there = False, None
            for i, u in enumerate(room["uses"]):
                if u["kind"] != G.U_LOOK:
                    continue
                if there is None:
                    there, _ = self.present(blob, r)
                label = "%s: %s" % (ROOMS[r], blob["texts"][u["label"]])
                found = self.stand(r, room, there, u["x"], u["z"], u["r4"] * 4, G.U_LOOK << 5 | (i + 1), label=label)
                self.check("%s: free ground to look from, and the game has it in reach there" % label, bool(found), state=self.st())
                if not found:
                    continue
                self.e.run(40)
                before, kept = self.st(), self.heard()
                if not shown:
                    self.shot("look-%s-prompt" % ROOMS[r].lower())
                self.key("A", 30)
                s = self.st()
                entry = blob["ents"][blob["look0"] + u["arg"]]
                self.check("%s: A opens it: nobody speaks, the camera stays" % label, s["talk"] == entry["id"] and s["speaker"] == 0
                           and s["cam"] == before["cam"] and s["talk"] >= 128, state=s)
                if not shown:
                    self.shot("look-%s" % ROOMS[r].lower())
                    shown = True
                pages = 0
                while self.st()["talk"] and pages < 12:
                    self.key("A", 16)
                    pages += 1
                s = self.st()
                self.check("%s: it closes (%d pages) and nothing is kept" % (label, pages), s["talk"] == 0 and s["term"] == 0
                           and self.heard() == kept and s["room"] == r, state=s)
                count += 1
        self.check("there are things to look at", count > 0, looks=count)
        self.measured["looks opened"] = count

    # ---- the crew files ----
    def plate(self):
        """How much of the file's portrait plate (64 x 64 at (8, 18)) is of one colour, in parts of a hundred."""
        return max(n for (n, colour) in self.e.frame.crop((8, 18, 72, 82)).getcolors(4096)) * 100 // 4096

    def files(self, blob):
        nfile = blob["nfile"]
        self.enter(G.HUB)
        self.key("L", 30)
        self.check("L opens the quick menu", self.st()["term"] == G.T_QUICK, state=self.st())
        for _ in range(6):
            self.key("DOWN", 8)
        self.shot("quick-menu")
        self.check("its line before BACK is the seventh", self.st()["cur"] == 6)
        self.key("A", 30)
        s = self.st()
        self.check("CREW FILES on the quick menu opens the files", (s["term"], s["cur"], s["page"]) == (G.T_FILES, 0, 0), state=s)
        self.check("the files are a still page", self.st()["same"] == 2 and self.still())
        self.shot("files-0-0")
        turns = []
        for name, want in (("RIGHT", (1, 0)), ("A", (1, 1)), ("DOWN", (1, 2)), ("DOWN", (1, 0)), ("UP", (1, 2)), ("LEFT", (0, 0)),
                           ("LEFT", (nfile - 1, 0)), ("RIGHT", (0, 0))):
            self.key(name, 30)
            s = self.st()
            turns.append((name, (s["cur"], s["page"]), want))
        self.check("LEFT RIGHT turn the files, UP DOWN and A their pages", all(got == want for (_, got, want) in turns)
                   and self.st()["term"] == G.T_FILES, turns=turns)
        # a mashed button: the page that came up is held
        self.e.run(2, ["A"])
        self.e.run(2)
        self.e.run(2, ["A"])
        self.e.run(2)
        self.e.run(2, ["RIGHT"])
        self.e.run(40)
        s = self.st()
        self.check("a page is held against a mashed button", (s["cur"], s["page"]) == (0, 1), state=s)
        for k in range(nfile):
            self.dbg(39, G.T_FILES | k << 8)
            for page in range(3):
                self.dbg(39, G.T_FILES | k << 8 | page << 12)
                self.e.run(20)
                self.shot("files-%d-%d" % (k, page))
        self.key("B", 30)
        self.check("B closes the files", self.st()["term"] == 0 and self.st()["room"] == G.HUB, state=self.st())
        # the hub's console
        hub = blob["rooms"][G.HUB]
        there, _ = self.present(blob, G.HUB)
        for i, u in enumerate(hub["uses"]):
            if u["kind"] == G.U_TERM and u["arg"] == G.T_FILES:
                found = self.stand(G.HUB, hub, there, u["x"], u["z"], u["r4"] * 4, G.U_TERM << 5 | (i + 1), label="HUB: the files' console")
                self.e.run(30)
                self.key("A", 30)
                self.check("the hub's console opens the files", bool(found) and self.st()["term"] == G.T_FILES, state=self.st())
                self.key("B", 30)
                break
        else:
            self.check("the hub has a console for the files", False)
        # Kestrel's file
        k = next((i for i, f in enumerate(blob["files"]) if f["who"] == W.KESTREL), None)
        if k is None or not 0x50 <= blob["files"][k]["cond"] < 0x58:
            self.check("Kestrel's file waits for a campaign flag", False, file=k)
            return
        flag = blob["files"][k]["cond"] - 0x50
        self.dbg(39, G.T_FILES | k << 8)
        self.e.run(30)
        sealed = self.plate()
        self.check("Kestrel's file is sealed before her flag: an empty plate", not self.dbg(43, 0x50 + flag) and sealed >= 95,
                   plate_one_colour_percent=sealed)
        self.shot("files-kestrel-sealed")
        self.dbg(39, 0)
        self.mailbox(44, flag, "Kestrel has changed sides: campaign flag %d." % flag)
        self.dbg(39, G.T_FILES | k << 8)
        self.e.run(30)
        opened = self.plate()
        self.check("and open after it: her portrait", self.dbg(43, 0x50 + flag) == 1 and opened < 95, plate_one_colour_percent=opened)
        self.shot("files-kestrel-open")
        self.dbg(39, 0)
        self.e.run(20)

    # ---- the whole run ----
    def run_all(self):
        self.boot()
        self.dock()
        blob = self.blob()
        self.require("the ROM's station data is whole", blob["crc_ok"] and blob["ver"] == P.VER and blob["nroom"] == len(ROOMS),
                     size=blob["size"], rooms=blob["nroom"])
        self.measured["st_blob bytes"] = blob["size"]
        self.hangar()
        started = self.mailbox(16, 0, "Start the campaign (as its menu's first line does).")
        self.require("the campaign runs", started == 1 and self.dbg(33, 29) == 0)
        self.tap("B")
        self.e.run(40)
        s = self.st()
        self.require("B in the hangar walks into the hub", s["room"] == G.HUB and s["hidden"] == 1 and not self.sprites_on(), state=s)
        self.check("the game reads the same station data", self.dbg(40, 0) == blob["nent"] | blob["nroom"] << 16
                   and self.dbg(40, 6) == blob["size"] and self.dbg(40, 3) == blob["look0"] and self.dbg(40, 4) == blob["nfile"]
                   and self.dbg(33, 17) == 52)
        self.rooms(blob)
        self.crew(blob)
        self.looks(blob)
        self.files(blob)
        self.story(blob)
        # out again, as a player goes
        self.enter(G.OPS)
        self.e.run(60)
        self.key("B", 60)
        hub = self.st()["room"]
        self.e.run(60)
        self.key("B", 60)
        s = self.st()
        self.check("B leaves a room for the hub, and the hub for the hangar", hub == G.HUB and s["room"] == 0
                   and self.scalar("sg_state") == 2 and self.frame()["docked"] == 1, state=s)
        self.e.run(90)
        self.check("back in the hangar Payback's sprites stay off", self.st()["hidden"] == 1 and not self.sprites_on())
        self.shot("hangar-back")
        self.hangar_settings()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rom", type=Path)
    parser.add_argument("--elf", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--lenient-reach", action="store_true",
                        help="a place that no free ground reaches is told in the report, not failed (stand-in rooms)")
    args = parser.parse_args()
    if args.out.exists() and any(args.out.iterdir()):
        parser.error("--out must be new or empty")
    args.out.mkdir(parents=True, exist_ok=True)
    report = {"schema_version": 1, "rom_sha256": hashlib.sha256(args.rom.read_bytes()).hexdigest(),
              "elf_sha256": hashlib.sha256(args.elf.read_bytes()).hexdigest(),
              "method": "mGBA cold boot, positioned docking, real station buttons; the debug mailbox places the walker, "
                        "sets campaign state and reads conditions; rooms and words are read from the ROM's own st_blob",
              "full_campaign_playthrough": False}
    with Emu("gba", args.rom) as emu:
        emu.save_state = emu.load_state = forbid_savestates
        game = Station(emu, symbols(args.elf), args.out)
        game.lenient = args.lenient_reach
        try:
            game.run_all()
        except Exception as exc:
            game.check("station run completes", False, error=repr(exc))
            game.shot("failure")
        report.update(setup=game.setup, checks=game.checks, frame_rates=game.rates, measured=game.measured,
                      heard=sorted(game.heard_ids), no_free_ground_reaches=game.unreached, video_frames=emu.frames)
    report["passed"] = bool(report["checks"]) and all(item["passed"] for item in report["checks"])
    (args.out / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    failed = [item["name"] for item in report["checks"] if not item["passed"]]
    if game.unreached:
        print("no free ground reaches: " + "; ".join(game.unreached), flush=True)
    print("%d checks, %d failed%s" % (len(report["checks"]), len(failed), ": " + "; ".join(failed) if failed else ""), flush=True)
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
