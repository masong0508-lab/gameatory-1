"""Production merge.c recovery decisions with synthetic Payback player records."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

SRC = Path(__file__).resolve().parents[2] / "src"


def function(source, signature):
    start = source.index(signature)
    opening = source.index("{", start)
    end, depth = opening + 1, 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


class MergeRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cc = os.environ.get("HOSTCC") or shutil.which("gcc") or shutil.which("clang")
        if not cc:
            raise RuntimeError("retrieval tests need a host C compiler")
        cls.tmp = tempfile.TemporaryDirectory(prefix="stuntfox-merge-retrieval-")
        cls.addClassCleanup(cls.tmp.cleanup)
        folder = Path(cls.tmp.name)
        # The override permits the same behavioral tests against a saved
        # pre-fix source for a reproducible regression check.
        source = Path(os.environ.get("MERGE_RETRIEVAL_SOURCE", SRC / "merge.c")).read_text()
        signatures = ("static void bail_stop(void)", "static void bail_retrieve(void)",
                      "static void bail_frame(", "static void choose_mode(")
        body = "\n\n".join(function(source, signature) for signature in signatures)
        fixture = Path(__file__).with_name("merge_retrieval_host.c").read_text()
        fixture = fixture.replace("PAYBACK_ENTITY_FIELDS", "\n".join(re.findall(r"^#define E_.*", source, re.M)))
        fixture = fixture.replace("PRODUCTION_RETRIEVAL_FUNCTIONS", body)
        host = folder / "merge_retrieval.c"
        host.write_text(fixture)
        cls.binary = folder / "merge_retrieval"
        command = [cc, "-std=c11", "-O1", "-g", "-fwrapv",
                   "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
                   "-fsanitize=address,undefined", "-fno-sanitize=shift-base",
                   "-fno-sanitize-recover=all", "-I" + str(SRC),
                   str(host), str(SRC / "fx.c"), "-o", str(cls.binary)]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)

    def run_case(self, case):
        result = subprocess.run([str(self.binary), case], capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_ground_timeout_and_get_up_obey_retrieval_setting(self):
        self.run_case("ground")

    def test_wet_player_and_hidden_shadow_remain_safe(self):
        self.run_case("water")

    def test_manual_dry_wet_and_space_retrieval_remain_usable(self):
        self.run_case("manual")

    def test_failed_car_exit_waits_for_manual_retrieval_when_off(self):
        self.run_case("failed_exit")

    def test_off_cancels_an_already_started_automatic_get_up(self):
        self.run_case("pending_rise")

    def test_flooded_car_ejection_respects_off_and_manual_override(self):
        self.run_case("flooded_car")

    def test_death_and_respawn_still_own_the_player_record(self):
        self.run_case("death")

    def test_shore_towing_can_cross_the_seam_without_a_long_jump(self):
        self.run_case("seam_shore")


if __name__ == "__main__":
    unittest.main()
