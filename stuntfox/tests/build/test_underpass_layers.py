"""Water elevation and distinct ground/deck textures for covered passages."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'tools'))
import amiga_classify as amiga
import mkworld


class CoveredPassages(unittest.TestCase):
    def test_water_elevation_crosses_full_bridge_without_flooding_dry_span(self):
        with patch.object(amiga, 'N', 6):
            flags, water = [0]*36, [0]*36
            flags[0] = amiga.WATER       # Zero is a valid elevation.
            for i in (6,12,18,24,30, 2, 4):
                flags[i] = amiga.DECK
            flags[5] = amiga.WATER
            water[5] = 384
            out = amiga.span_water_heights({'flags':flags,'water_top':water})
            self.assertEqual([out[i] for i in (6,12,18,24,30)], [0]*5)
            self.assertEqual(out[4],384)
            self.assertIsNone(out[2])

    def test_low_bridge_keeps_three_separate_surfaces(self):
        # An upper floor lies at street level above a road below. The native
        # authored road and upper tile are sampled separately by their polygons.
        with patch.object(mkworld, 'N', 1), patch.object(mkworld, 'tile_ok', return_value=True):
            class World:
                def column(self,unused):
                    return bytes(60)
            ctex,_,dtex = mkworld.tex_tables(World(), b'', [('ramp',-800,-800,1,1)], [], [0],
                    merge=True, decks={0:(-300,0,1,514,0,1)}, tiles={0:115})
            self.assertEqual(ctex,[115])
            self.assertEqual(dtex,[514])
            ctex,_,dtex = mkworld.tex_tables(World(), b'', [('ramp',-5000,-900,6,1)], [], [0],
                    merge=True, decks={0:(-300,0,1,514,0,1)}, tiles={0:mkworld.WATER_TILE})
            self.assertEqual(ctex,[mkworld.TEX_WATER])
            self.assertEqual(dtex,[514])

    def test_projected_edges_keep_existing_pixels_on_both_decks(self):
        src = Path(__file__).resolve().parents[2] / 'src'
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / 'edge'
            subprocess.run(['clang', '-DMERGE', '-Wno-ignored-attributes',
                            '-Wno-int-to-pointer-cast', '-Wno-pointer-to-int-cast',
                            '-O2', '-ffunction-sections', '-fdata-sections', '-I', str(src),
                            str(Path(__file__).with_name('deck_edge.c')), str(src / 'tex.c'),
                            '-Wl,--gc-sections', '-o', str(probe)], check=True)
            subprocess.run([str(probe)], check=True)
