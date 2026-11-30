import pathlib
import subprocess
import tempfile
import unittest


class SegmentGeometry(unittest.TestCase):
    def test_game_projectile_against_city_geometry(self):
        here = pathlib.Path(__file__).resolve().parent
        src = here.parents[1] / 'src'
        with tempfile.TemporaryDirectory() as td:
            probe = pathlib.Path(td) / 'probe'
            subprocess.run(['cc', '-std=c99', '-DMERGE', '-O2', '-ffunction-sections', '-fdata-sections',
                            '-Wno-int-to-pointer-cast', '-Wno-pointer-to-int-cast', '-I', str(src),
                            str(here / 'shot_segments.c'), str(src / 'spacegame.c'), str(src / 'world.c'),
                            '-Wl,--gc-sections', '-o', str(probe)], check=True)
            run = subprocess.run([str(probe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)

    def test_game_projectiles_against_flying_targets(self):
        here = pathlib.Path(__file__).resolve().parent
        src = here.parents[1] / 'src'
        with tempfile.TemporaryDirectory() as td:
            probe = pathlib.Path(td) / 'flight_hits'
            subprocess.run(['cc', '-std=c99', '-DMERGE', '-O2', '-ffunction-sections', '-fdata-sections',
                            '-Wno-int-to-pointer-cast', '-Wno-pointer-to-int-cast', '-I', str(src),
                            str(here / 'flight_hits.c'), str(src / 'fx.c'), str(src / 'world.c'),
                            '-Wl,--gc-sections', '-o', str(probe)], check=True)
            run = subprocess.run([str(probe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
