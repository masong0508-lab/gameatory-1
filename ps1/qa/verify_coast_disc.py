#!/usr/bin/env python3
"""Check the disc's three game payloads and every music sample against the build inputs."""
import argparse
import hashlib
import json
import re
import struct
import subprocess
import wave
from pathlib import Path


def digest(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def check_files(iso, rom, worlds, exe):
    files = {}
    for name, source in (("ROM.BIN", rom), ("SF3M.BIN", worlds), ("PSX.EXE", exe)):
        data = subprocess.check_output(["isoinfo", "-i", str(iso), "-x", f"/{name};1"])
        if data != source.read_bytes():
            raise ValueError(f"The extracted {name} differs from its build input")
        if name == "SF3M.BIN" and struct.unpack_from("<4sI", data) != (b"SF3M", 11):
            raise ValueError("The map pack must have eleven worlds")
        files[name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    return files


def check_raw_iso(raw, iso):
    """Verify the payload of each Mode 2/Form 1 sector after the license/system area."""
    sectors, remainder = divmod(iso.stat().st_size, 2048)
    if remainder or sectors < 17:
        raise ValueError("Expected a complete, sector-aligned ISO")
    with raw.open("rb") as disc, iso.open("rb") as cooked:
        disc.seek(16 * 2352)
        cooked.seek(16 * 2048)
        for lba in range(16, sectors):
            sector = disc.read(2352)
            if len(sector) != 2352 or sector[15] != 2 or sector[24:2072] != cooked.read(2048):
                raise ValueError(f"Raw disc differs from the verified ISO at sector {lba}")
    return sectors - 16


def check_audio(cue, raw, radio):
    def lba(minute, second, frame):
        return (60 * int(minute) + int(second)) * 75 + int(frame)

    starts = {int(track): lba(m, s, f) for track, m, s, f in
              re.findall(r"TRACK (\d+) AUDIO\s+INDEX 00 (\d+):(\d+):(\d+)", cue)}
    if set(starts) != {2, 3, 4, 5}:
        raise ValueError("Expected four audio tracks after the game track")
    sectors = raw.stat().st_size // 2352
    tracks = []
    with raw.open("rb") as disc:
        for track, song in zip(range(2, 6), (0, 1, 2, 4)):
            with wave.open(str(radio / f"song-{song}.wav")) as wav:
                if wav.getparams()[:3] != (2, 2, 44100):
                    raise ValueError(f"Track {track} has incompatible audio")
                disc.seek(starts[track] * 2352)
                if disc.read(150 * 2352) != bytes(150 * 2352):
                    raise ValueError(f"Track {track} pregap differs")
                while samples := wav.readframes(65536):
                    if disc.read(len(samples)) != samples:
                        raise ValueError(f"Track {track} PCM differs")
                pad = starts.get(track + 1, sectors) * 2352 - disc.tell()
                if pad < 0 or pad >= 2352 or disc.read(pad) != bytes(pad):
                    raise ValueError(f"Track {track} length or sector padding differs")
                tracks.append({"track": track, "song": song, "stereo_frames": wav.getnframes(),
                               "pregap_sectors": 150, "padding_bytes": pad})
    return tracks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("cue", "iso", "rom", "worlds", "exe", "radio", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    cue = args.cue.read_text()
    match = re.search(r'^FILE "([^"]+)" BINARY$', cue, re.M)
    if not match:
        raise ValueError("Expected a raw BIN in the supplied CUE")
    raw = args.cue.parent / match[1]
    files = check_files(args.iso, args.rom, args.worlds, args.exe)
    sectors = check_raw_iso(raw, args.iso)
    tracks = check_audio(cue, raw, args.radio)
    report = {"iso_members": files, "audio_tracks": tracks, "cue_sha256": digest(args.cue),
              "verified_raw_iso_sectors": sectors, "bin_sha256": digest(raw), "raw_bytes": raw.stat().st_size}
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print("All three ISO members, four PCM tracks, pregaps and padding match.")


if __name__ == "__main__":
    main()
