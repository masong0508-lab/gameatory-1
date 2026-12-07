#!/usr/bin/env python3
"""Build the Star-FlyBack integrated STAR COAST disc from an owner's European GBA ROM."""
import argparse
import hashlib
import importlib.util
import os
import pickle
import re
import shutil
import subprocess
import sys
import tempfile
import tarfile
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
BUNDLED = (PACKAGE / "sources.sha256").is_file()
SOURCE = PACKAGE / "source" if BUNDLED else PACKAGE.parents[2]
LEGACY_REV = "d02652abe643a8be4a38e5eda278b10ae12d0eb5"
ROM_SHA256 = "c2705bbcc193dc872ac481ea9c98c8f96ebee0dbcbbe44322226f0eff60665f1"
TOOLS = ("bash", "sh", "patch", "clang", "ld.lld", "llvm-objcopy", "llvm-nm",
         "llvm-readelf", "llvm-link", "llvm-dis", "llvm-objdump", "llvm-extract", "opt", "genisoimage",
         "isoinfo", "ffmpeg", "sha256sum")
SEEDS = ("cov_L3.pkl", "rank_S0.pkl", "rank_B.pkl", "rank_S.pkl")
PYTHON = sys.executable


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_rom(path):
    if not path.is_file() or path.stat().st_size != 8388608 or checksum(path) != ROM_SHA256:
        raise ValueError("Supply the untouched 8 MiB European Payback GBA image. SHA-256 " + ROM_SHA256)


def preflight():
    if sys.version_info < (3, 11):
        raise ValueError("Use Python 3.11 or newer")
    missing = [name for name in TOOLS if not shutil.which(name)]
    if missing:
        raise ValueError("Missing programs: " + ", ".join(missing))
    modules = [name for name in ("unicorn", "numpy", "PIL") if not importlib.util.find_spec(name)]
    if modules:
        raise ValueError("Missing Python packages: " + ", ".join(modules))
    for target in ("armv4t-none-eabi", "mipsel-none-elf"):
        subprocess.run(["clang", "--target=" + target, "-ffreestanding", "-x", "c", "-c", "-",
                        "-o", os.devnull], input=b"int target_check(void){return 1;}", check=True)
    if BUNDLED:
        for line in (PACKAGE / "sources.sha256").read_text().splitlines():
            digest, name = line.split("  ", 1)
            if checksum(PACKAGE / name) != digest:
                raise ValueError("Source checksum mismatch: " + name)
        subprocess.run([PYTHON, PACKAGE / "legacy/ps1/tools/prepare.py", "--check"], check=True)
    subprocess.run([PYTHON, SOURCE / "ps1/tools/prepare.py", "--check"], check=True)
    print("Source manifest and ARM/MIPS compiler preflight passed.", flush=True)


def export_project(project):
    if BUNDLED:
        shutil.copytree(SOURCE, project)
        return
    names = subprocess.check_output(["git", "-C", SOURCE, "ls-files", "-z", "--",
                                     "stuntfox", "payback-mod", "ps1"])
    for name in names.split(b"\0"):
        if name:
            path = Path(os.fsdecode(name))
            dest = project / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SOURCE / path, dest)


def legacy_source(work):
    if BUNDLED:
        return PACKAGE / "legacy"
    destination = work / "simulator-source"
    destination.mkdir()
    # Original-game tracing uses the pre-B3 simulator before native buffers
    # displaced its virtual cold-code window. Export the pinned tracked inputs.
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "-C", SOURCE, "archive", LEGACY_REV, "--", "ps1"],
                       stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive) as files:
            files.extractall(destination, filter="data")
    return destination


