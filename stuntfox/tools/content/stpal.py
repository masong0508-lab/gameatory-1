"""Fox Station's colours on the screen. Inside Payback the screen shows Payback's own palette, unchanged, so every colour
the station asks for (a room's scheme, a crew member's coat, a portrait, the sky) is drawn in the nearest colour that
palette has. The palette is read from the player's ROM when the game is built (mkpal.palette); it is never in this
repository. Without a ROM (the checks) a stand-in palette keeps the packing going, and its numbers mean nothing.

For a look at home: STATION_PALETTE=<file> names a JSON file {"pal": [[r, g, b] * 256]} (5 bits a channel) saved from
one's own ROM, and the previews (stgeo.py, stpeople.py, stfaces.py, stsky.py) then show the colours the screen will use.
"""
import json
import os


def standin():
    """A palette for when there is no ROM: 0 black, then a 6 x 6 x 6 cube and a grey ramp (5 bits a channel)."""
    pal = [(0, 0, 0)]
    for r in range(6):
        for g in range(6):
            for b in range(6):
                pal.append((r * 31 // 5, g * 31 // 5, b * 31 // 5))
    while len(pal) < 256:
        v = (len(pal) - 217) * 31 // 38
        pal.append((v, v, v))
    return pal


def preview_palette():
    """The palette the previews show: $STATION_PALETTE's, or None (the colours as asked for)."""
    path = os.environ.get('STATION_PALETTE')
    if not path:
        return None
    return [tuple(c) for c in json.load(open(path))['pal']]


class Nearest:
    """index = Nearest(pal)(r, g, b) for 8 bits a channel: the palette's nearest colour, by mkpal.py's own measure
    (colour 0 is never picked: it is the screen's backdrop). .rgb(r, g, b) gives that colour back, 8 bits a channel."""
    def __init__(self, pal):
        self.pal = [tuple(c) for c in pal]
        self.memo = {}

    def __call__(self, r, g, b):
        key = (r, g, b)
        i = self.memo.get(key)
        if i is None:
            r5, g5, b5 = r * 31 / 255, g * 31 / 255, b * 31 / 255
            i = min(range(1, 256), key=lambda k: 3 * (self.pal[k][0] - r5) ** 2 + 4 * (self.pal[k][1] - g5) ** 2 +
                    2 * (self.pal[k][2] - b5) ** 2)
            self.memo[key] = i
        return i

    def rgb(self, r, g, b):
        return tuple(c * 255 // 31 for c in self.pal[self(r, g, b)])


def shown(pal=None):
    """A function (r, g, b) -> (r, g, b) as a preview should show it: through the palette if there is one."""
    pal = pal or preview_palette()
    if not pal:
        return lambda r, g, b: (r, g, b)
    return Nearest(pal).rgb
