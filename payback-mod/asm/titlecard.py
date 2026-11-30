"""Generate the stadium title from the project's artwork and HUD lettering."""
from pathlib import Path
import sys

from mkassets import FONT
from mklogo import title_card


def write_card(output):
    pixels, _ = title_card()
    for y, credit in ((122, 'PAYBACK BY APEX DESIGNS'), (134, 'PUBLISHED BY ZOO DIGITAL PUBLISHING')):
        x0 = (240 - (len(credit) * 6 - 1)) // 2
        for i, char in enumerate(credit):
            for dy, row in enumerate(FONT.get(char, ())):
                for dx, bit in enumerate(row):
                    if bit == '1':
                        pixels[(y + dy) * 240 + x0 + i * 6 + dx] = 0x5ad6
    values = ',\n'.join(','.join(map(str, pixels[i:i + 240])) for i in range(0, len(pixels), 240))
    # The title player copies two pixels per 32-bit ROM read.
    output.write_text('const unsigned short sf_title_card[38400] __attribute__((aligned(4))) = {\n'
                      + values + '\n};\n')


if __name__ == '__main__':
    write_card(Path(sys.argv[1]))
