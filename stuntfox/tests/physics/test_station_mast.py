import importlib.util
import pathlib
import subprocess
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]


class StationMast(unittest.TestCase):
    def test_boost_against_mast_and_real_docking(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = pathlib.Path(tmp)
            spec = importlib.util.spec_from_file_location('assets', ROOT / 'tools/mkassets.py')
            assets = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(assets)
            tables = tmp / 'tables.c'
            assets.main(str(tables))
            exe = tmp / 'mast'
            sources = ['ship.c', 'physics.c', 'fx.c', 'world.c', 'loops.c', 'draw2d.c']
            subprocess.run(['cc', '-std=c99', '-O2', '-DMERGE', '-fwrapv', '-ffunction-sections',
                            '-fdata-sections', '-Wno-int-to-pointer-cast', '-Wno-pointer-to-int-cast',
                            '-I', str(ROOT / 'src'), str(pathlib.Path(__file__).with_name('station_mast_host.c')),
                            *(str(ROOT / 'src' / s) for s in sources), str(tables), '-Wl,--gc-sections',
                            '-o', str(exe)], check=True)
            run = subprocess.run([str(exe)], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
