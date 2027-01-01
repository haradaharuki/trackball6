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
        self.assertEqual(companion.actions_for(g, "vivaldi.exe")["up"]["send"], "translate")
        self.assertEqual(companion.actions_for(g, "notepad.exe"), g["default"])

    def test_mistakes_are_found_at_start(self):
        for text in ('[default]\nleft = {send="ctrl+tabb", name="x"}', '[default]\nleft = {send="tab"}',
                     '[default]\nlefft = {send="tab", name="x"}', '[default]\nleft = "tab"'):
            with self.assertRaises(ValueError):
                companion.load_gestures(write(text))

    def test_keys_are_released_in_reverse(self):
        got = [(i.ki.wVk, i.ki.dwFlags & 2) for i in companion.inputs_for("ctrl+shift+tab")]
        self.assertEqual(got, [(0x11, 0), (0x10, 0), (9, 0), (9, 2), (0x10, 2), (0x11, 2)])

    def test_input_size_matches_windows(self):
        self.assertEqual(ctypes.sizeof(companion.INPUT), 40)


class FakeOverlay:
    def __init__(self):
        self.calls = []

    def show(self, angle, names, seconds=None):
        self.calls.append(("show", angle, names.get("right"), seconds))

    def hide(self):
        self.calls.append("hide")


class Talking(unittest.TestCase):
    def setUp(self):
        self.sent, self.overlay, self.app = [], FakeOverlay(), "vivaldi.exe"
        self.talker = companion.Talker(companion.load_gestures(), self.overlay, self.sent.append, lambda: self.app)

    def say(self, text, now=0.0):
        self.talker.line(text.split(), now)

    def test_unassigned_direction_does_nothing(self):
        self.app = "notepad.exe"
        self.say("gesture left")
        self.say("gesture up")
        self.assertEqual(self.sent, ["win+tab"])

    def test_picture_appears_only_when_held_still(self):
        self.say("values 126 100 100")
        self.say("key 4 1", 1.0)
        self.talker.tick(1.3)
        self.assertEqual(self.overlay.calls, [])
        self.talker.tick(1.6)
        self.talker.tick(1.7)
        self.assertEqual(self.overlay.calls, [("show", 126, "次のタブ", None)])
        self.say("key 4 0", 2.0)
        self.assertEqual(self.overlay.calls[-1], "hide")

    def test_rolling_first_shows_no_picture(self):
        self.say("key 4 1", 1.0)
        self.say("gesture right", 1.2)
        self.talker.tick(2.0)
        self.assertEqual(self.overlay.calls, ["hide"])
        self.assertEqual(self.sent, ["ctrl+tab"])

    def test_scroll_key_twice_shows_the_picture(self):
        for now in (1.0, 2.0, 2.3):
            self.say("key 5 1", now)
        self.assertEqual(self.overlay.calls, [("show", 0, "次のタブ", 4)])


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
