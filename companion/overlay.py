"""本体の図を画面に出す。今の置き方と同じ角度で、キーの名前と、転がした時の操作を示す"""
import ctypes
import math
import queue
import tkinter as tk

# USB を右に置いて上から見た形。単位は mm、球の中心が原点
KEYS = [("左クリック", -66, 1, 20, 15), ("右クリック", -66, -16, 20, 15), ("戻る", -45, 1, 31, 16),
        ("進む", -45, -17, 31, 16), ("操作", 14, 1, 31, 16), ("スクロール", 14, -17, 31, 16)]
GESTURE_KEY = 4
WIDTH, HEIGHT, SCALE = 800, 540, 2.8
LIST_WIDTH = 500
# 図の右に出す一覧。球を転がす操作は割り当てで変わるので、出す時に受け取って先頭に足す
OPERATIONS = [
    ("操作", [("2回続けて押す", "自動スクロール"),
              ("　流れている間に転がす", "下で速く、上で遅く"),
              ("　どれかのボタンを押す", "止まる")]),
    ("スクロール", [("押しながら転がす", "スクロール"),
                    ("2回続けて押す", "この図を出す")]),
    ("スクロールを押しながら", [("進む", "USB が右の置き方にする"),
                                ("左クリック", "USB が手前の置き方にする"),
                                ("操作", "USB が左の置き方にする"),
                                ("右クリック", "離して上へ2、3回転がし、\n止めると、そこが上になる")]),
    ("スクロール、戻るの順に押しながら", [("左クリック", "書き込みモード。マウスは\n止まり、USB の抜き差しで戻る")]),
    ("ブラウザで 127.0.0.1:8736 を開く", [("ページ", "設定、的当て、\n操作の割り当て、記録")]),
]
NOTICE = (640, 56)
BACK, CASE, KEY, BLUE, WHITE = "#f6f7f9", "#33373d", "#4a5059", "#1d4ed8", "#ffffff"


def turned(x, y, angle):
    """本体の上の点を、右へ angle 度回した時の画面上の位置"""
    a = math.radians(angle)
    return (WIDTH / 2 + SCALE * (x * math.cos(a) - y * math.sin(a)),
            HEIGHT / 2 + SCALE * (x * math.sin(a) + y * math.cos(a)))


