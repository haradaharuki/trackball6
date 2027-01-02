"""トラックボールの操作を今のアプリに合わせ、使った量と具合を記録し、手元のページを出す。

    python companion.py           動かし続ける。ページは http://127.0.0.1:8736/
    python companion.py stop      止める
    python companion.py report    使った記録を表で出す
"""
import ctypes
import ctypes.wintypes as w
import datetime
import json
import math
import queue
import sys
import threading
import time
import tomllib
from pathlib import Path

import serial
from serial.tools import list_ports

from autoscroll import AutoScroll
from hub import Hub, serve
from overlay import GESTURE_KEY, Overlay
from usage import Usage, report

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "measurements"))
import record  # noqa: E402  Raw Input の型と関数

HERE = Path(__file__).resolve().parent
HOME = Path.home() / ".trackball6"
VID, PID = 0x1D50, 0x615E
WINDOW = "tb6_companion"
WM_CLOSE = 0x0010
SCROLL_KEY = 5
HOLD_SECONDS = 0.5  # 操作キーを押したまま転がさずにいると、図を出す
DOUBLE_SECONDS = 0.4  # 続けて2回押したと見る間隔

user32, kernel32 = record.user32, record.kernel32

# ---- 操作を送る ----

KEYS = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "tab": 0x09, "enter": 0x0D,
        "esc": 0x1B, "space": 0x20, "pageup": 0x21, "pagedown": 0x22, "end": 0x23, "home": 0x24,
        "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "delete": 0x2E,
        **{f"f{n}": 0x6F + n for n in range(1, 13)},
        **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E, 0x5B}
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP = 1, 2
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 8, 16
MOUSEEVENTF_MIDDLEDOWN, MOUSEEVENTF_MIDDLEUP = 32, 64
MOUSEEVENTF_WHEEL = 0x0800

# ページで選べる操作。窓を閉じるような、取り消せないものは入れない
ACTIONS = [{"send": s, "name": n} for s, n in (
    ("ctrl+shift+tab", "前のタブ"), ("ctrl+tab", "次のタブ"), ("ctrl+shift+t", "閉じたタブを戻す"),
    ("alt+left", "前のページ"), ("alt+right", "次のページ"), ("translate", "和訳"), ("middle", "中クリック"),
    ("scroll", "自動スクロール"), ("win+tab", "窓の一覧"), ("win+shift+s", "画面を切り取る"),
    ("ctrl+c", "コピー"), ("ctrl+v", "貼り付け"), ("ctrl+z", "元に戻す"), ("ctrl+y", "やり直す"),
    ("ctrl+s", "保存"), ("ctrl+f", "ページ内を検索"), ("pageup", "前のスライド"), ("pagedown", "次のスライド"),
    ("f5", "スライドを始める"))]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", w.WORD), ("wScan", w.WORD), ("dwFlags", w.DWORD), ("time", w.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("mouseData", w.DWORD), ("dwFlags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", w.DWORD), ("u", _U)]


def key(code, up=False):
    flags = (KEYEVENTF_EXTENDEDKEY if code in EXTENDED else 0) | (KEYEVENTF_KEYUP if up else 0)
    return INPUT(type=1, ki=KEYBDINPUT(wVk=code, dwFlags=flags))


def mouse(flag, data=0):
    return INPUT(type=0, mi=MOUSEINPUT(dwFlags=flag, mouseData=data & 0xFFFFFFFF))


def inputs_for(action):
    """"ctrl+tab" のような書き方を、押して離すまでの入力の並びにする"""
    if action == "translate":
        ctrl = KEYS["ctrl"]
        return [key(ctrl), mouse(MOUSEEVENTF_RIGHTDOWN), mouse(MOUSEEVENTF_RIGHTUP), key(ctrl, up=True)]
    if action == "middle":
        return [mouse(MOUSEEVENTF_MIDDLEDOWN), mouse(MOUSEEVENTF_MIDDLEUP)]
    codes = [KEYS[name] for name in action.split("+")]
    return [key(c) for c in codes] + [key(c, up=True) for c in reversed(codes)]


def send(action):
    inputs = inputs_for(action)
    user32.SendInput(len(inputs), (INPUT * len(inputs))(*inputs), ctypes.sizeof(INPUT))


def wheel(down):
    user32.SendInput(1, ctypes.byref(mouse(MOUSEEVENTF_WHEEL, -down)), ctypes.sizeof(INPUT))


def load_gestures(path=HERE / "gestures.toml"):
    """書き間違いは、転がした時ではなく、起動した時に分かるようにする"""
    text = path.read_text(encoding="utf-8")
    gestures = json.loads(text) if path.suffix == ".json" else tomllib.loads(text)
    for app, actions in gestures.items():
        for direction, action in actions.items():
            if direction not in ("left", "right", "up", "down"):
                raise ValueError(f"{app}: 向き {direction} はありません")
            try:
                if action["send"] != "scroll":
                    inputs_for(action["send"])
                action["name"]
            except (KeyError, TypeError) as e:
                raise ValueError(f"{app} の {direction}: {e} を直してください") from None
    return gestures


