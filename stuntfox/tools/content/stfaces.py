"""The crew's faces: a portrait of each for the dialogue (48 x 48, in three moods) and for the crew files (64 x 64), drawn
here from shapes so that nothing but this text is kept in the repository. station.py packs them into st_blob in the
screen's colours (the nearest Payback's palette has: see stpal.py), and station.c draws them.

portraits() -> {who: {'talk': [calm, glad, grave], 'file': picture}}
    who       stwords.ROOK .. SABLE, FOX, VEX (the pilot and the pirate captain have a file picture; 'talk' may be [])
    picture   rows of (r, g, b), 8 bits a channel: 48 rows of 48 for the dialogue, 64 rows of 64 for the files; no holes
Flat colours (the screen has 232 of them and no blending), at most about 24 a picture.

THIS IS A STAND-IN: a plain face on the crew member's colour. The real portraits replace it.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stwords as W                    # noqa: E402

BACK = {W.ROOK: (30, 40, 90), W.PIP: (180, 80, 50), W.NOVA: (30, 50, 130), W.DUSTY: (120, 80, 50), W.QUILL: (40, 90, 50),
        W.JUNO: (170, 140, 50), W.KESTREL: (60, 60, 70), W.SABLE: (150, 130, 100), W.FOX: (200, 100, 30), W.VEX: (40, 10, 50)}
FUR = {W.ROOK: (210, 210, 210), W.PIP: (200, 160, 120), W.NOVA: (235, 220, 180), W.DUSTY: (210, 180, 130), W.QUILL: (225, 205, 175),
       W.JUNO: (180, 160, 140), W.KESTREL: (190, 120, 80), W.SABLE: (100, 70, 50), W.FOX: (235, 125, 45), W.VEX: (20, 20, 30)}


def face(who, n, mood):
    c = n / 2
    rows = []
    for y in range(n):
        row = []
        for x in range(n):
            dx, dy = (x + 0.5 - c) / (n * 0.34), (y + 0.5 - c * 1.05) / (n * 0.40)
            px = BACK[who]
            if dx * dx + dy * dy <= 1:
                px = FUR[who]
                ex, ey = abs(x + 0.5 - c) / n, (y + 0.5) / n
                if 0.10 < ex < 0.17 and 0.40 < ey < 0.47 + (0.02 if mood == 1 else 0):
                    px = (20, 16, 16)
                my = 0.70 + (-0.03 if mood == 1 else 0.03 if mood == 2 else 0) * (1 - 6 * ex)
                if ex < 0.12 and abs(ey - my) < 0.02:
                    px = (60, 30, 30)
            row.append(px)
        rows.append(row)
    return rows


def portraits():
    out = {}
    for who in BACK:
        talk = [] if who in (W.FOX, W.VEX) else [face(who, 48, m) for m in range(3)]
        out[who] = {'talk': talk, 'file': face(who, 64, 0)}
    return out