class Overlay:
    """show と hide は、どのスレッドから呼んでもよい。窓は run を呼んだスレッドが持つ"""

    def __init__(self):
        self.requests = queue.Queue()

    def show(self, angle, names, rolls, seconds=None):
        """names は今のアプリでの操作、rolls は全部のアプリの分で (アプリ, 操作) の並び"""
        self.requests.put((angle, (names, rolls), seconds))

    def notice(self, text, seconds):
        self.requests.put((None, text, seconds))

    def hide(self):
        self.requests.put(None)

    def run(self):
        user32 = ctypes.WinDLL("user32")
        user32.GetForegroundWindow.restype = ctypes.c_void_p
        user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        before = user32.GetForegroundWindow()
        self.root = root = tk.Tk()
        root.withdraw()
        root.overrideredirect(True)
        root.attributes("-topmost", True, "-alpha", 0)
        self.place(WIDTH + LIST_WIDTH, HEIGHT)
        self.canvas = tk.Canvas(root, width=WIDTH + LIST_WIDTH, height=HEIGHT, bg=BACK, highlightthickness=0)
        self.canvas.pack()
        root.update_idletasks()
        # 前にあるアプリから入力を奪わず、クリックも下の窓へ通す
        user32.GetParent.argtypes, user32.GetParent.restype = [ctypes.c_void_p], ctypes.c_void_p
        user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
        self.handle = user32.GetParent(root.winfo_id())
        user32.SetWindowLongW(self.handle, -20, 0x08000000 | 0x00000020 | 0x00080000 | 0x00000080)
        root.deiconify()
        # 最初に開いた時だけ前に出るので、元の窓へ戻す
        root.after(50, user32.SetForegroundWindow, before)
        self.timer = None
        root.after(50, self.poll)
        root.mainloop()

    def poll(self):
        while not self.requests.empty():
            request = self.requests.get()
            if self.timer:
                self.root.after_cancel(self.timer)
                self.timer = None
            if request is None:
                self.fade(0)
            else:
                angle, content, seconds = request
                self.write(content) if angle is None else self.draw(angle, *content)
                self.fade(0.96)
                if seconds:
                    self.timer = self.root.after(int(seconds * 1000), self.fade, 0)
        self.root.after(50, self.poll)

    def place(self, width, height, bottom=False):
        x = (self.root.winfo_screenwidth() - width) // 2
        y = self.root.winfo_screenheight() - height - 90 if bottom else (self.root.winfo_screenheight() - height) // 2
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def fade(self, alpha):
        """開き直すと前のアプリから入力を奪うので、開いたまま透明にして隠す"""
        self.root.attributes("-alpha", alpha)

    def box(self, x, y, width, height, angle, color):
        corners = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
        self.canvas.create_polygon([turned(*c, angle) for c in corners], fill=color)

    def write(self, text):
        self.canvas.delete("all")
        self.place(*NOTICE, bottom=True)  # 読んでいる文を隠さない
        self.canvas.create_text(NOTICE[0] / 2, NOTICE[1] / 2, text=text, fill=CASE, font=("Yu Gothic UI", 13, "bold"))

    def list_operations(self, rolls):
        """一覧を書き、下の端の位置を返す"""
        y = 24
        for title, rows in [("操作を押しながら転がす", rolls), *OPERATIONS]:
            self.canvas.create_text(WIDTH, y, text=title, anchor="nw", fill=BLUE, font=("Yu Gothic UI", 12, "bold"))
            y += 28
            for how, result in rows:
                self.canvas.create_text(WIDTH, y, text=how, anchor="nw", fill=CASE, font=("Yu Gothic UI", 11))
                self.canvas.create_text(WIDTH + 205, y, text=result, anchor="nw", fill=CASE, font=("Yu Gothic UI", 11, "bold"))
                y += 26 + 20 * result.count("\n")
            y += 16
        return y

    def draw(self, angle, names, rolls):
        c, mx, my = self.canvas, WIDTH / 2, HEIGHT / 2
        c.delete("all")
        height = max(HEIGHT, self.list_operations(rolls))
        c.config(height=height)
        self.place(WIDTH + LIST_WIDTH, height)
        self.box(-67.5, -17.7, 135, 35.4, angle, CASE)
        self.box(67, -4, 6, 8, angle, CASE)
        for i, (name, x, y, width, height) in enumerate(KEYS):
            self.box(x, y, width, height, angle, BLUE if i == GESTURE_KEY else KEY)
            c.create_text(*turned(x + width / 2, y + height / 2, angle), text=name, fill=WHITE,
                          font=("Yu Gothic UI", 9, "bold"))
        c.create_text(*turned(56, 0, angle), text="USB", fill=WHITE, font=("Yu Gothic UI", 11))
        for radius, color in ((45, CASE), (36, "#b9bdc2")):
            c.create_oval(mx - radius, my - radius, mx + radius, my + radius, fill=color, outline="")
        for direction, (dx, dy) in {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}.items():
            if direction not in names:
                continue
            c.create_line(mx + dx * 6, my + dy * 6, mx + dx * 34, my + dy * 34, arrow="last", width=5,
                          arrowshape=(12, 14, 6), fill=BLUE)
            # 本体がどの角度でも重ならない所に置く
            anchor = {"left": "e", "right": "w"}.get(direction, "center")
            c.create_text(mx + dx * 222, my + dy * 238, text=names[direction], anchor=anchor,
                          font=("Yu Gothic UI", 15, "bold"), fill=BLUE)
