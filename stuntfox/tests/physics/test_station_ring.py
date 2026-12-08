import importlib.util
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


class StationRing(unittest.TestCase):
    def test_ring_and_spokes_are_solid_and_the_medal_is_clear_of_the_beacon(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            spec = importlib.util.spec_from_file_location('assets', ROOT / 'tools/mkassets.py')
            assets = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(assets)
            tables = tmp / 'tables.c'
            assets.main(str(tables))
            exe = tmp / 'ring'
            sources = ['ship.c', 'physics.c', 'fx.c', 'world.c', 'loops.c', 'draw2d.c']
            subprocess.run(['cc', '-std=c99', '-O2', '-DMERGE', '-fwrapv', '-ffunction-sections',
                            '-fdata-sections', '-Wno-int-to-pointer-cast', '-Wno-pointer-to-int-cast',
                            '-I', str(ROOT / 'src'), str(pathlib.Path(__file__).with_name('station_ring_host.c')),
                            *(str(ROOT / 'src' / s) for s in sources), str(tables), '-Wl,--gc-sections', '-lm',
                            '-o', str(exe)], check=True)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()
