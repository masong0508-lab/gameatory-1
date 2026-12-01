"""ROM-free tests for ARM/Thumb immediate provenance and re-entrant runs."""

from pathlib import Path
import subprocess
import tempfile
import unittest


TESTS = Path(__file__).resolve().parent
INTERP = TESTS.parent / "stage19" / "interp"


class InterpreterProvenanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="ps1-interp-provenance-")
        cls.addClassCleanup(temporary.cleanup)
        cls.harness = Path(temporary.name) / "interp_provenance"
        subprocess.run(
            ["cc", "-std=c99", "-O2", "-I", str(INTERP),
             str(TESTS / "interp_provenance.c"), "-o", str(cls.harness)],
            check=True,
        )

    def run_case(self, case):
        result = subprocess.run(
            [str(self.harness), case], capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_stock_rom_dispatch_and_opcode_fetch(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "stock-interpreter"
            subprocess.run(["cc", "-std=c99", "-O2", "-DB3_IP_CACHE",
                            "-I", str(INTERP), str(TESTS / "interp_provenance.c"),
                            "-o", str(binary)], check=True)
            subprocess.run([binary, "dispatch"], check=True, timeout=15)

    def test_fused_stock_interpreter(self):
        # Exercise the exact production run-loop inlining option, including
        # nested SWIs and cached ROM dispatch, not only the external step API.
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "fused-interpreter"
            subprocess.run(["cc", "-std=c99", "-O2", "-DB3_IP_CACHE", "-DB3_IP_LOOP",
                            "-I", str(INTERP), str(TESTS / "interp_provenance.c"),
                            "-o", str(binary)], check=True)
            for case in ("masks", "conditions", "writes", "nested", "dispatch"):
                with self.subTest(case=case):
                    subprocess.run([binary, case], check=True, timeout=15)

    def test_all_32768_live_masks_in_arm_and_thumb(self):
        self.run_case("masks")

    def test_all_conditions_and_register_lists(self):
        self.run_case("conditions")

    def test_region_folding_after_register_writes(self):
        self.run_case("writes")

    def test_nested_run_isolates_and_restores_provenance(self):
        self.run_case("nested")


if __name__ == "__main__":
    unittest.main()
