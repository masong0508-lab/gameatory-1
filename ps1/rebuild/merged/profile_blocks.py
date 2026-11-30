"""Collect the original-game boot and level block traces in one private simulation."""
import bisect
import ctypes
import os
import pickle
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path.cwd() / "t"))
from sim4 import Sim, EW
from unicorn import UC_HOOK_BLOCK
from unicorn.unicorn_py3.unicorn import uclib

FRAME_CYCLES = 280896
END_FRAME = 1500
RAM_BYTES = 0x1000000

os.environ.pop("RAM2M", None)
sim = Sim("out/f1.exe", "out/f1.iso", "out/bld_f1/payback.elf")
profiler = ctypes.CDLL(sys.argv[1])
profiler.trace.restype = ctypes.POINTER(ctypes.c_ubyte)
hook = ctypes.c_size_t()
result = uclib.uc_hook_add(sim.u._uch, ctypes.byref(hook), UC_HOOK_BLOCK, profiler.blocks,
                          None, ctypes.c_uint64(1), ctypes.c_uint64(0))
if result:
    raise RuntimeError(f"Cannot install coverage hook ({result})")

start = time.monotonic()
first_level = None
next_log = 0


def present(machine):
    global first_level, next_log
    frame = machine.r32(machine.sym["io_cyc"]) // FRAME_CYCLES
    if machine.r32(EW + 0x1e00) and first_level is None:
        first_level = frame
        print("Level", machine.r16(EW + 0x1d40), "at frame", frame, flush=True)
    profiler.set_scenario(int(first_level is not None))
    if frame >= next_log:
        print("Frame", frame, "seconds", round(time.monotonic() - start, 1), flush=True)
        next_log = frame + 100
    return frame >= END_FRAME


sim.cb = present
sim.run(count=30_000_000_000)
frame = sim.r32(sim.sym["io_cyc"]) // FRAME_CYCLES
if first_level is None or frame < END_FRAME:
    raise RuntimeError(f"Simulation ended at frame {frame}, level entered at {first_level}")

with Path("out/pr_f1/payback_P.map").open() as labels:
    pairs = sorted((int(host, 16), int(guest, 16))
                   for guest, host in (line.split() for line in labels))
hosts = [host for host, _ in pairs]
for level, suffix in ((0, "_boot"), (1, "")):
    bitmap = ctypes.string_at(profiler.trace(level), RAM_BYTES // 4)
    reached = set()
    for index, used in enumerate(bitmap):
        if used:
            slot = bisect.bisect_right(hosts, 0x80000000 + index * 4) - 1
            if slot >= 0 and pairs[slot][1]:
                reached.add(pairs[slot][1])
    with Path("out", f"touched_f1{suffix}.pkl").open("wb") as stream:
        pickle.dump(reached, stream)
    print("Guest labels", suffix, len(reached), flush=True)
