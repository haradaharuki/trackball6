"""トラックボールの操作を今のアプリに合わせ、どれだけ使ったかを日ごとに数える。

    python companion.py           動かし続ける
    python companion.py stop      止める
    python companion.py report    使った記録を表で出す

記録は、マウスを動かした秒数と押した回数だけ。アプリの名前、場所、文字は残さない。
"""
import ctypes
import ctypes.wintypes as w
import datetime
import json
import sys
import threading
import time
import tomllib
from pathlib import Path

import serial
from serial.tools import list_ports

from overlay import GESTURE_KEY, Overlay

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "measurements"))
import record  # noqa: E402  Raw Input の型と関数

HERE = Path(__file__).resolve().parent
USAGE = Path.home() / ".trackball6" / "usage.json"
VID, PID = 0x1D50, 0x615E
WINDOW = "tb6_companion"
WM_CLOSE = 0x0010
SCROLL_KEY = 5
HOLD_SECONDS = 0.5  # 操作キーを押したまま転がさずにいると、図を出す
DOUBLE_SECONDS = 0.4  # スクロールキーを続けて2回押すと、図を出す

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


def mouse(flag):
    return INPUT(type=0, mi=MOUSEINPUT(dwFlags=flag))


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


def load_gestures(path=HERE / "gestures.toml"):
    """書き間違いは、転がした時ではなく、起動した時に分かるようにする"""
    gestures = tomllib.loads(path.read_text(encoding="utf-8"))
    for app, actions in gestures.items():
        for direction, action in actions.items():
            if direction not in ("left", "right", "up", "down"):
                raise ValueError(f"{app}: 向き {direction} はありません")
            try:
                inputs_for(action["send"])
                action["name"]
            except (KeyError, TypeError) as e:
                raise ValueError(f"{app} の {direction}: {e} を直してください") from None
    return gestures


def actions_for(gestures, app):
    return {**gestures["default"], **gestures.get(app, {})}


kernel32.OpenProcess.restype = w.HANDLE
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
user32.GetForegroundWindow.restype = w.HWND
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]


def foreground_app():
    """いちばん前にあるアプリの実行ファイル名（小文字）"""
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if not process:
        return ""
    name, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
    kernel32.QueryFullProcessImageNameW(process, 0, name, ctypes.byref(size))
    kernel32.CloseHandle(process)
    return Path(name.value).name.lower()


class Talker:
    """本体から届いた行を、操作と図にする"""

    def __init__(self, gestures, overlay, perform=send, app=foreground_app):
        self.gestures, self.overlay, self.perform, self.app = gestures, overlay, perform, app
        self.angle = 0
        self.held_since = None
        self.scroll_time = -1.0

    def show(self, seconds=None):
        names = {d: a["name"] for d, a in actions_for(self.gestures, self.app()).items()}
        self.overlay.show(self.angle, names, seconds)

    def line(self, words, now):
        if words[:1] == ["values"] and len(words) == 4:
            self.angle = int(words[1])
        elif words[:1] == ["gesture"] and len(words) == 2:
            self.held_since = None
            self.overlay.hide()
            action = actions_for(self.gestures, self.app()).get(words[1])
            if action:
                self.perform(action["send"])
        elif words[:1] == ["key"] and len(words) == 3:
            key_number, down = int(words[1]), words[2] == "1"
            if key_number == GESTURE_KEY:
                self.held_since = now if down else None
                if not down:
                    self.overlay.hide()
            elif key_number == SCROLL_KEY and down:
                if now - self.scroll_time < DOUBLE_SECONDS:
                    self.show(seconds=4)
                self.scroll_time = now

    def tick(self, now):
        if self.held_since is not None and now - self.held_since > HOLD_SECONDS:
            self.held_since = None
            self.show()


def talk(talker):
    """トラックボールとつなぎ、届いた行を渡し続ける"""
    while True:
        port = next((p.device for p in list_ports.comports() if (p.vid, p.pid) == (VID, PID)), None)
        try:
            if port:
                with serial.Serial(port, timeout=0.1, write_timeout=1) as link:
                    link.write(b"watch 0\nget\n")
                    told, text = 0, b""
                    while True:
                        now = time.monotonic()
                        if now - told > 2:
                            link.write(b"host\n")
                            told = now
                        text += link.readline()
                        if text.endswith(b"\n"):
                            talker.line(text.decode("ascii", "ignore").split(), now)
                            text = b""
                        talker.tick(now)
        except (serial.SerialException, ValueError):
            talker.overlay.hide()  # 抜いた時と、設定画面が使っている時。つながるまで待つ
        time.sleep(2)


# ---- 使った記録 ----

def load_usage():
    try:
        return json.loads(USAGE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


class Usage:
    """日ごとに、トラックボールとほかのマウスを使った秒数と、押した回数を数える"""

    def __init__(self, days):
        self.days, self.last = days, {}

    def add(self, now, mine, presses):
        day = self.days.setdefault(now.date().isoformat(),
                                   {"trackball_seconds": 0, "other_seconds": 0, "presses": 0})
        second = now.replace(microsecond=0)
        if self.last.get(mine) != second:
            self.last[mine] = second
            day["trackball_seconds" if mine else "other_seconds"] += 1
        if mine:
            day["presses"] += presses


def save_usage(days):
    USAGE.parent.mkdir(exist_ok=True)
    temporary = USAGE.with_suffix(".tmp")
    temporary.write_text(json.dumps(days, indent=1), encoding="utf-8")
    temporary.replace(USAGE)


def count():
    usage, names = Usage(load_usage()), {}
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
                usage.add(datetime.datetime.now(), record.DEVICE in names[handle], presses)
        elif message == WM_CLOSE:
            save_usage(usage.days)
            user32.PostQuitMessage(0)
            return 0
        if time.monotonic() - saved > 60:
            save_usage(usage.days)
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


def report(days):
    lines = ["| 日 | トラックボールを動かした時間 | マウス全体に占める割合 | 押した回数 |", "|---|---|---|---|"]
    for day, d in sorted(days.items()):
        share = 100 * d["trackball_seconds"] / max(1, d["trackball_seconds"] + d["other_seconds"])
        lines.append(f"| {day} | {d['trackball_seconds'] / 60:.0f}分 | {share:.0f}% | {d['presses']} |")
    return "\n".join(lines)


if __name__ == "__main__":
    if sys.argv[1:] == ["report"]:
        sys.stdout.reconfigure(encoding="utf-8")
        print(report(load_usage()))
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
        talker = Talker(load_gestures(), overlay)
        threading.Thread(target=overlay.run, daemon=True).start()
        threading.Thread(target=talk, args=(talker,), daemon=True).start()
        count()