def actions_for(gestures, app):
    return {**gestures["default"], **gestures.get(app, {})}


def rolls_of(gestures):
    """図の一覧に出す、アプリごとの操作"""
    rolls = []
    for app in sorted(gestures, key=lambda app: app == "default"):
        actions = actions_for(gestures, app)
        words = [f"{word} {actions[d]['name']}" for d, word in
                 (("left", "左"), ("right", "右"), ("up", "上"), ("down", "下")) if d in actions]
        rolls.append(("ほかのアプリ" if app == "default" else Path(app).stem.capitalize(),
                      "\n".join("、".join(words[i:i + 2]) for i in range(0, len(words), 2))))
    return rolls


kernel32.OpenProcess.restype = w.HANDLE
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
user32.GetForegroundWindow.restype = w.HWND
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.IsWindowVisible.argtypes = user32.GetWindowTextLengthW.argtypes = [w.HWND]
ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def app_of(window):
    """その窓のアプリの実行ファイル名（小文字）"""
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    name, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
    kernel32.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size))
    kernel32.CloseHandle(process)
    return Path(name.value).name.lower()


def foreground_app():
    return app_of(user32.GetForegroundWindow())


def open_apps():
    """窓を開いているアプリ。ページで、割り当てるアプリを選ぶために使う"""
    found = set()

    def add(window, _):
        if user32.IsWindowVisible(window) and user32.GetWindowTextLengthW(window):
            found.add(app_of(window))
        return True

    user32.EnumWindows(ENUM(add), 0)
    return sorted(found - {""})


class Device:
    """本体とのつながり。命令を預かって送り、届いた行をページへ配る"""

    def __init__(self):
        self.connected, self.values = False, None
        self.outgoing, self.listeners = queue.Queue(), []

    def send(self, line):
        self.outgoing.put(line)

    def publish(self, line):
        for lines in list(self.listeners):
            try:
                lines.put_nowait(line)
            except queue.Full:
                pass  # 読まれていないページの分は捨てる

    def listen(self):
        lines = queue.Queue(maxsize=500)
        lines.put(f"link {int(self.connected)}")
        if self.values:
            lines.put("values {} {} {}".format(*self.values))
        self.listeners.append(lines)
        self.send("watch 1")
        return lines

    def leave(self, lines):
        self.listeners.remove(lines)
        if not self.listeners:
            self.send("watch 0")

    def link(self, connected):
        self.connected = connected
        if not connected:
            self.values = None
        self.publish(f"link {int(connected)}")


class Talker:
    """本体から届いた行を、操作と図にする"""

    def __init__(self, gestures, overlay, scroll, perform=send, app=foreground_app):
        self.gestures, self.overlay, self.scroll = gestures, overlay, scroll
        self.perform, self.app = perform, app
        self.angle = 0
        self.held_since = None
        self.pressed = {}  # キーごとの、前に押した時刻

    def start_scroll(self):
        self.scroll.start()
        self.overlay.notice("自動スクロール中。球で速さを変え、どのボタンでも止まります", 2.5)

    def show(self, seconds=None):
        names = {d: a["name"] for d, a in actions_for(self.gestures, self.app()).items()}
        self.overlay.show(self.angle, names, rolls_of(self.gestures), seconds)

    def line(self, words, now):
        if words[:1] == ["values"] and len(words) == 4:
            self.angle = int(words[1])
        elif words[:1] == ["gesture"] and len(words) == 2:
            self.held_since = None
            self.overlay.hide()
            action = actions_for(self.gestures, self.app()).get(words[1])
            if action and action["send"] == "scroll":
                self.start_scroll()
            elif action:
                self.perform(action["send"])
        elif words[:1] == ["key"] and len(words) == 3:
            key_number, down = int(words[1]), words[2] == "1"
            again = down and now - self.pressed.get(key_number, -1.0) < DOUBLE_SECONDS
            if down:
                self.pressed[key_number] = now
                if self.scroll.running.is_set():
                    self.scroll.stop()
                    self.pressed.clear()  # 止めるための1回を、次の2回押しに数えない
                    return
            if key_number == GESTURE_KEY:
                self.held_since = now if down and not again else None
                if again:
                    self.start_scroll()
                elif not down and not self.scroll.running.is_set():
                    self.overlay.hide()
            elif key_number == SCROLL_KEY and again:
                self.show(seconds=4)

    def tick(self, now):
        if self.held_since is not None and now - self.held_since > HOLD_SECONDS:
            self.held_since = None
            self.show()


