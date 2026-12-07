"""ps1/merged/delayslot.py: clang's filled MIPS-I delay slots made safe for the R3000's load delay (ROM-free).

fix() runs on assembly text alone; check() needs llvm-objdump and clang with the MIPS target (the build's own toolchain) and is skipped
without them."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PS1 = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('ps1_delayslot', PS1 / 'merged/delayslot.py')
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)


def body(text):
    """the instructions of the fixed text, as (mnemonic, operands) with whitespace squeezed"""
    out = []
    for line in text.split('\n'):
        m = ds.INS.match(line)
        if m and not line.strip().startswith(('.', '#')) and not line.strip().endswith(':'):
            out.append((m.group(1), ' '.join((m.group(2) or '').split())))
    return out


def fn(*lines):
    return '\n'.join(['\t.text', '\t.ent\tf', 'f:'] + ['\t' + l for l in lines] + ['\t.end\tf', ''])


class FixTests(unittest.TestCase):
    def test_a_load_in_a_slot_goes_back_above_its_branch(self):
        text, st = ds.fix(fn('addiu\t$3, $4, 1', 'jr\t$ra', 'lw\t$2, 0($4)'))
        self.assertEqual(body(text), [('addiu', '$3, $4, 1'), ('lw', '$2, 0($4)'), ('jr', '$ra'), ('nop', '')])
        self.assertEqual((st['slots'], st['filled'], st['loads_moved']), (1, 0, 1))

    def test_a_moved_load_keeps_its_distance_from_the_branch_that_reads_it(self):
        text, st = ds.fix(fn('bnez\t$2, $BB0_2', 'lw\t$2, 0($4)', '$BB0_2:', 'jr\t$ra', 'nop'))
        self.assertEqual(body(text)[:4], [('lw', '$2, 0($4)'), ('nop', ''), ('bnez', '$2, $BB0_2'), ('nop', '')])
        self.assertEqual(st['nops_added'], 1)

    def test_a_nop_between_a_load_and_a_branch_that_does_not_read_it_goes(self):
        text, st = ds.fix(fn('lw\t$2, 0($4)', 'nop', 'beqz\t$5, $BB0_2', 'addiu\t$3, $3, 1', '$BB0_2:', 'jr\t$ra', 'nop'))
        self.assertEqual(body(text)[:3], [('lw', '$2, 0($4)'), ('beqz', '$5, $BB0_2'), ('addiu', '$3, $3, 1')])
        self.assertEqual(st['nops_dropped'], 1)

    def test_the_nop_stays_when_the_branch_reads_the_loaded_register(self):
        text, st = ds.fix(fn('lw\t$2, 0($4)', 'nop', 'beqz\t$2, $BB0_2', 'addiu\t$3, $3, 1', '$BB0_2:', 'jr\t$ra', 'nop'))
        self.assertEqual(body(text)[:3], [('lw', '$2, 0($4)'), ('nop', ''), ('beqz', '$2, $BB0_2')])
        self.assertEqual(st['nops_dropped'], 0)

    def test_hand_written_assembly_is_left_alone(self):
        src = fn('#APP', 'jr\t$26', 'lw\t$2, 4($26)', '#NO_APP', 'jr\t$ra', 'nop')
        text, st = ds.fix(src)
        self.assertEqual(body(text), body(src))
        self.assertEqual(st['loads_moved'], 0)

    def test_a_load_naming_ra_in_a_linking_branch_slot_stops_the_build(self):
        with self.assertRaises(SystemExit):
            ds.fix(fn('jal\tg', 'lw\t$ra, 0($sp)'))


@unittest.skipUnless(shutil.which('clang') and shutil.which('llvm-objdump'), 'needs clang and llvm-objdump with the MIPS target')
class CheckTests(unittest.TestCase):
    def obj(self, asm):
        d = tempfile.mkdtemp()
        s, o = os.path.join(d, 'a.s'), os.path.join(d, 'a.o')
        Path(s).write_text('\t.set\tnoreorder\n\t.text\n' + asm + '\n')
        subprocess.run(['clang', '--target=mipsel-none-elf', '-march=mips1', '-c', s, '-o', o], check=True, capture_output=True)
        return o

    def test_a_load_in_a_slot_is_reported(self):
        st, bad = ds.check(self.obj('jr $ra\nlw $2, 0($4)\nnop'))
        self.assertEqual(len(bad), 1)
        self.assertIn('delay slot of jr', bad[0])

    def test_a_read_right_after_a_load_is_reported(self):
        st, bad = ds.check(self.obj('lw $2, 0($4)\naddiu $3, $2, 1\njr $ra\nnop'))
        self.assertEqual(len(bad), 1)
        self.assertIn('reads the register', bad[0])

    def test_an_instruction_objdump_cannot_name_fills_its_slot(self):
        # an exception return: jr k0 with rfe in its slot (llvm-objdump prints rfe as <unknown> for MIPS I); the load after it starts the
        # next path and is in no slot
        st, bad = ds.check(self.obj('jr $26\n.word 0x42000010\nlw $2, 4($26)\nlw $1, 0($26)\njr $ra\nnop'))
        self.assertEqual(bad, [])
        self.assertEqual(st['slots'], 2)


if __name__ == '__main__':
    unittest.main()
