"""Automatic retrieval policy through the real walker and ragdoll state machines."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = os.environ.get("HOSTCC") or shutil.which("gcc") or shutil.which("clang")
        if not cc:
            raise RuntimeError("retrieval tests require a host C compiler")
        cls.tmp = tempfile.TemporaryDirectory(prefix="stuntfox-retrieval-")
        cls.addClassCleanup(cls.tmp.cleanup)
        folder = Path(cls.tmp.name)
        spec = importlib.util.spec_from_file_location("retrieval_assets", ROOT / "tools/mkassets.py")
        assets = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(assets)
        tables = folder / "tables.c"
        assets.main(str(tables))
        cls.binaries = {}
        for kind in ("walk", "rag"):
            exe = folder / kind
            command = [cc, "-std=c11", "-O1", "-g", "-fwrapv",
                       "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
                       "-Wno-int-to-pointer-cast", "-I" + str(ROOT / "src"),
                       "-fsanitize=address,undefined", "-fno-sanitize=shift-base",
                       "-fno-sanitize-recover=all",
                       str(Path(__file__).with_name(kind + "_retrieval_host.c")),
                       str(ROOT / "src/fx.c"), str(tables), "-o", str(exe)]
            if kind == "walk":
                command.append(str(ROOT / "src/space.c"))
            result = subprocess.run(command, capture_output=True, text=True)
            if result.returncode:
                raise RuntimeError(result.stdout + result.stderr)
            cls.binaries[kind] = exe

    def run_case(self, kind, case):
        result = subprocess.run([str(self.binaries[kind]), case], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_timed_float_rescue_and_reenable(self):
        self.run_case("walk", "timed")

    def test_distant_arwing_rescue(self):
        self.run_case("walk", "distant")

    def test_turning_off_cancels_pending_automatic_pickup(self):
        self.run_case("walk", "cancel")

    def test_manual_pickup_and_natural_fall_remain_available(self):
        self.run_case("walk", "manual")

    def test_player_ragdoll_lifetime_and_npc_cleanup(self):
        self.run_case("rag", "lifetime")

    def test_ragdoll_natural_settling_and_explicit_rise(self):
        self.run_case("rag", "settle")

    def test_walker_and_empty_arwing_wrap_all_directions(self):
        self.run_case("walk", "wrap")

    def test_arwing_pickup_uses_nearest_image_at_map_seam(self):
        self.run_case("walk", "seam")

    def test_owned_ragdoll_wrap_preserves_every_joint(self):
        self.run_case("rag", "wrap")

    def test_camera_obstacle_correction_stays_in_the_local_map_image(self):
        self.run_case("walk", "camera")

    def test_all_authored_moons_and_seam_moon_render_at_the_collision_center(self):
        self.run_case("walk", "moon_render")

    def test_rings_posts_and_rocks_render_at_their_reachable_positions(self):
        self.run_case("walk", "prop_render")


if __name__ == "__main__":
    unittest.main()
