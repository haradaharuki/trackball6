"""トラックボールから Windows に届いた動きを、届いた時刻つきで CSV に書く。

    python record.py out.csv --seconds 30

Raw Input を使い、ほかのマウスの動きは混ぜない。標準ライブラリだけで動く。
"""
import argparse
import csv
import ctypes
import ctypes.wintypes as w
import time

DEVICE = "VID_1D50"  # ZMK の USB ベンダー ID

WM_INPUT = 0x00FF
WM_QUIT_TIMER = 0x0113
RIDEV_INPUTSINK = 0x00000100
RID_INPUT = 0x10000003
RIDI_DEVICENAME = 0x20000007
HWND_MESSAGE = w.HWND(-3)

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HANDLE),
                ("hCursor", w.HANDLE), ("hbrBackground", w.HANDLE),
                ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR)]


class RAWINPUTDEVICE(ctypes.Structure):
    _fields_ = [("usUsagePage", w.USHORT), ("usUsage", w.USHORT), ("dwFlags", w.DWORD),
                ("hwndTarget", w.HWND)]


class RAWINPUTHEADER(ctypes.Structure):
    _fields_ = [("dwType", w.DWORD), ("dwSize", w.DWORD), ("hDevice", w.HANDLE),
                ("wParam", w.WPARAM)]


class RAWMOUSE(ctypes.Structure):
    _fields_ = [("usFlags", w.USHORT), ("ulButtons", w.ULONG), ("ulRawButtons", w.ULONG),
                ("lLastX", w.LONG), ("lLastY", w.LONG), ("ulExtraInformation", w.ULONG)]


class RAWINPUT(ctypes.Structure):
    _fields_ = [("header", RAWINPUTHEADER), ("mouse", RAWMOUSE)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.DefWindowProcW.restype = LRESULT
user32.CreateWindowExW.argtypes = [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int,
                                   ctypes.c_int, ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU,
                                   w.HINSTANCE, w.LPVOID]
user32.CreateWindowExW.restype = w.HWND
user32.GetRawInputData.argtypes = [w.HANDLE, w.UINT, w.LPVOID, ctypes.POINTER(w.UINT), w.UINT]
user32.GetRawInputDeviceInfoW.argtypes = [w.HANDLE, w.UINT, w.LPVOID, ctypes.POINTER(w.UINT)]
user32.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, w.UINT, w.LPVOID]
user32.DestroyWindow.argtypes = [w.HWND]
kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
kernel32.GetModuleHandleW.restype = w.HMODULE
user32.UnregisterClassW.argtypes = [w.LPCWSTR, w.HINSTANCE]


def device_name(handle):
    size = w.UINT(0)
    user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, None, ctypes.byref(size))
    buffer = ctypes.create_unicode_buffer(size.value + 1)
    user32.GetRawInputDeviceInfoW(handle, RIDI_DEVICENAME, buffer, ctypes.byref(size))
    return buffer.value.upper()


def record(seconds):
    """[(最初からの秒, dx, dy), ...] を返す。動かなければ空になる。"""
    rows, names = [], {}
    start = time.perf_counter()

    def on_message(hwnd, message, wparam, lparam):
        if message == WM_INPUT:
            now = time.perf_counter() - start
            data = RAWINPUT()
            size = w.UINT(ctypes.sizeof(data))
            user32.GetRawInputData(w.HANDLE(lparam), RID_INPUT, ctypes.byref(data),
                                   ctypes.byref(size), ctypes.sizeof(RAWINPUTHEADER))
            handle = data.header.hDevice
            if handle not in names:
                names[handle] = device_name(handle)
            moved = data.mouse.lLastX or data.mouse.lLastY
            if DEVICE in names[handle] and moved and now <= seconds:
                rows.append((now, data.mouse.lLastX, data.mouse.lLastY))
        elif message == WM_QUIT_TIMER:
            user32.PostQuitMessage(0)
        return user32.DefWindowProcW(hwnd, message, wparam, lparam)

    proc = WNDPROC(on_message)
    instance = kernel32.GetModuleHandleW(None)
    window_class = WNDCLASS(lpfnWndProc=proc, hInstance=instance, lpszClassName="tb6_record")
    user32.RegisterClassW(ctypes.byref(window_class))
    hwnd = user32.CreateWindowExW(0, "tb6_record", None, 0, 0, 0, 0, 0, HWND_MESSAGE, None,
                                  instance, None)
    mouse = RAWINPUTDEVICE(1, 2, RIDEV_INPUTSINK, hwnd)
    if not user32.RegisterRawInputDevices(ctypes.byref(mouse), 1, ctypes.sizeof(mouse)):
        raise ctypes.WinError(ctypes.get_last_error())
    user32.SetTimer(hwnd, 1, int(seconds * 1000) + 50, None)

    message = w.MSG()
    while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
        user32.DispatchMessageW(ctypes.byref(message))
    user32.DestroyWindow(hwnd)
    user32.UnregisterClassW("tb6_record", instance)
    return rows


def save(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["seconds", "dx", "dy"])
        out.writerows((f"{t:.6f}", dx, dy) for t, dx, dy in rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("path")
    parser.add_argument("--seconds", type=float, default=30)
    args = parser.parse_args()
    result = record(args.seconds)
    save(args.path, result)
    print(f"{len(result)} reports")
