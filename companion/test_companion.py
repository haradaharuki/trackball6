"""python -m unittest test_companion"""
import ctypes
import datetime
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

import companion
from autoscroll import AutoScroll
from hub import Hub, Invalid, serve
from usage import Usage, empty_day, problems, report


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

    def show(self, angle, names, rolls, seconds=None):
        self.calls.append(("show", angle, names.get("right"), seconds))

    def hide(self):
        self.calls.append("hide")

    def notice(self, text, seconds):
        self.calls.append("notice")


class Talking(unittest.TestCase):
    def setUp(self):
        self.sent, self.overlay, self.app = [], FakeOverlay(), "vivaldi.exe"
        self.talker = companion.Talker(companion.load_gestures(), self.overlay, AutoScroll(None), self.sent.append, lambda: self.app)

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

    def test_list_has_every_app(self):
        self.assertEqual(companion.rolls_of(companion.load_gestures()), [
            ("Vivaldi", "左 前のタブ、右 次のタブ\n上 和訳、下 閉じたタブを戻す"),
            ("ほかのアプリ", "上 窓の一覧、下 中クリック")])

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

    def test_gesture_key_twice_starts_and_any_key_stops_scrolling(self):
        self.say("key 4 1", 1.0)
        self.say("key 4 0", 1.1)
        self.say("key 4 1", 1.2)
        self.say("key 4 0", 1.3)
        self.assertTrue(self.talker.scroll.running.is_set())
        self.say("key 0 1", 5.0)
        self.assertFalse(self.talker.scroll.running.is_set())

    def test_stopping_with_the_gesture_key_does_not_start_again(self):
        self.talker.scroll.start()
        for now in (1.0, 1.2):
            self.say("key 4 1", now)
        self.assertFalse(self.talker.scroll.running.is_set())


class Scrolling(unittest.TestCase):
    def test_slow_speed_keeps_the_fraction(self):
        sent = []
        scroll = AutoScroll(sent.append)
        for _ in range(600):
            scroll.step(1 / 60)
        self.assertAlmostEqual(sum(sent), scroll.speed * 10, delta=1)

    def test_ball_changes_the_speed_only_while_scrolling(self):
        scroll = AutoScroll(None)
        before = scroll.speed
        scroll.roll(100)
        self.assertEqual(scroll.speed, before)
        scroll.start()
        scroll.roll(100)
        self.assertGreater(scroll.speed, before)
        scroll.roll(-100000)
        self.assertEqual(scroll.speed, 20)


