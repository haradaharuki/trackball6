"""python -m unittest test_companion"""
import ctypes
import datetime
import tempfile
import unittest
from pathlib import Path

import companion


def write(text):
    path = Path(tempfile.mkdtemp()) / "gestures.toml"
    path.write_text(text, encoding="utf-8")
    return path


class Gestures(unittest.TestCase):
    def test_app_overrides_default(self):
        g = companion.load_gestures()
        self.assertEqual(companion.action_for(g, "vivaldi.exe", "up"), "translate")
        self.assertEqual(companion.action_for(g, "vivaldi.exe", "down"), g["default"]["down"])
        self.assertEqual(companion.action_for(g, "notepad.exe", "left"), g["default"]["left"])

    def test_mistakes_are_found_at_start(self):
        for text in ('[default]\nleft = "ctrl+tabb"', '[default]\nlefft = "tab"'):
            with self.assertRaises(ValueError):
                companion.load_gestures(write(text))

    def test_keys_are_released_in_reverse(self):
        got = [(i.ki.wVk, i.ki.dwFlags & 2) for i in companion.inputs_for("ctrl+shift+tab")]
        self.assertEqual(got, [(0x11, 0), (0x10, 0), (9, 0), (9, 2), (0x10, 2), (0x11, 2)])

    def test_input_size_matches_windows(self):
        self.assertEqual(ctypes.sizeof(companion.INPUT), 40)


class UsageCount(unittest.TestCase):
    def test_counts_each_second_once_per_device(self):
        usage = companion.Usage({})
        start = datetime.datetime(2027, 1, 1, 23, 59, 59)
        for ms in (0, 300, 600, 1200):  # 最後の1つは次の日
            usage.add(start + datetime.timedelta(milliseconds=ms), True, 1)
        usage.add(start, False, 1)
        self.assertEqual(usage.days["2027-01-01"],
                         {"trackball_seconds": 1, "other_seconds": 1, "presses": 3})
        self.assertEqual(usage.days["2027-01-02"]["trackball_seconds"], 1)
        self.assertIn("50%", companion.report(usage.days))


if __name__ == "__main__":
    unittest.main()
