"""python -m unittest test_flash"""
import datetime
import struct
import tempfile
import unittest
from pathlib import Path

import flash


def uf2(blocks=2, family=flash.NRF52840, fill=b"a"):
    return b"".join(struct.pack("<8I", 0x0A324655, 0x9E5D5157, 0x2000, 0, 256, i, blocks, family)
                    + fill * 476 + struct.pack("<I", 0x0AB16F30) for i in range(blocks))


class Flash(unittest.TestCase):
    def test_wrong_files_are_stopped_before_writing(self):
        flash.check(uf2())
        for bad in (b"", b"x" * 512, uf2()[:-512], uf2()[:-1], uf2(family=0xE48BFF56)):
            with self.assertRaises(ValueError):
                flash.check(bad)

    def test_back_skips_the_same_version(self):
        store = Path(tempfile.mkdtemp())
        day = datetime.datetime(2027, 1, 1)
        for minute, fill in enumerate((b"a", b"b", b"b")):
            flash.keep(uf2(fill=fill), "v", store, day + datetime.timedelta(minutes=minute))
        self.assertEqual(flash.previous(store).read_bytes(), uf2(fill=b"a"))

    def test_nothing_to_go_back_to(self):
        store = Path(tempfile.mkdtemp())
        flash.keep(uf2(), "v", store)
        with self.assertRaises(ValueError):
            flash.previous(store)


if __name__ == "__main__":
    unittest.main()