class UsageCount(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "usage.json"
        self.now = datetime.datetime(2027, 1, 1, 12, 0, 0)

    def test_one_second_counts_once_and_days_are_separate(self):
        usage = Usage(self.path)
        for minute, mine in ((0, True), (0, True), (0, False)):
            usage.add(self.now, 0.0, mine, 10, int(mine))
        usage.add(self.now + datetime.timedelta(days=1), 9.0, True, 10, 0)
        first, second = usage.days["2027-01-01"], usage.days["2027-01-02"]
        self.assertEqual((first["trackball_seconds"], first["other_seconds"], first["presses"]), (1, 1, 2))
        self.assertEqual(second["trackball_seconds"], 1)
        self.assertIn("50%", report(usage.days))

    def test_gaps_ignore_a_resting_ball(self):
        usage = Usage(self.path)
        for clock in (0.0, 0.008, 0.016, 0.032, 2.0, 2.008):
            usage.add(self.now, clock, True, 10, 0)
        day = usage.days["2027-01-01"]
        self.assertEqual((day["reports"], day["gaps"]), (4, 1))

    def test_gaps_ignore_slow_movement(self):
        usage = Usage(self.path)
        for clock, moved in ((0.0, 10), (0.016, 1), (0.032, 10), (0.040, 10)):
            usage.add(self.now, clock, True, moved, 0)
        day = usage.days["2027-01-01"]
        self.assertEqual((day["reports"], day["gaps"]), (1, 0))

    def test_old_record_is_kept(self):
        self.path.write_text('{"2026-12-31": {"trackball_seconds": 7, "other_seconds": 1, "presses": 2}}')
        usage = Usage(self.path)
        usage.save()
        self.assertEqual(Usage(self.path).days["2026-12-31"]["trackball_seconds"], 7)

    def test_only_real_problems_are_reported(self):
        usage = Usage(self.path)
        for n in range(3):
            usage.key(self.now, n, 4, True)
            usage.key(self.now, n + 0.1, 4, False)
            usage.key(self.now, n + 0.11, 4, True)
        names = list("abcdef")
        found = problems(usage.days["2027-01-01"], names)
        self.assertEqual(len(found), 1)
        self.assertIn("e", found[0])
        self.assertEqual(problems(empty_day(), names), [])


class Page(unittest.TestCase):
    def setUp(self):
        self.home = Path(tempfile.mkdtemp())
        self.device = companion.Device()
        self.device.connected, self.device.values = True, [126, 100, 100]
        self.talker = companion.Talker(companion.load_gestures(), FakeOverlay(), AutoScroll(None))
        self.hub = Hub(self.device, Usage(self.home / "usage.json"), self.talker, companion.ACTIONS,
                       lambda: ["vivaldi.exe"], self.home)
        self.server = serve(self.hub, 0)
        self.port = self.server.server_port
        from hub import handler_for
        self.server.RequestHandlerClass = handler_for(self.hub, self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method, path, body=None, **headers):
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        link.request(method, path, body, headers)
        answer = link.getresponse()
        data = answer.read()
        link.close()
        return answer.status, data

    def test_other_sites_cannot_read_or_operate(self):
        self.assertEqual(self.ask("GET", "/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/send", '{"line": "align"}')[0], 403)
        self.assertTrue(self.device.outgoing.empty())

    def test_only_page_files_are_served(self):
        self.assertEqual(self.ask("GET", "/")[0], 200)
        for path in ("/../companion/companion.py", "/..%2Fcompanion.py", "/package.json", "/C:/Windows/win.ini"):
            self.assertEqual(self.ask("GET", path)[0], 404, path)

    def test_send_reaches_the_device(self):
        ok = {"X-Trackball": "1"}
        self.assertEqual(self.ask("POST", "/api/send", '{"line": "speed 120"}', **ok)[0], 200)
        self.assertEqual(self.device.outgoing.get_nowait(), "speed 120")
        for bad in ('{"line": "speed 120\\nalign"}', '{"line": 3}', "[]", "x", '{"line": "watch 0"}'):
            self.assertEqual(self.ask("POST", "/api/send", bad, **ok)[0], 400, bad)

    def test_gestures_come_only_from_the_list(self):
        self.hub.gesture({"app": "powerpnt.exe", "actions": {"right": "pagedown"}})
        self.assertEqual(self.talker.gestures["powerpnt.exe"]["right"]["name"], "次のスライド")
        self.assertEqual(companion.load_gestures(self.home / "gestures.json"), self.talker.gestures)
        with self.assertRaises(Invalid):
            self.hub.gesture({"app": "powerpnt.exe", "actions": {"right": "alt+f4"}})
        self.hub.gesture({"app": "powerpnt.exe", "actions": {}})
        self.assertNotIn("powerpnt.exe", self.talker.gestures)

    def test_every_listed_action_can_be_sent(self):
        for action in companion.ACTIONS:
            if action["send"] != "scroll":
                companion.inputs_for(action["send"])

    def test_results_and_places_are_kept(self):
        self.hub.aim({"device": "trackball", "speed": 100, "throughput": 3.2, "errors": 4, "seconds": 1.1})
        self.hub.place({"places": [{"name": " 机 ", "angle": 90, "speed": 100, "scroll": 100}]})
        again = Hub(self.device, self.hub.usage, self.talker, [], list, self.home)
        self.assertEqual((again.aims[0]["throughput"], again.places[0]["name"]), (3.2, "机"))
        for bad in ({"device": "trackball", "speed": 100, "throughput": float("nan"), "errors": 0, "seconds": 1},
                    {"device": "x"}):
            with self.assertRaises(Invalid):
                self.hub.aim(bad)


if __name__ == "__main__":
    unittest.main()
