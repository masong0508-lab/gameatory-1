"""The people aboard Fox Station as models: each crew member and the pilot in their own shape, colours and stance, in the
model format the renderer reads. station.py packs them into st_blob; stationdraw.c draws them (nothing of the city's
pedestrian models is used in the station).

figures() -> {who: {'scale': 256, 'palette': {slot: (rgb at level 0, 1, 2, 3)}, 'poses': [[part, ...], ...]}}
    who       a crew number (stwords.ROOK .. SABLE) or stwords.FOX
    scale     256 = the size of the city's people (the station then draws everybody 1.5 times that); a small crew member less
    palette   the figure's own 16 colour slots at the renderer's four light levels (see stgeo.py: tops 3, faces toward +x
              2, toward -x, +z and -z 1, undersides 0), 8 bits a channel; slots left out are stgeo.STD's
    poses     crew: one stance. The pilot: three (standing, and the two halves of his stride)
    part      (vertices, faces): at most 56 vertices (x, y, z) in whole units; a face is (n, slot, flags, [indices], normal)
              with 3..6 corners and a unit normal. At most 3 parts and 70 faces a pose
The frame: feet on y = 0, x to the figure's left... right as seen from behind, the face looks along +z; a person of the
city is 236 high with shoulders 64 wide (the head 30 wide).

THIS IS A STAND-IN: one box figure for everybody, told apart by the coat's colour. The real figures replace it.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import stwords as W                    # noqa: E402
from stgeo import ramp                 # noqa: E402

LEGS, SHOES, FUR, COAT, DARK = 0, 1, 9, 11, 2
COATS = {W.ROOK: (40, 50, 110), W.PIP: (220, 80, 60), W.NOVA: (40, 70, 170), W.DUSTY: (140, 90, 50), W.QUILL: (50, 110, 60),
         W.JUNO: (220, 180, 60), W.KESTREL: (50, 50, 60), W.SABLE: (210, 190, 150), W.FOX: (230, 120, 30)}
FURS = {W.ROOK: (200, 200, 200), W.PIP: (190, 150, 110), W.NOVA: (230, 210, 170), W.DUSTY: (200, 170, 120), W.QUILL: (220, 200, 170),
        W.JUNO: (170, 150, 130), W.KESTREL: (180, 110, 70), W.SABLE: (90, 60, 40), W.FOX: (230, 120, 40)}


class Fig:
    def __init__(self):
        self.parts = [([], [])]

    def box(self, x0, x1, y0, y1, z0, z1, slot, bottom=False):
        if len(self.parts[-1][0]) + 8 > 56:
            self.parts.append(([], []))
        vs, fs = self.parts[-1]
        b = len(vs)
        vs.extend(((x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0), (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)))
        a = list(range(b, b + 8))
        fs.append((4, slot, 0, [a[3], a[2], a[6], a[7]], (0, 1, 0)))
        fs.append((4, slot, 0, [a[0], a[1], a[2], a[3]], (0, 0, -1)))
        fs.append((4, slot, 0, [a[5], a[4], a[7], a[6]], (0, 0, 1)))
        fs.append((4, slot, 0, [a[0], a[3], a[7], a[4]], (-1, 0, 0)))
        fs.append((4, slot, 0, [a[1], a[5], a[6], a[2]], (1, 0, 0)))
        if bottom:
            fs.append((4, slot, 0, [a[0], a[4], a[5], a[1]], (0, -1, 0)))


def stand_in(step=0):
    f = Fig()
    f.box(-22, -4, 0, 100, -10 + step, 10 + step, LEGS)
    f.box(4, 22, 0, 100, -10 - step, 10 - step, LEGS)
    f.box(-30, 30, 100, 180, -14, 14, COAT)
    f.box(-42, -30, 104, 178, -9 - step, 9 - step, COAT)
    f.box(30, 42, 104, 178, -9 + step, 9 + step, COAT)
    f.box(-15, 15, 184, 226, -14, 16, FUR, bottom=True)
    f.box(-9, -3, 206, 212, 16, 17, DARK)
    f.box(3, 9, 206, 212, 16, 17, DARK)
    return f.parts


def figures():
    out = {}
    for who in COATS:
        pal = {LEGS: ramp((60, 70, 100)), SHOES: ramp((30, 30, 36)), FUR: ramp(FURS[who]), COAT: ramp(COATS[who]), DARK: ramp((24, 20, 20))}
        poses = [stand_in(0)] + ([stand_in(18), stand_in(-18)] if who == W.FOX else [])
        out[who] = {'scale': 256, 'palette': pal, 'poses': poses}
    return out