def talk(talker, device, usage):
    """トラックボールとつなぎ、届いた行を渡し続ける"""
    while True:
        port = next((p.device for p in list_ports.comports() if (p.vid, p.pid) == (VID, PID)), None)
        try:
            if port:
                with serial.Serial(port, timeout=0.1, write_timeout=1) as link:
                    link.write(b"watch %d\nget\n" % bool(device.listeners))
                    device.outgoing.queue.clear()
                    device.link(True)
                    told, text = 0, b""
                    while True:
                        now = time.monotonic()
                        if now - told > 2:
                            link.write(b"host\n")
                            told = now
                        while not device.outgoing.empty():
                            link.write(device.outgoing.get().encode() + b"\n")
                        text += link.readline()
                        if text.endswith(b"\n"):
                            line = text.decode("ascii", "ignore").strip()
                            text, words, now = b"", line.split(), time.monotonic()
                            if words[:1] == ["values"] and len(words) == 4:
                                device.values = [int(n) for n in words[1:]]
                            elif words[:1] == ["key"] and len(words) == 3:
                                usage.key(datetime.datetime.now(), now, int(words[1]), words[2] == "1")
                            talker.line(words, now)
                            device.publish(line)
                        talker.tick(now)
        except (serial.SerialException, ValueError):
            talker.scroll.stop()
            talker.overlay.hide()  # 抜いた時。つながるまで待つ
        if device.connected:
            device.link(False)
        time.sleep(2)


# ---- 使った記録 ----

def count(usage, scroll):
    names = {}
    saved = time.monotonic()

    def on_message(hwnd, message, wparam, lparam):
        nonlocal saved
        if message == record.WM_INPUT:
            data = record.RAWINPUT()
            size = w.UINT(ctypes.sizeof(data))
            user32.GetRawInputData(w.HANDLE(lparam), record.RID_INPUT, ctypes.byref(data),
                                   ctypes.byref(size), ctypes.sizeof(record.RAWINPUTHEADER))
            handle = data.header.hDevice
            if handle:  # プログラムが動かした分には装置がない
                if handle not in names:
                    names[handle] = record.device_name(handle)
                # ulButtons の下位 16 ビットが押した・離した。押したのは 1 つおきのビット
                presses = (data.mouse.ulButtons & 0x155).bit_count()
                mine, x, y = record.DEVICE in names[handle], data.mouse.lLastX, data.mouse.lLastY
                usage.add(datetime.datetime.now(), time.perf_counter(), mine, math.hypot(x, y), presses)
                if mine:
                    scroll.roll(y)
        elif message == WM_CLOSE:
            usage.save()
            user32.PostQuitMessage(0)
            return 0
        if time.monotonic() - saved > 60:
            usage.save()
            saved = time.monotonic()
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    proc = record.WNDPROC(on_message)
    instance = kernel32.GetModuleHandleW(None)
    user32.RegisterClassW(ctypes.byref(record.WNDCLASS(lpfnWndProc=proc, hInstance=instance,
                                                       lpszClassName=WINDOW)))
    hwnd = user32.CreateWindowExW(0, WINDOW, None, 0, 0, 0, 0, 0, record.HWND_MESSAGE,
                                  None, instance, None)
    device = record.RAWINPUTDEVICE(1, 2, record.RIDEV_INPUTSINK, hwnd)
    if not user32.RegisterRawInputDevices(ctypes.byref(device), 1, ctypes.sizeof(device)):
        raise ctypes.WinError(ctypes.get_last_error())
    user32.SetTimer(hwnd, 1, 60_000, None)
    message = w.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        user32.DispatchMessageW(ctypes.byref(message))


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        sys.stdout.reconfigure(encoding="utf-8")
        print(report(Usage(HOME / "usage.json").days))
    elif sys.argv[1:] == ["stop"]:
        user32.FindWindowExW.argtypes = [w.HWND, w.HWND, w.LPCWSTR, w.LPCWSTR]
        user32.FindWindowExW.restype = w.HWND
        user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
        window = user32.FindWindowExW(record.HWND_MESSAGE, None, WINDOW, None)
        if window:
            user32.PostMessageW(window, WM_CLOSE, 0, 0)
        print("止めました" if window else "動いていません")
    else:
        kernel32.CreateMutexW(None, False, "trackball6_companion")
        if ctypes.get_last_error() == 183:
            sys.exit("もう動いています")
        overlay = Overlay()
        scroll, device, usage = AutoScroll(wheel), Device(), Usage(HOME / "usage.json")
        mine = HOME / "gestures.json"  # ページで替えた分。なければ、はじめの割り当て
        talker = Talker(load_gestures(mine) if mine.exists() else load_gestures(), overlay, scroll)
        server = serve(Hub(device, usage, talker, ACTIONS, open_apps, HOME))
        threading.Thread(target=overlay.run, daemon=True).start()
        threading.Thread(target=talk, args=(talker, device, usage), daemon=True).start()
        threading.Thread(target=scroll.run, daemon=True).start()
        threading.Thread(target=server.serve_forever, daemon=True).start()
        count(usage, scroll)
