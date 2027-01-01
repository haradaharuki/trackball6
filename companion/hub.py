"""設定・的当て・操作の割り当て・記録のページを、この PC の中だけに出す。

ほかの PC からは開けない。ほかのサイトが勝手に操作できないように、届いた先の名前と、
このページだけが付ける見出しを確かめる。
"""
import datetime
import json
import queue
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from usage import problems, write_json

PORT = 8736
WEB = Path(__file__).resolve().parents[1] / "web"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}
COMMAND = re.compile(r"get|align|(angle|speed|scroll) \d{1,3}")
DIRECTIONS = ("left", "right", "up", "down")
NAMES = ["左クリック", "右クリック", "戻る", "進む", "操作", "スクロール"]


class Invalid(ValueError):
    pass


def need(condition, text):
    if not condition:
        raise Invalid(text)


def number(value, low, high):
    need(type(value) in (int, float) and low <= value <= high, "数が範囲の外です")
    return value


class Hub:
    """ページから頼まれることの中身。HTTP とは分けて試験する"""

    def __init__(self, device, usage, talker, actions, apps, home):
        self.device, self.usage, self.talker = device, usage, talker
        self.actions, self.apps, self.home = actions, apps, home
        self.aims, self.places = self.read("aims.json"), self.read("places.json")

    def read(self, name):
        try:
            return json.loads((self.home / name).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []

    def state(self):
        days = self.usage.copy()
        today = days.get(datetime.date.today().isoformat())
        return {"connected": self.device.connected, "values": self.device.values, "days": days,
                "problems": problems(today, NAMES) if today else [], "aims": self.aims,
                "places": self.places, "gestures": self.talker.gestures,
                "actions": self.actions, "apps": self.apps()}

    def send(self, body):
        line = body.get("line")
        need(isinstance(line, str) and COMMAND.fullmatch(line), "その命令は送れません")
        need(self.device.connected, "トラックボールがつながっていません")
        self.device.send(line)

    def aim(self, body):
        need(body.get("device") in ("trackball", "other", "mixed"), "装置が分かりません")
        self.aims.append({"time": datetime.datetime.now().isoformat(timespec="minutes"),
                          "device": body["device"], "speed": number(body.get("speed"), 20, 400),
                          "throughput": number(body.get("throughput"), 0, 50),
                          "errors": number(body.get("errors"), 0, 100),
                          "seconds": number(body.get("seconds"), 0, 60)})
        write_json(self.home / "aims.json", self.aims)

    def gesture(self, body):
        """割り当てを替える。actions が空なら、そのアプリの分をやめて「ふだん」に戻す"""
        app, chosen = body.get("app"), body.get("actions")
        need(isinstance(app, str) and re.fullmatch(r"default|[^\\/:*?\"<>|]{1,80}\.exe", app), "アプリの名前が違います")
        need(isinstance(chosen, dict), "操作がありません")
        gestures = {name: dict(actions) for name, actions in self.talker.gestures.items()}
        # 前からあるものか、一覧にあるものだけ。ページから好きなキーを送らせない
        known = {a["send"]: a for a in [*self.actions, *gestures.get(app, {}).values()]}
        result = {}
        for direction, name in chosen.items():
            need(direction in DIRECTIONS and name in known, "その操作は選べません")
            result[direction] = {"send": name, "name": known[name]["name"]}
        gestures[app] = result
        if not result and app != "default":
            del gestures[app]
        write_json(self.home / "gestures.json", gestures)
        self.talker.gestures = gestures

    def place(self, body):
        places = body.get("places")
        need(isinstance(places, list) and len(places) <= 12, "置き方は12個までです")
        cleaned = []
        for p in places:
            need(isinstance(p, dict) and isinstance(p.get("name"), str) and 0 < len(p["name"].strip()) <= 20,
                 "名前は20字までです")
            cleaned.append({"name": p["name"].strip(), "angle": int(number(p.get("angle"), 0, 359)),
                            "speed": int(number(p.get("speed"), 20, 400)),
                            "scroll": int(number(p.get("scroll"), 20, 400))})
        write_json(self.home / "places.json", cleaned)
        self.places = cleaned


def handler_for(hub, port):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    posts = {"/api/send": hub.send, "/api/aim": hub.aim, "/api/gesture": hub.gesture, "/api/places": hub.place}

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):
            pass

        def reply(self, status, body=b"", kind="application/json"):
            self.send_response(status)
            self.send_header("Content-Type", f"{kind}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.end_headers()
            self.wfile.write(body)

        def json(self, status, value):
            self.reply(status, json.dumps(value, ensure_ascii=False).encode())

        def allowed(self):
            if self.headers.get("Host") in hosts:
                return True
            self.close_connection = True
            self.json(403, {"error": "この PC からだけ開けます"})
            return False

        def do_GET(self):
            if not self.allowed():
                return
            path = self.path.split("?")[0]
            if path == "/api/state":
                return self.json(200, hub.state())
            if path == "/api/events":
                return self.events()
            name = "index.html" if path == "/" else path[1:]
            file = WEB / name
            if "/" in name or "\\" in name or file.suffix not in TYPES or not file.is_file():
                return self.json(404, {"error": "ありません"})
            self.reply(200, file.read_bytes(), TYPES[file.suffix])

        def events(self):
            """本体から届く行を、そのまま流し続ける"""
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.close_connection = True
            lines = hub.device.listen()
            try:
                while True:
                    try:
                        text = f"data: {lines.get(timeout=5)}\n\n"
                    except queue.Empty:
                        text = ": \n\n"
                    self.wfile.write(text.encode())
            except OSError:
                pass  # ページが閉じた
            finally:
                hub.device.leave(lines)

        def do_POST(self):
            if not self.allowed():
                return
            length = self.headers.get("Content-Length", "")
            if self.headers.get("X-Trackball") != "1" or not length.isdigit() or int(length) > 65536:
                self.close_connection = True
                return self.json(403, {"error": "このページからだけ操作できます"})
            raw = self.rfile.read(int(length))
            action = posts.get(self.path)
            if not action:
                return self.json(404, {"error": "ありません"})
            try:
                body = json.loads(raw)
                need(isinstance(body, dict), "形が違います")
                action(body)
            except (Invalid, UnicodeDecodeError, json.JSONDecodeError) as e:
                return self.json(400, {"error": str(e) if isinstance(e, Invalid) else "形が違います"})
            self.json(200, {"ok": True})

    return Handler


def serve(hub, port=PORT):
    server = ThreadingHTTPServer(("127.0.0.1", port), handler_for(hub, port))
    server.daemon_threads = True
    return server
