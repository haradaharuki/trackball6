"""日ごとの使った量と、本体の具合を数える。アプリの名前、場所、文字は残さない"""
import json
import threading

KEYS = 6
GAP = 0.012  # ふだんは約 8ms ごとに届く。これより空いたら、動きが抜けたと見る
CONTINUOUS = 0.05  # これより空いたら、球が止まっていただけと見る
CLEAR = 6  # ゆっくり動かすと、送る動きがない回があり間が空く。前後ともこの大きさ以上の時だけ数える
BOUNCE = 0.03  # 離してからこの時間以内の押し直しは、人の指では難しい
MANY_GAPS, ENOUGH_REPORTS = 0.05, 2000


def empty_day():
    return {"trackball_seconds": 0, "other_seconds": 0, "presses": 0,
            "reports": 0, "gaps": 0, "keys": [0] * KEYS, "bounces": [0] * KEYS}


class Usage:
    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()
        self.last, self.moved, self.size, self.released = {}, None, 0, {}
        try:
            self.days = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.days = {}
        for day, old in self.days.items():
            self.days[day] = {**empty_day(), **old}

    def today(self, now):
        return self.days.setdefault(now.date().isoformat(), empty_day())

    def add(self, now, clock, mine, moved, presses):
        """マウスから 1 回届くごとに呼ぶ。clock は間隔を測るための秒、moved は動いた大きさ"""
        with self.lock:
            day, second = self.today(now), now.replace(microsecond=0)
            if self.last.get(mine) != second:
                self.last[mine] = second
                day["trackball_seconds" if mine else "other_seconds"] += 1
            if not mine:
                return
            day["presses"] += presses
            if moved:
                if min(self.size, moved) >= CLEAR and clock - self.moved < CONTINUOUS:
                    day["reports"] += 1
                    day["gaps"] += clock - self.moved > GAP
                self.moved, self.size = clock, moved

    def key(self, now, clock, index, down):
        if not 0 <= index < KEYS:
            return
        with self.lock:
            day = self.today(now)
            if down:
                day["keys"][index] += 1
                day["bounces"][index] += clock - self.released.get(index, -1.0) < BOUNCE
            else:
                self.released[index] = clock

    def copy(self):
        with self.lock:
            return json.loads(json.dumps(self.days))

    def save(self):
        write_json(self.path, self.copy())


def write_json(path, value):
    """書いている途中で止まっても、前の中身が残るようにする"""
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=1), encoding="utf-8")
    temporary.replace(path)


def problems(day, names):
    """直したほうがよい時だけ、文を返す"""
    found = []
    if day["reports"] >= ENOUGH_REPORTS and day["gaps"] > MANY_GAPS * day["reports"]:
        found.append(f"動きの {100 * day['gaps'] / day['reports']:.0f}% で間が空いています。"
                     "USB を差し直し、続くならセンサーの設定を見直してください。")
    for name, count, presses in zip(names, day["bounces"], day["keys"]):
        if count >= 3:
            found.append(f"{name}が、1回で2回届いています（{presses}回のうち{count}回）。")
    return found


def report(days):
    lines = ["| 日 | トラックボールを動かした時間 | マウス全体に占める割合 | 押した回数 |", "|---|---|---|---|"]
    for day, d in sorted(days.items()):
        share = 100 * d["trackball_seconds"] / max(1, d["trackball_seconds"] + d["other_seconds"])
        lines.append(f"| {day} | {d['trackball_seconds'] / 60:.0f}分 | {share:.0f}% | {d['presses']} |")
    return "\n".join(lines)
