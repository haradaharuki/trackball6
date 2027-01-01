"""長いページを、手を止めたまま読むための自動スクロール。球で速さを変え、どのボタンでも止まる"""
import threading
import time

NOTCH = 120  # Windows のホイール 1 目盛り
START = 90.0  # 1 秒あたり。1 目盛りの 4 分の 3
LIMITS = (20.0, 900.0)
PER_COUNT = 0.25  # 球を 1 カウント下へ転がした時に足す速さ


class AutoScroll:
    def __init__(self, wheel):
        self.wheel = wheel  # 下へ送る量を受け取る関数
        self.speed, self.rest = START, 0.0
        self.running = threading.Event()

    def start(self):
        self.rest = 0.0
        self.running.set()

    def stop(self):
        self.running.clear()

    def roll(self, dy):
        """下へ転がすと速く、上へ転がすと遅くなる"""
        if self.running.is_set():
            self.speed = min(LIMITS[1], max(LIMITS[0], self.speed + dy * PER_COUNT))

    def step(self, seconds):
        self.rest += self.speed * seconds
        whole = int(self.rest)
        if whole:
            self.rest -= whole
            self.wheel(whole)

    def run(self):
        while True:
            self.running.wait()
            before = time.perf_counter()
            time.sleep(1 / 60)
            if self.running.is_set():
                self.step(min(0.1, time.perf_counter() - before))