def build(work, rom, seeds, amiga, scratchpad_registers=False, ext_pages="8", play_weights=None, level_pages=None, load_pages=None,
          space_pages=None, flight_pages=None):
    logs = work / "logs"
    logs.mkdir()
    current, legacy = work / "b3", work / "simulator"
    project = work / "game"
    native = work / "native"
    merged = work / "merged.gba"
    disc = work / "disc"
    audio = work / "radio"
    disc.mkdir()
    audio.mkdir()
    env = os.environ.copy()
    # The source scripts launch python3 by name, sometimes with -I. Preserve
    # this Python interpreter's installed packages in those child processes.
    env["PATH"] = str(Path(PYTHON).parent) + os.pathsep + env["PATH"]
    env.update(PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1",
               ROM=str(rom), ORIG=str(rom), SURV="", REPO=str(project))
    number = 0

    def run(label, command, cwd=work, **updates):
        nonlocal number
        number += 1
        log = logs / f"{number:02d}-{label}.log"
        print(f"[{number}] {label}", flush=True)
        with log.open("w") as output:
            result = subprocess.run([str(x) for x in command], stdout=output, stderr=subprocess.STDOUT,
                                    cwd=cwd, env=env | {k: str(v) for k, v in updates.items()})
        if result.returncode:
            with log.open("rb") as stream:
                stream.seek(max(0, log.stat().st_size - 3000))
                print(stream.read().decode(errors="replace"), file=sys.stderr)
            raise ValueError(f"{label} exited {result.returncode}. See logs/{log.name}")

    run("prepare-b3", [PYTHON, SOURCE / "ps1/tools/prepare.py", "--output", current])
    export_project(project)
    gba_args = [PYTHON, project / "stuntfox/build.py", rom, "--merge", "--no-remixes", "-o", merged]
    if amiga:
        gba_args.extend(["--amiga", amiga])
    run("merge-gba", gba_args, project)
    if merged.stat().st_size != 16777216:
        raise ValueError("Expected a 16 MiB merged GBA file")
    gba_build = project / "stuntfox/build"
    elf = gba_build / "merge/stuntfox-merge.elf"
    out = current / "out"
    (out / "maps").mkdir()
    for n in range(11):
        run(f"world-{n}", [PYTHON, "-I", "tools7/dumpworld.py", "--rom", merged, "--elf", elf,
                           "--repo", project, "--map", n, "--out", f"out/maps/world{n}"], current)
    run("world-pack", [PYTHON, "-I", "tools7/mkmaps7.py", "out/maps", elf, merged, "out/sf3m"], current)
    shutil.copyfile(out / "sf3m/SF3M.BIN", out / "SF3M.BIN")
    run("verify-linked-worlds", [PYTHON, project / "ps1/qa/verify_coast_worlds.py", "--source", project,
                                  "--rom", merged, "--elf", elf, "--pack", out / "SF3M.BIN",
                                  "--output", work / "geometry-verification.json"])
    if seeds is None:
        run("prepare-simulator", [PYTHON, legacy_source(work) / "ps1/tools/prepare.py", "--output", legacy])
        shutil.copyfile(out / "SF3M.BIN", legacy / "out/SF3M.BIN")
        track = SOURCE / "ps1/rebuild/track_b_regenerate.sh"
        for step in ("b0", "b1", "b2", "b3", "b4", "b5", "b6", "b8"):
            run("original-" + step, ["bash", track, legacy, step])
        profiler = work / "profile_blocks.so"
        run("compile-profiler", ["clang", "-O2", "-shared", "-fPIC", PACKAGE / "profile_blocks.c",
                                 "-o", profiler])
        run("profile-boot-and-level", [PYTHON, PACKAGE / "profile_blocks.py", profiler], legacy)
        seeds = legacy / "out"
        for source, name, extra in (("touched_f1.pkl", "rank_S0.pkl", {}),
                                    ("touched_f1_boot.pkl", "rank_B.pkl", {}),
                                    ("touched_f1.pkl", "rank_S.pkl", {"EXTRA_TOUCH":"tools7/extra_touch.txt"})):
            run("rank-" + name, [PYTHON, "t/mkrank.py", "out/" + source, "out/pr_f1", "out/" + name],
                legacy, **extra)
    run("translate-merged", ["bash", "tools12/translate_msb.sh", current], current, ROM=merged, SEED=seeds,
        **({"PLAY_WEIGHTS": Path(play_weights).resolve()} if play_weights else {}))
    # SFNAT_OV=1: flying, space and Fox Station run as native code sets that take turns in one slot and load from OVL.BIN
    # (merged/README.md, B3 phase 4); without them those modes run interpreted (about 1 picture a second flying at stock),
    # and the space and flight blocks below are never read.
    run("native-code", [PYTHON, current / "merged/natbuild.py", project / "stuntfox", gba_build, native],
        SFNAT_PROFILE="b3", SFNAT_STOCK_FX="1", SFNAT_GTECAM="1", SFNAT_FASTWALL="1", SFNAT_FASTSPAN="1", SFNAT_OV="1",
        SFNAT_NOSPAD="1" if scratchpad_registers else "0")
    with (out / "pr_lb/meta_P.pkl").open("rb") as f:
        cold_host = int(pickle.load(f)["cold"]["start"])
    run("native-placement", [PYTHON, current / "merged/place.py", native, hex(cold_host),
                             native / "ps1_native.ld", native / "sfnat_place.h"], SFNAT_EXT_PAGES=ext_pages, SFNAT_SCALAR_SETS="512",
        SFNAT_OV="1")
    flags = "-DMERGED_NATIVE -DB3_BOOT_CACHE -DB3_SPU_CACHE -DB3_SPU_CDDA_ONLY -DB3_KEY_EDGES -DB3_AUDIO_ORIGINALS"
    if scratchpad_registers:
        flags += " -DB3_SCRATCH_REGS"
    blocks = {}
    if level_pages:
        blocks["LVLIST"] = Path(level_pages).resolve()
    if load_pages:
        blocks["LDLIST"] = Path(load_pages).resolve()
    if space_pages:
        blocks["SPLIST"] = Path(space_pages).resolve()
    if flight_pages:
        blocks["FLLIST"] = Path(flight_pages).resolve()
    run("physical-iso", ["bash", "tools12/build_msb.sh", "starflyback_coast", flags], current,
        ROM=merged, SFNAT=native, KPLAN="0", B3_STOCK="1", **blocks)
    tracks = []
    for song in (0, 1, 2, 4):
        path = audio / f"song-{song}.wav"
        run(f"radio-{song}", [PYTHON, project / "stuntfox/tools/music/render.py", rom, song, path,
                              "--flavour", "payback", "--game-pitch", "--interp", "nearest", "--stereo", "0"])
        tracks.extend(["--track", path])
    name = disc / "Star-FlyBack-Coast"
    run("package-disc", [PYTHON, "tools7/mkdisc2.py", "--region", "U", "--iso", out / "starflyback_coast.iso",
                         "--out", name, *tracks], current)
    cue = name.with_suffix(".cue")
    if len(re.findall(r"^\s*TRACK\s+\d+\s+AUDIO\s*$", cue.read_text(), re.M)) != 4:
        raise ValueError("Expected four CD audio tracks")
    run("verify-disc", [PYTHON, project / "ps1/stage5/discpack/verify_disc.py", cue], disc)
    run("verify-disc-inputs", [PYTHON, project / "ps1/qa/verify_coast_disc.py", "--cue", cue,
                              "--iso", out / "starflyback_coast.iso", "--rom", merged,
                              "--worlds", out / "SF3M.BIN", "--exe", out / "starflyback_coast.exe",
                              "--radio", audio, "--output", work / "disc-verification.json"])
    print("The CUE/BIN passed sector, file and audio verification.", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true", help="verify source hashes, Python packages and toolchain")
    p.add_argument("--rom", type=Path, help="original European Payback GBA ROM")
    p.add_argument("--out", type=Path, help="new private build directory to create")
    p.add_argument("--seeds", type=Path, help="optional trusted owner's folder of original-guest simulation seeds")
    p.add_argument("--amiga", type=Path, help="optional owner's Amiga Payback folder containing maps/")
    p.add_argument("--play-weights", type=Path,
                   help="optional private play profile of the merged game (guest address -> executions in a level): "
                        "translated code a level really runs is laid out first")
    p.add_argument("--level-pages", type=Path,
                   help="optional private list of the ROM pages a level reads in play, coldest first (hex page numbers): "
                        "LEVEL.BIN, read in one go when the level clock starts instead of a disc seek per page in play")
    p.add_argument("--load-pages", type=Path,
                   help="optional private list of the ROM pages the level loader reads, in the order of its first reads: "
                        "LOAD.BIN, read when the load begins (the wait before a level)")
    p.add_argument("--space-pages", type=Path,
                   help="optional private list of the ROM pages space reads, coldest first: SPACE.BIN, read in one go when "
                        "the game reaches space")
    p.add_argument("--flight-pages", type=Path,
                   help="optional private list of the ROM pages flying over the city reads, coldest first: FLIGHT.BIN, read "
                        "in one go when a flight starts (boarding the Arwing in a city) and when it comes down from space")
    p.add_argument("--ext-pages", default="8",
                   help="extra ROM page frames below native code: 0..52 in steps of 4, or auto (as many as fit, up to 44); "
                        "each 4 frames keep one 16 KiB group of translated code interpreted. The stock-speed test discs use 8, "
                        "which leaves every cold group loadable")
    p.add_argument("--scratchpad-registers", action="store_true",
                   help="build the stock-speed preview using PS1 CPU scratchpad for guest registers")
    a = p.parse_args()
    if not a.check and (a.rom is None or a.out is None):
        p.error("provide --rom and --out, or use --check")
    rom = a.rom.resolve() if a.rom else None
    if rom:
        check_rom(rom)
    seeds = a.seeds.resolve() if a.seeds else None
    if seeds and not all((seeds / f).is_file() for f in SEEDS):
        raise ValueError("Seed folder needs " + ", ".join(SEEDS))
    amiga = a.amiga.resolve() if a.amiga else None
    if amiga and not (amiga / "maps").is_dir():
        raise ValueError("Amiga folder must contain maps/")
    for pages in (a.level_pages, a.load_pages, a.space_pages, a.flight_pages):
        if pages and not pages.is_file():
            raise ValueError(f"Page list not found: {pages}")
    preflight()
    if a.check:
        return
    root = a.out.resolve()
    if root == SOURCE or SOURCE in root.parents or root == PACKAGE or PACKAGE in root.parents:
        raise ValueError("Choose an output directory outside the project and source package")
    root.mkdir(parents=True, exist_ok=False, mode=0o700)
    # Some upstream link commands use shell word splitting. Keep their
    # working paths space-free even when the user's private directory is not.
    with tempfile.TemporaryDirectory(prefix="starflyback-", dir="/tmp") as tmp:
        work = Path(tmp) / "private"
        work.symlink_to(root, target_is_directory=True)
        build(work, rom, seeds, amiga, a.scratchpad_registers, a.ext_pages, a.play_weights, a.level_pages, a.load_pages,
              a.space_pages, a.flight_pages)
    print(root / "disc/Star-FlyBack-Coast.cue")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.CalledProcessError) as e:
        sys.exit(str(e))
