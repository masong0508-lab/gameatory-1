"""ROM-free tests: the rig's symbol check (Game._syms_match) accepts a packed PSX.EXE (-DEXEPACK) built from the same ELF.

A synthetic ELF (three PT_LOAD segments: the runtime, a data segment and an overlay far beyond the packed file's end, plus a
symbol table with __exepack_v1 and __bss_start) is linked into a raw image, packed with the build's own packer
(ps1/stage19/ps1rt/exepack.py) and checked against the rig: the packed EXE matches, a changed run, a changed overlay byte and an
ELF of another build do not, and an unpacked EXE still matches as before."""
from __future__ import annotations
import importlib.util
import pathlib
import struct
import sys
import tempfile
import types
import unittest

RIG = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RIG))
import ps1game  # noqa: E402

PACKER = RIG.parent / 'stage19' / 'ps1rt' / 'exepack.py'
BASE = 0x80010000


def elf32(segments, symbols):
    """A minimal ELF32 LE MIPS executable: PT_LOAD per (vaddr, bytes), a .symtab/.strtab with name -> value (shndx 1)."""
    eh, ph = 52, 32
    data_off = eh + ph * len(segments)
    blobs, offs, o = [], [], data_off
    for _, b in segments:
        offs.append(o); blobs.append(b); o += len(b)
    strtab = b'\0'
    syms = [b'\0' * 16]
    for name, val in symbols.items():
        syms.append(struct.pack('<IIIBBH', len(strtab), val, 0, 0x10, 0, 1))
        strtab += name.encode() + b'\0'
    symtab = b''.join(syms)
    shstr = b'\0.symtab\0.strtab\0.shstrtab\0'
    sym_off = o; str_off = sym_off + len(symtab); shs_off = str_off + len(strtab); sh_off = (shs_off + len(shstr) + 3) & ~3
    out = bytearray(sh_off + 40 * 4)
    out[:16] = b'\x7fELF\x01\x01\x01' + b'\0' * 9
    struct.pack_into('<HHIIIIIHHHHHH', out, 16, 2, 8, 1, BASE, eh, sh_off, 0, eh, ph, len(segments), 40, 4, 3)
    for i, ((va, b), fo) in enumerate(zip(segments, offs)):
        struct.pack_into('<8I', out, eh + ph * i, 1, fo, va, va, len(b), len(b), 7, 0x10000)
        out[fo:fo + len(b)] = b
    out[sym_off:sym_off + len(symtab)] = symtab
    out[str_off:str_off + len(strtab)] = strtab
    out[shs_off:shs_off + len(shstr)] = shstr
    sh = [(0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
          (1, 2, 0, 0, sym_off, len(symtab), 2, 1, 4, 16),
          (9, 3, 0, 0, str_off, len(strtab), 0, 0, 1, 0),
          (17, 3, 0, 0, shs_off, len(shstr), 0, 0, 1, 0)]
    for i, s in enumerate(sh):
        struct.pack_into('<10I', out, sh_off + 40 * i, *s)
    return bytes(out)


def raw_image(segments):
    end = max(va + len(b) for va, b in segments)
    img = bytearray(end - BASE)
    for va, b in segments:
        img[va - BASE:va - BASE + len(b)] = b
    return bytes(img)


def check(exe, elf_bytes):
    with tempfile.TemporaryDirectory(prefix='ps1rig-exepack-') as tmp:
        p = pathlib.Path(tmp) / 'payback.elf'
        p.write_bytes(elf_bytes)
        fake = types.SimpleNamespace(syms_path=str(p), disc=types.SimpleNamespace(read=lambda name: exe))
        return ps1game.Game._syms_match(fake)


@unittest.skipUnless(PACKER.exists(), 'the build packer ps1/stage19/ps1rt/exepack.py is not in this tree')
class PackedExeSymbolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('exepack_build', PACKER)
        cls.xp = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.xp)

    def build(self, overlay=b'\x5a' * 3000):
        runtime = bytes(range(256)) * 16                       # 4 KiB of runtime code below __bss_start
        bss = BASE + len(runtime) + 0x400                      # BSS, then the packed part
        data = b'DATA' * 512
        segs = [(BASE, runtime), (bss + 0x2000, data), (0x80199000, overlay)]   # the overlay lies far beyond the packed file
        syms = {'__exepack_v1': BASE + 0x40, '__bss_start': bss}
        elf = elf32(segs, syms)
        packed, runs = self.xp.pack(raw_image(segs), bss)
        return elf, self.xp.exe_header(len(packed)) + packed, segs, syms, runs

    def test_packed_exe_matches_its_elf(self):
        elf, exe, segs, _, runs = self.build()
        self.assertGreater(len(runs), 1)
        self.assertLess(struct.unpack_from('<I', exe, 0x1c)[0], 0x80199000 - BASE)   # packed: shorter than the overlay's offset
        self.assertIs(check(exe, elf), True)

    def test_image_model_equals_build_unpacker(self):
        elf, exe, segs, syms, _ = self.build()
        t_addr, img = ps1game.exe_image(exe, syms)
        self.assertEqual(t_addr, BASE)
        self.assertEqual(img, raw_image(segs) + b'\0' * (len(img) - len(raw_image(segs))))
        self.assertEqual(img, self.xp.unpack(exe[0x800:], syms['__bss_start']))

    def test_changed_run_does_not_match(self):
        elf, exe, _, _, _ = self.build()
        bad = bytearray(exe)
        bad[-200] ^= 0xff                                      # a byte of the last run (the overlay)
        self.assertIs(check(bytes(bad), elf), False)

    def test_elf_of_another_build_does_not_match(self):
        elf, exe, _, _, _ = self.build()
        other, _, _, _, _ = self.build(overlay=b'\x5b' * 3000)
        self.assertIs(check(exe, other), False)

    def test_unpacked_exe_still_matches(self):
        _, _, segs, syms, _ = self.build()
        plain_syms = {'__bss_start': syms['__bss_start']}      # no __exepack_v1: a build without EXEPACK
        elf = elf32(segs, plain_syms)
        raw = raw_image(segs)
        raw += b'\0' * (-len(raw) % 2048)
        exe = self.xp.exe_header(len(raw)) + raw
        self.assertIs(check(exe, elf), True)

    def test_distinct_load_address_matches(self):
        elf, exe, _, _, _ = self.build()
        # VMA is the native runtime destination; LMA remains the load image.
        relocated = bytearray(elf)
        struct.pack_into('<I', relocated, 52 + 32 + 8, 0x801ed000)
        self.assertIs(check(exe, bytes(relocated)), True)
        # A different LMA must still be rejected.
        struct.pack_into('<I', relocated, 52 + 32 + 12, 0x801ed000)
        self.assertIs(check(exe, bytes(relocated)), False)

    def test_packed_exe_without_the_packer_symbol_is_a_mismatch(self):
        elf, exe, segs, syms, _ = self.build()
        no_sym = elf32(segs, {'__bss_start': syms['__bss_start']})
        self.assertIs(check(exe, no_sym), False)

    def relocated(self, packed=True):
        """Initialized data is stored at its LMA, then copied to a different VMA."""
        elf, exe, segs, syms, _ = self.build()
        vaddr = 0x801ed004
        lma, data = segs[1]
        syms['pinned_data'] = vaddr
        elf = bytearray(elf32(segs, syms if packed else {'pinned_data': vaddr}))
        struct.pack_into('<I', elf, 52 + 32 + 8, vaddr)  # second PT_LOAD p_vaddr only
        if not packed:
            raw = raw_image(segs)
            raw += b'\0' * (-len(raw) % 2048)
            exe = self.xp.exe_header(len(raw)) + raw
        return bytes(elf), exe, vaddr, lma, data

    def test_packed_initialized_data_matches_load_address(self):
        elf, exe, _, _, _ = self.relocated()
        self.assertIs(check(exe, elf), True)

    def test_unpacked_initialized_data_matches_load_address(self):
        elf, exe, _, _, _ = self.relocated(packed=False)
        self.assertIs(check(exe, elf), True)

    def test_symbol_value_stays_virtual_after_load_address_match(self):
        elf, exe, vaddr, _, _ = self.relocated()
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / 'relocated.elf'
            path.write_bytes(elf)
            self.assertEqual(ps1game.load_symbols(path)['pinned_data'], vaddr)
        self.assertIs(check(exe, elf), True)

    def test_mutation_at_initialized_data_load_address_fails(self):
        elf, exe, _, lma, _ = self.relocated(packed=False)
        changed = bytearray(exe)
        changed[0x800 + lma - BASE] ^= 0xff
        self.assertIs(check(bytes(changed), elf), False)

    def test_virtual_address_copy_cannot_hide_wrong_load_address(self):
        elf, exe, vaddr, lma, data = self.relocated(packed=False)
        changed = bytearray(exe)
        end = 0x800 + vaddr - BASE + len(data)
        changed.extend(b'\0' * max(0, end - len(changed)))
        changed[0x800 + vaddr - BASE:end] = data
        changed[0x800 + lma - BASE] ^= 0xff
        struct.pack_into('<I', changed, 0x1c, len(changed) - 0x800)
        self.assertIs(check(bytes(changed), elf), False)

    def test_invalid_load_segments_fail_closed(self):
        elf, exe, _, _, _ = self.build()
        # Changes that must never be accepted as evidence of matching symbols.
        for label, offset, value in (
            ('file bytes outside ELF', 52 + 4, len(elf) + 4),
            ('file size exceeds memory size', 52 + 20, 1),
            ('load address outside EXE', 52 + 12, 0x7ffff000),
            ('no loadable segments', 52, 0),
        ):
            with self.subTest(label=label):
                bad = bytearray(elf)
                struct.pack_into('<I', bad, offset, value)
                if label == 'no loadable segments':
                    for i in range(3):
                        struct.pack_into('<I', bad, 52 + 32 * i, 0)
                self.assertIs(check(exe, bytes(bad)), False)

    def test_invalid_elf_headers_fail_closed(self):
        elf, exe, _, _, _ = self.build()
        for label, offset, value in (
            ('ELF64', 4, 2), ('big endian', 5, 2), ('wrong machine', 18, 3),
            ('program header too short', 42, 16), ('zero program headers', 44, 0),
        ):
            with self.subTest(label=label):
                bad = bytearray(elf)
                bad[offset] = value
                self.assertIs(check(exe, bytes(bad)), False)

    def test_truncated_load_bytes_do_not_match_empty_slices(self):
        # Even two absent slices must not make a claimed file segment match.
        elf, exe, _, _, _ = self.build()
        self.assertIs(check(exe[:-2048], elf), False)

    def test_bad_exe_header_does_not_match(self):
        elf, exe, _, _, _ = self.build()
        bad = bytearray(exe)
        bad[:8] = b'BAD EXE!'
        self.assertIs(check(bytes(bad), elf), False)

    def test_misaligned_packed_image_never_authorizes_symbols(self):
        # A missing final zero byte can leave the reconstructed ELF bytes
        # unchanged, but crt0 copies/clears whole words and would not finish.
        elf, exe, _, syms, _ = self.build(overlay=b'\x5a' * 2999 + b'\0')
        table = 0x800 + syms['__bss_start'] - BASE
        count, end = struct.unpack_from('<II', exe, table + 4)
        last_length = table + 12 + (count - 1) * 8 + 4
        for offset, value in ((table + 8, end + 1),
                              (last_length, struct.unpack_from('<I', exe, last_length)[0] - 1)):
            with self.subTest(offset=offset):
                bad = bytearray(exe)
                struct.pack_into('<I', bad, offset, value)
                self.assertIs(check(bytes(bad), elf), False)

    def test_invalid_packed_run_layout_raises(self):
        _, exe, _, syms, _ = self.build()
        table = 0x800 + syms['__bss_start'] - BASE
        first = table + 12
        destination, length = struct.unpack_from('<II', exe, first)
        for label, offset, value in (
            ('empty table', table + 4, 0),
            ('unaligned destination', first, destination + 1),
            ('empty run', first + 4, 0),
            ('overlapping runs', first + 8, destination + length - 4),
            ('source above destination', first, syms['__bss_start']),
            ('expanded image exceeds RAM', table + 8, BASE + 0x200004),
        ):
            with self.subTest(label=label):
                bad = bytearray(exe)
                struct.pack_into('<I', bad, offset, value)
                with self.assertRaises(ValueError):
                    ps1game.exe_image(bytes(bad), syms)


if __name__ == '__main__':
    unittest.main()
